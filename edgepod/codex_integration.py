"""Codex CLI 设备码登录联动与 Codex 桌面端（OpenAI.Codex）状态检测/优雅重启。"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
from typing import Any, Callable
import uuid

from .models import Profile
from .win_process import (
    GW_OWNER,
    INVALID_HANDLE_VALUE,
    PROCESSENTRY32W,
    PROCESS_QUERY_LIMITED_INFORMATION,
    TH32CS_SNAPPROCESS,
    WM_CLOSE,
    launch_edge_profile,
)


CREATE_NO_WINDOW = 0x08000000

_ANSI_ESCAPE_RE = re.compile(r"\x1b(?:\[[0-9;?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\))")
_URL_RE = re.compile(r"https?://[^\s<>\"'\)\]]+", re.IGNORECASE)
_DEVICE_CODE_RE = re.compile(r"\b([A-Z0-9]{4,5}-[A-Z0-9]{4,5})\b")
_DATE_LIKE_RE = re.compile(r"^(?:19|20)\d{2}-\d{2,4}$")

_cached_aumid_lock = threading.Lock()
_cached_aumid: str | None = None


@dataclass
class CodexDesktopStatus:
    """Codex 桌面端 App（OpenAI.Codex）运行态。"""

    installed: bool = False
    running: bool = False
    gui_pids: list[int] = field(default_factory=list)
    all_app_pids: list[int] = field(default_factory=list)
    window_count: int = 0
    aumid: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "installed": self.installed,
            "running": self.running,
            "gui_pids": list(self.gui_pids),
            "window_count": self.window_count,
            "aumid": self.aumid,
        }


def strip_ansi(text: str) -> str:
    """去除终端 ANSI 颜色与控制转义序列。"""
    return _ANSI_ESCAPE_RE.sub("", text or "")


def parse_device_auth_output(raw_text: str) -> tuple[str, str]:
    """从 codex login --device-auth 输出中解析 (verification_url, user_code)。"""
    cleaned = strip_ansi(raw_text)
    if not cleaned:
        return "", ""

    urls: list[str] = []
    for match in _URL_RE.finditer(cleaned):
        candidate = match.group(0).rstrip(".,;:!?)")
        if candidate:
            urls.append(candidate)

    verification_url = ""
    for url in urls:
        lower = url.lower()
        if "auth.openai.com" in lower or "device" in lower:
            verification_url = url
            break
    if not verification_url and urls:
        verification_url = urls[0]

    user_code = ""
    for line in cleaned.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        lower = stripped.lower()
        if "http://" in lower or "https://" in lower or "codex-cli" in lower:
            continue
        for match in _DEVICE_CODE_RE.finditer(stripped):
            token = match.group(1)
            if _DATE_LIKE_RE.match(token):
                continue
            # 设备码通常包含大写字母或混合数字（纯 4-4 数字日期/编号跳过）
            if not any("A" <= ch <= "Z" for ch in token):
                continue
            user_code = token
            break
        if user_code:
            break

    return verification_url, user_code


def find_codex_cli(configured_path: str = "") -> str | None:
    """查找本机 codex CLI 可执行文件；优先使用用户手动配置的有效路径。"""
    manual = (configured_path or "").strip().strip('"')
    if manual and os.path.isfile(manual):
        return os.path.normpath(manual)

    for cmd_name in ("codex", "codex.exe", "codex.cmd"):
        found = shutil.which(cmd_name)
        if found and os.path.isfile(found):
            return os.path.normpath(found)

    candidates: list[Path] = []
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        candidates.append(Path(local_app) / "Programs" / "OpenAI" / "Codex" / "bin" / "codex.exe")
    app_data = os.environ.get("APPDATA")
    if app_data:
        candidates.append(Path(app_data) / "npm" / "codex.cmd")
    candidates.append(Path.home() / ".cargo" / "bin" / "codex.exe")

    for path in candidates:
        if path.is_file():
            return os.path.normpath(str(path))

    return None


def _query_process_image_path(pid: int) -> str:
    """使用 Win32 QueryFullProcessImageNameW 读取进程完整路径。"""
    if os.name != "nt":  # pragma: no cover
        return ""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL

    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        buf_len = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(buf_len.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(buf_len)):
            return buf.value[: buf_len.value]
        return ""
    finally:
        kernel32.CloseHandle(handle)


def _find_visible_top_level_windows(pids: set[int]) -> dict[int, list[int]]:
    """查找指定 PID 集合拥有的可见顶层窗口句柄。"""
    windows_by_pid: dict[int, list[int]] = {pid: [] for pid in pids}
    if os.name != "nt" or not pids:
        return windows_by_pid

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetWindow.restype = wintypes.HWND

    def _callback(hwnd: int, _lparam: int) -> bool:
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        pid_val = int(pid.value)
        if pid_val not in pids:
            return True
        if user32.GetWindow(hwnd, GW_OWNER):
            return True
        if not user32.IsWindowVisible(hwnd):
            return True
        windows_by_pid[pid_val].append(int(hwnd))
        return True

    user32.EnumWindows(WNDENUMPROC(_callback), 0)
    return windows_by_pid


def discover_codex_desktop_aumid(*, force_refresh: bool = False) -> str:
    """探测已安装的 OpenAI.Codex MSIX 桌面端 AUMID（如 OpenAI.Codex_xxx!App）。"""
    global _cached_aumid
    with _cached_aumid_lock:
        if _cached_aumid is not None and not force_refresh:
            return _cached_aumid

    if os.name != "nt":  # pragma: no cover
        return ""

    aumid = ""
    try:
        proc = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "$p = Get-AppxPackage -Name 'OpenAI.Codex' -ErrorAction SilentlyContinue | Select-Object -First 1; "
                "if ($p) { Write-Output ($p.PackageFamilyName + '!App') }",
            ],
            capture_output=True,
            text=True,
            timeout=8,
            creationflags=CREATE_NO_WINDOW,
        )
        if proc.returncode == 0:
            candidate = (proc.stdout or "").strip().splitlines()
            if candidate and candidate[0].strip():
                aumid = candidate[0].strip()
    except Exception:
        aumid = ""

    with _cached_aumid_lock:
        _cached_aumid = aumid
    return aumid


def get_codex_desktop_status(*, check_installed: bool = True) -> CodexDesktopStatus:
    """检测本机 Codex 桌面端 App（OpenAI.Codex）是否已安装及是否正在运行。"""
    aumid = discover_codex_desktop_aumid() if check_installed else (_cached_aumid or "")
    if os.name != "nt":  # pragma: no cover
        return CodexDesktopStatus(installed=bool(aumid), aumid=aumid)

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.Process32FirstW.restype = wintypes.BOOL
    kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.Process32NextW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snapshot == INVALID_HANDLE_VALUE:
        return CodexDesktopStatus(installed=bool(aumid), aumid=aumid)

    app_pids: list[int] = []
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while ok:
            exe_name = entry.szExeFile.lower()
            # OpenAI.Codex 桌面端主程序为 app\ChatGPT.exe（兼容未来更名为 Codex.exe）
            if exe_name in ("chatgpt.exe", "codex.exe"):
                pid = int(entry.th32ProcessID)
                img_path = _query_process_image_path(pid).lower()
                if "\\openai.codex_" in img_path and (
                    img_path.endswith("\\chatgpt.exe") or img_path.endswith("\\codex.exe")
                ):
                    app_pids.append(pid)
            ok = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)

    if not app_pids:
        return CodexDesktopStatus(installed=bool(aumid), running=False, aumid=aumid)

    windows_by_pid = _find_visible_top_level_windows(set(app_pids))
    gui_pids = [pid for pid in app_pids if windows_by_pid.get(pid)]
    win_count = sum(len(windows_by_pid.get(pid, [])) for pid in gui_pids)

    return CodexDesktopStatus(
        installed=True,
        running=True,
        gui_pids=gui_pids,
        all_app_pids=app_pids,
        window_count=win_count,
        aumid=aumid,
    )


def launch_codex_desktop(aumid: str = "") -> tuple[bool, str]:
    """通过 Windows AppsFolder AUMID 启动 Codex 桌面端 App。"""
    target_aumid = aumid or discover_codex_desktop_aumid(force_refresh=True)
    if not target_aumid:
        return False, "未检测到已安装的 Codex 桌面端 App（OpenAI.Codex）。"

    try:
        subprocess.Popen(
            ["explorer.exe", f"shell:AppsFolder\\{target_aumid}"],
            close_fds=True,
        )
        return True, "已启动 Codex 桌面端 App。"
    except Exception as exc:
        return False, f"启动 Codex 桌面端失败：{exc}"


def graceful_close_codex_desktop() -> tuple[str, int, str]:
    """向 Codex 桌面端可见顶层窗口发送 WM_CLOSE 正常关闭消息，绝不强杀进程。"""
    st = get_codex_desktop_status(check_installed=False)
    if not st.running:
        return "not_running", 0, "Codex 桌面端当前未运行。"

    windows_by_pid = _find_visible_top_level_windows(set(st.gui_pids or st.all_app_pids))
    hwnds = [hwnd for hwnds_list in windows_by_pid.values() for hwnd in hwnds_list]
    if not hwnds:
        return (
            "no_window",
            0,
            "检测到 Codex 桌面端正在后台运行（无可见主窗口），为避免数据损坏未执行强杀，请从系统托盘手动退出后再重新打开。",
        )

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.PostMessageW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    user32.PostMessageW.restype = wintypes.BOOL

    sent = 0
    for hwnd in hwnds:
        if user32.PostMessageW(hwnd, WM_CLOSE, 0, 0):
            sent += 1

    return "close_sent", sent, f"已向 {sent} 个 Codex 桌面端窗口发送正常关闭请求。"


def restart_codex_desktop(*, wait_timeout: float = 10.0) -> dict[str, Any]:
    """优雅重启 Codex 桌面端：先 WM_CLOSE 等待其正常退出，再重新拉起（绝不强杀）。"""
    st = get_codex_desktop_status(check_installed=True)
    if not st.installed:
        return {
            "ok": False,
            "status": "not_installed",
            "message": "未检测到已安装的 Codex 桌面端 App（OpenAI.Codex）。",
        }

    if not st.running:
        ok, msg = launch_codex_desktop(st.aumid)
        return {
            "ok": ok,
            "status": "launched" if ok else "launch_failed",
            "message": "Codex 桌面端当前未运行，已直接为你启动。" if ok else msg,
        }

    close_status, sent, close_msg = graceful_close_codex_desktop()
    if close_status == "no_window":
        return {"ok": False, "status": "no_window", "message": close_msg}

    deadline = time.monotonic() + max(2.0, wait_timeout)
    exited = False
    while time.monotonic() < deadline:
        cur = get_codex_desktop_status(check_installed=False)
        if not cur.running:
            exited = True
            break
        time.sleep(0.35)

    if not exited:
        return {
            "ok": False,
            "status": "close_timeout",
            "message": (
                f"已发送正常关闭请求（{sent} 个窗口），但 Codex 桌面端在 {int(wait_timeout)} 秒内尚未完全退出"
                "（可能最小化到了托盘或存在运行中的任务）。为保护数据未执行强杀，请手动退出后再重新打开。"
            ),
        }

    time.sleep(0.5)
    ok, msg = launch_codex_desktop(st.aumid)
    return {
        "ok": ok,
        "status": "restarted" if ok else "launch_failed",
        "message": "Codex 桌面端已正常关闭并重新启动。" if ok else msg,
    }


@dataclass
class CodexLoginSession:
    """单次 codex login --device-auth 会话状态。"""

    session_id: str
    profile_id: str
    profile_name: str
    status: str = "starting"  # starting | awaiting_auth | succeeded | failed | cancelled
    verification_url: str = ""
    user_code: str = ""
    code_copied: bool = False
    edge_opened: bool = False
    message: str = "正在调用 codex login --device-auth 获取设备码…"
    output_lines: list[str] = field(default_factory=list)
    exit_code: int | None = None
    _proc: subprocess.Popen[str] | None = field(default=None, repr=False)
    _profile: Profile | None = field(default=None, repr=False)
    _edge_exe: str = field(default="", repr=False)

    def to_dict(self, desktop_status: CodexDesktopStatus | None = None) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "profile_id": self.profile_id,
            "profile_name": self.profile_name,
            "status": self.status,
            "verification_url": self.verification_url,
            "user_code": self.user_code,
            "code_copied": self.code_copied,
            "edge_opened": self.edge_opened,
            "message": self.message,
            "output_excerpt": "\n".join(self.output_lines[-20:]),
            "exit_code": self.exit_code,
            "desktop": desktop_status.to_dict() if desktop_status else None,
        }


class CodexDeviceLoginManager:
    """管理当前活跃的 Codex 设备码登录子进程与状态轮询。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._session: CodexLoginSession | None = None

    def start(
        self,
        *,
        profile: Profile,
        edge_exe: str,
        codex_exe: str,
        copy_clipboard_fn: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        self.cancel()

        session = CodexLoginSession(
            session_id=uuid.uuid4().hex,
            profile_id=profile.id,
            profile_name=profile.name,
            _profile=profile,
            _edge_exe=edge_exe,
        )

        env = os.environ.copy()
        env["NO_COLOR"] = "1"
        env["CLICOLOR"] = "0"
        env["TERM"] = "dumb"

        creationflags = CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            proc = subprocess.Popen(
                [codex_exe, "login", "--device-auth"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=env,
                creationflags=creationflags,
            )
        except Exception as exc:
            session.status = "failed"
            session.message = f"无法启动 codex CLI：{exc}"
            with self._lock:
                self._session = session
            return {"ok": False, "session": session.to_dict()}

        session._proc = proc
        with self._lock:
            self._session = session

        worker = threading.Thread(
            target=self._watch_session,
            args=(session, copy_clipboard_fn),
            daemon=True,
        )
        worker.start()

        return {"ok": True, "session": session.to_dict(get_codex_desktop_status())}

    def _watch_session(
        self,
        session: CodexLoginSession,
        copy_clipboard_fn: Callable[[str], None] | None,
    ) -> None:
        proc = session._proc
        if proc is None or proc.stdout is None:
            return

        accumulated: list[str] = []
        try:
            for raw_line in proc.stdout:
                cleaned = strip_ansi(raw_line).rstrip("\r\n")
                accumulated.append(cleaned)
                with self._lock:
                    if cleaned.strip():
                        session.output_lines.append(cleaned)
                    if session.status == "cancelled":
                        break

                url, code = parse_device_auth_output("\n".join(accumulated))
                should_trigger_open = False
                with self._lock:
                    if url and not session.verification_url:
                        session.verification_url = url
                    if code and not session.user_code:
                        session.user_code = code
                    if (
                        session.verification_url
                        and session.user_code
                        and session.status == "starting"
                    ):
                        session.status = "awaiting_auth"
                        should_trigger_open = True

                if should_trigger_open:
                    copied = False
                    if copy_clipboard_fn is not None:
                        try:
                            copy_clipboard_fn(session.user_code)
                            copied = True
                        except Exception:
                            copied = False

                    opened = False
                    open_err = ""
                    if session._profile is not None and session._edge_exe:
                        try:
                            launch_edge_profile(
                                session._profile,
                                session._edge_exe,
                                override_url=session.verification_url,
                                force_normal_window=True,
                            )
                            opened = True
                        except Exception as exc:
                            open_err = str(exc)

                    with self._lock:
                        session.code_copied = copied
                        session.edge_opened = opened
                        if opened and copied:
                            session.message = (
                                f"已自动复制设备码，并用「{session.profile_name}」隔离 Edge 打开授权页。"
                                "请在浏览器中 Ctrl+V 粘贴设备码并确认授权…"
                            )
                        elif opened:
                            session.message = (
                                f"已用「{session.profile_name}」隔离 Edge 打开授权页，请复制上方设备码并完成授权…"
                            )
                        else:
                            session.message = (
                                f"已获取设备码，但自动打开隔离 Edge 失败（{open_err or '未知错误'}），"
                                "请手动打开授权链接并输入设备码。"
                            )

            return_code = proc.wait()
            with self._lock:
                session.exit_code = return_code
                if session.status == "cancelled":
                    return
                if return_code == 0:
                    session.status = "succeeded"
                    session.message = (
                        f"Codex 已成功授权登录至「{session.profile_name}」对应的账号！"
                        "原有 .codex 工作环境、配置与 Skills 保持不变。"
                    )
                else:
                    session.status = "failed"
                    tail = session.output_lines[-1] if session.output_lines else ""
                    session.message = (
                        f"Codex 登录未完成（退出码 {return_code}）"
                        + (f"：{tail}" if tail else "。")
                    )
        except Exception as exc:
            with self._lock:
                if session.status != "cancelled":
                    session.status = "failed"
                    session.message = f"读取 Codex 登录进程输出异常：{exc}"
        finally:
            try:
                proc.stdout.close()
            except Exception:
                pass

    def get_status(self, session_id: str = "") -> dict[str, Any]:
        desktop = get_codex_desktop_status(check_installed=False)
        with self._lock:
            if self._session is None:
                return {"ok": False, "message": "当前没有进行中的 Codex 登录会话。", "desktop": desktop.to_dict()}
            if session_id and self._session.session_id != session_id:
                return {"ok": False, "message": "会话已失效或已被新的登录替代。", "desktop": desktop.to_dict()}
            return {"ok": True, "session": self._session.to_dict(desktop)}

    def reopen_in_edge(self) -> dict[str, Any]:
        with self._lock:
            session = self._session
            if session is None or not session.verification_url:
                return {"ok": False, "message": "尚未获取到设备码授权链接。"}
            profile = session._profile
            edge_exe = session._edge_exe
            url = session.verification_url

        if profile is None or not edge_exe:
            return {"ok": False, "message": "缺少关联配置或 Edge 路径。"}
        try:
            launch_edge_profile(
                profile,
                edge_exe,
                override_url=url,
                force_normal_window=True,
            )
            return {"ok": True, "message": f"已再次用「{profile.name}」隔离 Edge 打开授权页。"}
        except Exception as exc:
            return {"ok": False, "message": f"打开隔离 Edge 失败：{exc}"}

    def cancel(self) -> dict[str, Any]:
        with self._lock:
            session = self._session
            if session is None:
                return {"ok": True, "message": "没有进行中的登录会话。"}
            proc = session._proc
            if session.status in ("starting", "awaiting_auth"):
                session.status = "cancelled"
                session.message = "已取消 Codex 设备码登录。"

        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=2)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        return {"ok": True, "message": "已取消 Codex 设备码登录。"}
