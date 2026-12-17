"""Codex CLI 设备码登录联动与 Codex 桌面端（OpenAI.Codex）状态检测/优雅重启。"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
from typing import Any, Callable
import uuid

from . import __version__
from .models import Profile
from .win_process import (
    GW_OWNER,
    INVALID_HANDLE_VALUE,
    PROCESSENTRY32W,
    PROCESS_QUERY_LIMITED_INFORMATION,
    TH32CS_SNAPPROCESS,
    WM_CLOSE,
    get_current_session_id,
    get_process_session_id,
    launch_edge_profile,
)


CREATE_NO_WINDOW = 0x08000000

_ANSI_ESCAPE_RE = re.compile(r"\x1b(?:\[[0-9;?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\))")
_URL_RE = re.compile(r"https?://[^\s<>\"'\)\]]+", re.IGNORECASE)
_DEVICE_CODE_RE = re.compile(r"\b([A-Z0-9]{4,5}-[A-Z0-9]{4,5})\b")
_DATE_LIKE_RE = re.compile(r"^(?:19|20)\d{2}-\d{2,4}$")

_cached_aumid_lock = threading.Lock()
_cached_aumid: str | None = None
_cached_desktop_install_dir: str = ""

STANDALONE_CODEX_DIR_NAME = "OpenAI.Codex_Standalone"
STANDALONE_CODEX_LAUNCHER_VBS = "launch-codex.vbs"


@dataclass
class CodexDesktopInstall:
    """探测到的当前用户 Codex 桌面端安装信息（独立伴随版或 MSIX 商店版）。"""

    mode: str = ""  # "" | "standalone" | "msix"
    install_dir: str = ""
    exe_path: str = ""
    launcher_vbs: str = ""
    aumid: str = ""

    @property
    def installed(self) -> bool:
        return bool(self.mode)


@dataclass
class CodexDesktopStatus:
    """Codex 桌面端 App（OpenAI.Codex 独立伴随版或 MSIX）运行态。"""

    installed: bool = False
    running: bool = False
    gui_pids: list[int] = field(default_factory=list)
    all_app_pids: list[int] = field(default_factory=list)
    window_count: int = 0
    aumid: str = ""
    mode: str = ""  # "" | "standalone" | "msix"

    def to_dict(self) -> dict[str, Any]:
        return {
            "installed": self.installed,
            "running": self.running,
            "gui_pids": list(self.gui_pids),
            "window_count": self.window_count,
            "aumid": self.aumid,
            "mode": self.mode,
        }


def strip_ansi(text: str) -> str:
    """去除终端 ANSI 颜色与控制转义序列。"""
    return _ANSI_ESCAPE_RE.sub("", text or "")


def decode_process_bytes(raw: bytes | str | None) -> str:
    """智能解码子进程输出：优先严格 UTF-8，失败自动回退 Windows 本地代码页（GB18030/MBCS），避免中文乱码。"""
    if raw is None:
        return ""
    if isinstance(raw, str):
        return raw
    if not raw:
        return ""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    for enc in ("gb18030", "mbcs"):
        try:
            return raw.decode(enc)
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("utf-8", errors="replace")


def is_windows_batch_script(path: str) -> bool:
    """判断路径是否为 Windows .cmd / .bat 批处理垫片。"""
    return os.name == "nt" and (path or "").strip().lower().endswith((".cmd", ".bat"))


def build_codex_subprocess_argv(codex_exe: str, args: list[str]) -> list[str]:
    """构造安全的 codex 子进程参数（.cmd/.bat 显式走 cmd.exe /d /c 以屏蔽 AutoRun 干扰）。"""
    if is_windows_batch_script(codex_exe):
        comspec = os.environ.get("COMSPEC") or "cmd.exe"
        return [comspec, "/d", "/c", codex_exe, *args]
    return [codex_exe, *args]


def build_codex_subprocess_env(base_env: dict[str, str] | None = None) -> dict[str, str]:
    """构造 codex 子进程环境变量；若当前 PATH 找不到 node，则自动补查常见 Node 安装目录。"""
    env = dict(os.environ if base_env is None else base_env)
    if os.name != "nt":
        return env
    if shutil.which("node", path=env.get("PATH")):
        return env

    extra_dirs: list[str] = []
    program_files = env.get("ProgramFiles") or r"C:\Program Files"
    local_app = env.get("LOCALAPPDATA") or ""
    nvm_symlink = env.get("NVM_SYMLINK") or ""
    home = str(Path.home())
    candidates = [
        Path(nvm_symlink) if nvm_symlink else None,
        Path(program_files) / "nodejs",
        Path(local_app) / "Volta" / "bin" if local_app else None,
        Path(local_app) / "mise" / "shims" if local_app else None,
        Path(local_app) / "fnm_multishells" if local_app else None,
        Path(home) / "scoop" / "shims",
    ]
    for cand in candidates:
        if cand is not None and (cand / "node.exe").is_file():
            extra_dirs.append(str(cand))

    if extra_dirs:
        cur_path = env.get("PATH", "")
        env["PATH"] = ";".join(extra_dirs + ([cur_path] if cur_path else []))
    return env


def terminate_codex_process(proc: subprocess.Popen[Any] | None, *, is_cmd_wrapper: bool = False) -> None:
    """安全结束 EdgePod 自身启动的 codex CLI 子进程（.cmd 垫片连同子进程树一并清理，防残留占端口 1455）。"""
    if proc is None or proc.poll() is not None:
        return
    if is_cmd_wrapper and os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3,
                creationflags=CREATE_NO_WINDOW,
            )
            proc.wait(timeout=2)
            return
        except Exception:
            pass
    try:
        proc.terminate()
        proc.wait(timeout=2)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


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


def _is_runnable_codex_path(path: str) -> bool:
    if not path or not os.path.isfile(path):
        return False
    if os.name == "nt":
        ext = os.path.splitext(path)[1].lower()
        # Windows 上排除 .ps1 与无扩展名 Unix shell 脚本（CreateProcessW 无法直接执行，会报 WinError 193）
        return ext in (".exe", ".cmd", ".bat", ".com")
    return True


def _resolve_native_codex_from_npm_cmd(cmd_path: str) -> str | None:
    """尝试从 npm 安装的 codex.cmd 旁边的 node_modules 中直接定位原生 codex.exe（彻底绕开 node.exe 依赖）。"""
    if os.name != "nt" or not cmd_path:
        return None
    base_dir = Path(cmd_path).resolve().parent
    nm_openai = base_dir / "node_modules" / "@openai"
    if not nm_openai.is_dir():
        return None
    arch_pairs = (
        ("win32-x64", "x86_64-pc-windows-msvc"),
        ("win32-arm64", "aarch64-pc-windows-msvc"),
    )
    candidates: list[Path] = []
    for pkg_suffix, triple in arch_pairs:
        candidates.extend(
            [
                nm_openai / "codex" / "vendor" / triple / "codex" / "codex.exe",
                nm_openai / f"codex-{pkg_suffix}" / "vendor" / triple / "codex" / "codex.exe",
                nm_openai / "codex" / "node_modules" / "@openai" / f"codex-{pkg_suffix}" / "vendor" / triple / "codex" / "codex.exe",
            ]
        )
    for cand in candidates:
        try:
            if cand.is_file() and cand.stat().st_size > 1_000_000:
                return os.path.normpath(str(cand))
        except OSError:
            continue
    return None


def discover_codex_desktop_standalone(
    local_app_data: str | None = None,
) -> CodexDesktopInstall | None:
    """探测当前用户目录内的 Codex 桌面端独立伴随版（%LOCALAPPDATA%\\Programs\\OpenAI.Codex_Standalone）。"""
    if os.name != "nt":  # pragma: no cover
        return None
    raw_local = os.environ.get("LOCALAPPDATA", "") if local_app_data is None else local_app_data
    local_app = (raw_local or "").strip()
    if not local_app:
        return None

    root = Path(local_app) / "Programs" / STANDALONE_CODEX_DIR_NAME
    app_dir = root / "app"
    exe_path: Path | None = None
    for exe_name in ("ChatGPT.exe", "Codex.exe"):
        cand = app_dir / exe_name
        if cand.is_file():
            exe_path = cand
            break
    if exe_path is None:
        return None

    vbs_path = root / STANDALONE_CODEX_LAUNCHER_VBS
    return CodexDesktopInstall(
        mode="standalone",
        install_dir=os.path.normpath(str(root)),
        exe_path=os.path.normpath(str(exe_path)),
        launcher_vbs=os.path.normpath(str(vbs_path)) if vbs_path.is_file() else "",
        aumid="",
    )


def _find_bundled_standalone_codex_exe(local_app_data: str | None = None) -> str | None:
    """从当前用户 Codex 桌面端独立伴随版中定位内置原生 app\\resources\\codex.exe（零 Node 依赖）。"""
    if os.name != "nt":  # pragma: no cover
        return None
    raw_local = os.environ.get("LOCALAPPDATA", "") if local_app_data is None else local_app_data
    local_app = (raw_local or "").strip()
    if not local_app:
        return None
    cand = (
        Path(local_app)
        / "Programs"
        / STANDALONE_CODEX_DIR_NAME
        / "app"
        / "resources"
        / "codex.exe"
    )
    try:
        if cand.is_file() and cand.stat().st_size > 1_000_000:
            return os.path.normpath(str(cand))
    except OSError:
        pass
    return None


def _find_bundled_msix_codex_exe() -> str | None:
    """从已安装的 OpenAI.Codex 桌面端 MSIX 包中定位内置原生 resources\\codex.exe（零 Node 依赖）。"""
    if os.name != "nt":
        return None
    discover_codex_desktop_aumid()
    with _cached_aumid_lock:
        install_dir = _cached_desktop_install_dir
    if not install_dir:
        return None
    cand = Path(install_dir) / "app" / "resources" / "codex.exe"
    try:
        if cand.is_file() and cand.stat().st_size > 1_000_000:
            return os.path.normpath(str(cand))
    except OSError:
        pass
    return None


def find_codex_cli(configured_path: str = "") -> str | None:
    """查找本机 codex CLI 可执行文件；优先手动路径与原生 .exe（含 Codex 桌面端与 npm 内置原生二进制），避免依赖 node.exe。"""
    manual = (configured_path or "").strip().strip('"')
    if manual and _is_runnable_codex_path(manual):
        return os.path.normpath(manual)

    # 1. 优先 PATH 中的原生 codex.exe
    found_exe = shutil.which("codex.exe")
    if found_exe and _is_runnable_codex_path(found_exe):
        return os.path.normpath(found_exe)

    # 2. 常见原生 .exe 安装路径（先于 npm 的 .cmd 垫片）
    exe_candidates: list[Path] = []
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        exe_candidates.append(Path(local_app) / "Programs" / "OpenAI" / "Codex" / "bin" / "codex.exe")
        exe_candidates.append(Path(local_app) / "Microsoft" / "WindowsApps" / "codex.exe")
    exe_candidates.append(Path.home() / ".cargo" / "bin" / "codex.exe")
    for path in exe_candidates:
        if _is_runnable_codex_path(str(path)):
            return os.path.normpath(str(path))

    # 3. 检查当前用户已安装的 OpenAI.Codex 桌面端内置原生 resources\codex.exe（独立伴随版优先，回退 MSIX）
    standalone_codex = _find_bundled_standalone_codex_exe()
    if standalone_codex:
        return standalone_codex
    msix_codex = _find_bundled_msix_codex_exe()
    if msix_codex:
        return msix_codex

    # 4. 探测 PATH / npm 中的 codex.cmd，并优先解出其 node_modules 内的原生 codex.exe
    cmd_candidates: list[str] = []
    for cmd_name in ("codex.cmd", "codex"):
        found = shutil.which(cmd_name)
        if found and _is_runnable_codex_path(found):
            cmd_candidates.append(os.path.normpath(found))
    app_data = os.environ.get("APPDATA")
    if app_data:
        npm_cmd = Path(app_data) / "npm" / "codex.cmd"
        if _is_runnable_codex_path(str(npm_cmd)):
            norm_npm = os.path.normpath(str(npm_cmd))
            if norm_npm not in cmd_candidates:
                cmd_candidates.append(norm_npm)

    for cand in cmd_candidates:
        if cand.lower().endswith(".exe"):
            return cand
        native = _resolve_native_codex_from_npm_cmd(cand)
        if native:
            return native

    if cmd_candidates:
        return cmd_candidates[0]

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
    """探测已安装的 OpenAI.Codex MSIX 桌面端 AUMID 与安装目录（如 OpenAI.Codex_xxx!App）。"""
    global _cached_aumid, _cached_desktop_install_dir
    with _cached_aumid_lock:
        if _cached_aumid is not None and not force_refresh:
            return _cached_aumid

    if os.name != "nt":  # pragma: no cover
        return ""

    aumid = ""
    install_dir = ""
    try:
        proc = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "$p = Get-AppxPackage -Name 'OpenAI.Codex' -ErrorAction SilentlyContinue | Select-Object -First 1; "
                "if ($p) { Write-Output ($p.PackageFamilyName + '!App'); Write-Output $p.InstallLocation }",
            ],
            capture_output=True,
            timeout=8,
            creationflags=CREATE_NO_WINDOW,
        )
        if proc.returncode == 0:
            lines = [ln.strip() for ln in decode_process_bytes(proc.stdout).splitlines() if ln.strip()]
            if len(lines) >= 1:
                aumid = lines[0]
            if len(lines) >= 2:
                install_dir = lines[1]
    except Exception:
        aumid = ""
        install_dir = ""

    with _cached_aumid_lock:
        _cached_aumid = aumid
        _cached_desktop_install_dir = install_dir
    return aumid


def discover_codex_desktop_install(*, force_refresh: bool = False) -> CodexDesktopInstall:
    """按当前用户自动分流探测 Codex 桌面端：优先独立伴随版，缺失时回退 MSIX 商店版。"""
    standalone = discover_codex_desktop_standalone()
    if standalone is not None:
        return standalone

    aumid = discover_codex_desktop_aumid(force_refresh=force_refresh)
    if aumid:
        with _cached_aumid_lock:
            install_dir = _cached_desktop_install_dir
        return CodexDesktopInstall(
            mode="msix",
            install_dir=install_dir,
            aumid=aumid,
        )
    return CodexDesktopInstall()


def _is_codex_desktop_image_path(img_path: str, *, standalone_dir: str = "") -> bool:
    """判断进程可执行文件路径是否属于 Codex 桌面端主程序（兼容独立伴随版与 MSIX，排除内置 CLI）。"""
    norm = (img_path or "").strip().replace("/", "\\").lower()
    if not norm:
        return False
    if not (norm.endswith("\\chatgpt.exe") or norm.endswith("\\codex.exe")):
        return False
    # 排除 app\resources\codex.exe 内置 CLI 子进程，避免被误判为桌面端 GUI 进程
    if norm.endswith("\\resources\\codex.exe"):
        return False
    if standalone_dir:
        prefix = standalone_dir.strip().replace("/", "\\").rstrip("\\").lower() + "\\"
        if norm.startswith(prefix):
            return True
    return "\\openai.codex_" in norm


def get_codex_desktop_status(*, check_installed: bool = True) -> CodexDesktopStatus:
    """检测本机 Codex 桌面端 App（优先独立伴随版，回退 MSIX）是否已安装及是否正在运行。"""
    standalone = discover_codex_desktop_standalone()
    if standalone is not None:
        installed = True
        mode = "standalone"
        aumid = ""
        standalone_dir = standalone.install_dir
    else:
        aumid = discover_codex_desktop_aumid() if check_installed else (_cached_aumid or "")
        installed = bool(aumid)
        mode = "msix" if aumid else ""
        standalone_dir = ""

    if os.name != "nt":  # pragma: no cover
        return CodexDesktopStatus(installed=installed, aumid=aumid, mode=mode)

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
        return CodexDesktopStatus(installed=installed, aumid=aumid, mode=mode)

    my_session = get_current_session_id()
    app_pids: list[int] = []
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while ok:
            exe_name = entry.szExeFile.lower()
            # OpenAI.Codex 桌面端主程序为 app\ChatGPT.exe（兼容 app\Codex.exe）
            if exe_name in ("chatgpt.exe", "codex.exe"):
                pid = int(entry.th32ProcessID)
                if my_session is not None:
                    proc_sid = get_process_session_id(pid)
                    if proc_sid is not None and proc_sid != my_session:
                        ok = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
                        continue
                img_path = _query_process_image_path(pid)
                if _is_codex_desktop_image_path(img_path, standalone_dir=standalone_dir):
                    app_pids.append(pid)
            ok = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)

    if not app_pids:
        return CodexDesktopStatus(installed=installed, running=False, aumid=aumid, mode=mode)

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
        mode=mode,
    )


def _resolve_wscript_exe() -> str:
    found = shutil.which("wscript.exe")
    if found:
        return found
    sys_root = os.environ.get("SystemRoot") or r"C:\Windows"
    return os.path.join(sys_root, "System32", "wscript.exe")


def launch_codex_desktop(aumid: str = "") -> tuple[bool, str]:
    """启动 Codex 桌面端：当前用户存在独立伴随版时优先走 VBS/主程序，否则走 MSIX AppsFolder。"""
    # 若未显式指定 MSIX AUMID，优先使用当前用户的独立伴随版
    if not aumid:
        standalone = discover_codex_desktop_standalone()
        if standalone is not None:
            try:
                if standalone.launcher_vbs:
                    subprocess.Popen(
                        [_resolve_wscript_exe(), "//B", "//NoLogo", standalone.launcher_vbs],
                        cwd=standalone.install_dir,
                        close_fds=True,
                    )
                else:
                    subprocess.Popen(
                        [standalone.exe_path],
                        cwd=str(Path(standalone.exe_path).parent),
                        close_fds=True,
                    )
                return True, "已启动 Codex 桌面端 App。"
            except Exception as exc:
                return False, f"启动 Codex 桌面端失败：{exc}"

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
    """单次 Codex 登录会话状态（支持 browser OAuth 与 device 设备码两种模式）。"""

    session_id: str
    profile_id: str
    profile_name: str
    method: str = "browser"  # "browser" | "device"
    status: str = "starting"  # starting | awaiting_auth | succeeded | failed | cancelled
    verification_url: str = ""
    user_code: str = ""
    login_id: str = ""
    code_copied: bool = False
    edge_opened: bool = False
    message: str = "正在向 Codex 请求官方授权链接…"
    output_lines: list[str] = field(default_factory=list)
    exit_code: int | None = None
    _proc: subprocess.Popen[bytes] | None = field(default=None, repr=False)
    _is_cmd_wrapper: bool = field(default=False, repr=False)
    _profile: Profile | None = field(default=None, repr=False)
    _edge_exe: str = field(default="", repr=False)

    def to_dict(self, desktop_status: CodexDesktopStatus | None = None) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "profile_id": self.profile_id,
            "profile_name": self.profile_name,
            "method": self.method,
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
    """管理当前活跃的 Codex 登录会话（支持官方浏览器 OAuth 与设备码双模式）。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._session: CodexLoginSession | None = None

    def start(
        self,
        *,
        profile: Profile,
        edge_exe: str,
        codex_exe: str,
        method: str = "browser",
        copy_clipboard_fn: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        self.cancel()

        clean_method = "device" if (method or "").strip().lower() == "device" else "browser"
        if clean_method == "browser":
            return self._start_browser_oauth(
                profile=profile,
                edge_exe=edge_exe,
                codex_exe=codex_exe,
            )
        return self._start_device_code(
            profile=profile,
            edge_exe=edge_exe,
            codex_exe=codex_exe,
            copy_clipboard_fn=copy_clipboard_fn,
        )

    def _start_browser_oauth(
        self,
        *,
        profile: Profile,
        edge_exe: str,
        codex_exe: str,
    ) -> dict[str, Any]:
        session = CodexLoginSession(
            session_id=uuid.uuid4().hex,
            profile_id=profile.id,
            profile_name=profile.name,
            method="browser",
            message="正在通过官方 codex app-server 创建浏览器 OAuth 授权链接…",
            _profile=profile,
            _edge_exe=edge_exe,
        )

        is_cmd = is_windows_batch_script(codex_exe)
        creationflags = CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            proc = subprocess.Popen(
                build_codex_subprocess_argv(codex_exe, ["app-server", "--stdio"]),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=build_codex_subprocess_env() if is_cmd else None,
                creationflags=creationflags,
            )
        except Exception as exc:
            session.status = "failed"
            session.message = f"无法启动 codex app-server：{exc}"
            with self._lock:
                self._session = session
            return {"ok": False, "session": session.to_dict()}

        session._proc = proc
        session._is_cmd_wrapper = is_cmd
        with self._lock:
            self._session = session

        worker = threading.Thread(
            target=self._watch_browser_oauth,
            args=(session,),
            daemon=True,
        )
        worker.start()

        return {"ok": True, "session": session.to_dict(get_codex_desktop_status())}

    def _watch_browser_oauth(self, session: CodexLoginSession) -> None:
        proc = session._proc
        if proc is None or proc.stdin is None or proc.stdout is None:
            return

        stderr_lines: list[str] = []

        def _drain_stderr() -> None:
            if proc.stderr is None:
                return
            try:
                for raw_err in proc.stderr:
                    txt = strip_ansi(decode_process_bytes(raw_err)).strip()
                    if txt:
                        stderr_lines.append(txt)
                        if len(stderr_lines) > 30:
                            del stderr_lines[:-30]
            except Exception:
                pass
            finally:
                try:
                    proc.stderr.close()
                except Exception:
                    pass

        stderr_thread = threading.Thread(target=_drain_stderr, daemon=True)
        stderr_thread.start()

        try:
            init_requests = [
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {"clientInfo": {"name": "EdgePod", "version": __version__}},
                },
                {"jsonrpc": "2.0", "method": "initialized", "params": {}},
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "account/login/start",
                    "params": {"type": "chatgpt"},
                },
            ]
            for req in init_requests:
                proc.stdin.write((json.dumps(req) + "\n").encode("utf-8"))
            proc.stdin.flush()

            for raw_line in proc.stdout:
                line = decode_process_bytes(raw_line).strip()
                if not line:
                    continue
                with self._lock:
                    if session.status == "cancelled":
                        break
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(msg, dict):
                    continue

                # 1. account/login/start 响应
                if msg.get("id") == 2:
                    err = msg.get("error")
                    if isinstance(err, dict):
                        err_msg = str(err.get("message") or "未知错误")
                        with self._lock:
                            session.status = "failed"
                            session.output_lines.append(err_msg)
                            session.message = (
                                f"发起浏览器 OAuth 登录失败：{err_msg}（若本地回调端口被占用，可切换为「设备码登录」重试）"
                            )
                        break

                    result = msg.get("result")
                    if not isinstance(result, dict) or not result.get("authUrl"):
                        with self._lock:
                            session.status = "failed"
                            session.message = "codex app-server 未返回 OAuth 授权链接，请尝试切换为「设备码登录」。"
                        break

                    auth_url = str(result.get("authUrl") or "").strip()
                    login_id = str(result.get("loginId") or "").strip()

                    opened = False
                    open_err = ""
                    if session._profile is not None and session._edge_exe:
                        try:
                            launch_edge_profile(
                                session._profile,
                                session._edge_exe,
                                override_url=auth_url,
                                force_normal_window=True,
                            )
                            opened = True
                        except Exception as exc:
                            open_err = str(exc)

                    with self._lock:
                        if session.status == "cancelled":
                            break
                        session.verification_url = auth_url
                        session.login_id = login_id
                        session.edge_opened = opened
                        session.status = "awaiting_auth"
                        if opened:
                            session.message = (
                                f"已在「{session.profile_name}」隔离 Edge 打开官方 OAuth 授权页，"
                                "无需输入设备码，直接在网页中点击授权即可自动完成登录…"
                            )
                        else:
                            session.message = (
                                f"已生成官方 OAuth 授权链接，但自动打开隔离 Edge 失败（{open_err or '未知错误'}），"
                                "请复制下方链接到对应隔离 Edge 打开完成授权。"
                            )
                    continue

                # 2. account/login/completed 服务端通知
                if msg.get("method") == "account/login/completed":
                    params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
                    notif_login_id = str(params.get("loginId") or "").strip()
                    with self._lock:
                        if session.status == "cancelled":
                            break
                        if session.login_id and notif_login_id and notif_login_id != session.login_id:
                            continue
                        if params.get("success") is True:
                            session.status = "succeeded"
                            session.exit_code = 0
                            session.message = (
                                f"Codex 已通过浏览器 OAuth 成功授权登录至「{session.profile_name}」对应账号！"
                                "原有 .codex 工作环境、配置与 Skills 保持不变。"
                            )
                        else:
                            err_text = str(params.get("error") or "授权未完成或被取消")
                            session.status = "failed"
                            session.output_lines.append(err_text)
                            session.message = f"Codex 浏览器 OAuth 登录未完成：{err_text}"
                    break

            stderr_thread.join(timeout=0.5)
            with self._lock:
                if session.status in ("starting", "awaiting_auth"):
                    session.status = "failed"
                    if stderr_lines:
                        session.output_lines.extend(stderr_lines[-10:])
                        tail = " ".join(stderr_lines[-2:])[:180]
                        session.message = f"Codex 登录服务意外退出：{tail}（可在设置中指定原生 codex.exe 或切换设备码模式）"
                    else:
                        session.message = "Codex 登录服务意外退出，未能完成 OAuth 回调，请重试或切换设备码模式。"
        except Exception as exc:
            stderr_thread.join(timeout=0.3)
            with self._lock:
                if session.status != "cancelled":
                    session.status = "failed"
                    if stderr_lines:
                        session.output_lines.extend(stderr_lines[-10:])
                    session.message = f"浏览器 OAuth 登录异常：{exc}"
        finally:
            for pipe in (proc.stdin, proc.stdout):
                if pipe is not None:
                    try:
                        pipe.close()
                    except Exception:
                        pass
            terminate_codex_process(proc, is_cmd_wrapper=session._is_cmd_wrapper)

    def _start_device_code(
        self,
        *,
        profile: Profile,
        edge_exe: str,
        codex_exe: str,
        copy_clipboard_fn: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        session = CodexLoginSession(
            session_id=uuid.uuid4().hex,
            profile_id=profile.id,
            profile_name=profile.name,
            method="device",
            message="正在调用 codex login --device-auth 获取设备码…",
            _profile=profile,
            _edge_exe=edge_exe,
        )

        env = build_codex_subprocess_env()
        env["NO_COLOR"] = "1"
        env["CLICOLOR"] = "0"
        env["TERM"] = "dumb"

        is_cmd = is_windows_batch_script(codex_exe)
        creationflags = CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            proc = subprocess.Popen(
                build_codex_subprocess_argv(codex_exe, ["login", "--device-auth"]),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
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
        session._is_cmd_wrapper = is_cmd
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
                cleaned = strip_ansi(decode_process_bytes(raw_line)).rstrip("\r\n")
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
            is_cmd = session._is_cmd_wrapper
            method = session.method
            login_id = session.login_id
            if session.status in ("starting", "awaiting_auth"):
                session.status = "cancelled"
                session.message = "已取消 Codex 登录。"

        if proc is not None and proc.poll() is None:
            if method == "browser" and login_id and proc.stdin is not None:
                try:
                    proc.stdin.write(
                        (
                            json.dumps(
                                {
                                    "jsonrpc": "2.0",
                                    "id": 3,
                                    "method": "account/login/cancel",
                                    "params": {"loginId": login_id},
                                }
                            )
                            + "\n"
                        ).encode("utf-8")
                    )
                    proc.stdin.flush()
                    time.sleep(0.1)
                except Exception:
                    pass
            terminate_codex_process(proc, is_cmd_wrapper=is_cmd)
        return {"ok": True, "message": "已取消 Codex 登录。"}
