"""Windows 进程状态探测、Edge 启动、优雅关闭与系统集成（纯标准库 ctypes）。"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass, field
import os
import subprocess
import threading
import time
from typing import Iterable

from .edge_args import build_edge_args
from .models import Profile, normalize_path_key
from .storage import resolve_asset_path


# Win32 常量
TH32CS_SNAPPROCESS = 0x00000002
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_COMMAND_LINE_INFORMATION = 60
STATUS_INFO_LENGTH_MISMATCH = 0xC0000004
STATUS_BUFFER_TOO_SMALL = 0xC0000023

GW_OWNER = 4
WM_CLOSE = 0x0010
WM_SETICON = 0x0080
ICON_SMALL = 0
ICON_BIG = 1
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
SMTO_ABORTIFHUNG = 0x0002
VT_LPWSTR = 31
SPI_GETWORKAREA = 0x0030
SW_HIDE = 0
SW_SHOWNOACTIVATE = 4
SW_RESTORE = 9
HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOACTIVATE = 0x0010
MONITOR_DEFAULTTONEAREST = 2
DWMWA_EXTENDED_FRAME_BOUNDS = 9

FO_DELETE = 0x0003
FOF_SILENT = 0x0004
FOF_NOCONFIRMATION = 0x0010
FOF_ALLOWUNDO = 0x0040
FOF_NOERRORUI = 0x0400

MAX_PATH = 260


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * MAX_PATH),
    ]


class UNICODE_STRING(ctypes.Structure):
    _fields_ = [
        ("Length", wintypes.USHORT),
        ("MaximumLength", wintypes.USHORT),
        ("Buffer", wintypes.LPWSTR),
    ]


class SHFILEOPSTRUCTW(ctypes.Structure):
    if ctypes.sizeof(ctypes.c_void_p) == 4:  # pragma: no cover - 32-bit Windows ABI
        _pack_ = 1
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("wFunc", wintypes.UINT),
        ("pFrom", wintypes.LPCWSTR),
        ("pTo", wintypes.LPCWSTR),
        ("fFlags", wintypes.WORD),
        ("fAnyOperationsAborted", wintypes.BOOL),
        ("hNameMappings", wintypes.LPVOID),
        ("lpszProgressTitle", wintypes.LPCWSTR),
    ]


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", _GUID), ("pid", wintypes.DWORD)]


class _PROPVARIANT(ctypes.Structure):
    _fields_ = [
        ("vt", wintypes.WORD),
        ("wReserved1", wintypes.WORD),
        ("wReserved2", wintypes.WORD),
        ("wReserved3", wintypes.WORD),
        ("pwszVal", wintypes.LPWSTR),
        ("pad", ctypes.c_void_p),
    ]


_IID_IPROPERTYSTORE = _GUID(
    0x886D8EEB, 0x8CF2, 0x4446, (ctypes.c_ubyte * 8)(0x8D, 0x02, 0xCD, 0xBA, 0x1D, 0xBD, 0xCF, 0x99)
)
_FMTID_APPUSERMODEL = _GUID(
    0x9F4C2855, 0x9F79, 0x4B39, (ctypes.c_ubyte * 8)(0xA8, 0xD0, 0xE1, 0xD4, 0x2D, 0xE1, 0xD5, 0xF3)
)
_PKEY_APPUSERMODEL_ID = _PROPERTYKEY(_FMTID_APPUSERMODEL, 5)
_PKEY_APPUSERMODEL_RELAUNCH_ICON = _PROPERTYKEY(_FMTID_APPUSERMODEL, 3)
_PKEY_APPUSERMODEL_RELAUNCH_DISPLAY_NAME = _PROPERTYKEY(_FMTID_APPUSERMODEL, 4)

_icon_cache_lock = threading.Lock()
_hicon_cache: dict[tuple[str, int], int] = {}
_branded_hwnds: set[tuple[int, str]] = set()


def _load_cached_hicon(ico_path: str, size: int) -> int:
    key = (os.path.normcase(ico_path), size)
    with _icon_cache_lock:
        existing = _hicon_cache.get(key)
        if existing:
            return existing
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.LoadImageW.argtypes = [
            wintypes.HINSTANCE,
            wintypes.LPCWSTR,
            wintypes.UINT,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
        ]
        user32.LoadImageW.restype = wintypes.HANDLE
        handle = user32.LoadImageW(None, ico_path, IMAGE_ICON, size, size, LR_LOADFROMFILE)
        val = int(handle or 0)
        if val:
            _hicon_cache[key] = val
        return val


def apply_pod_window_branding(
    hwnds: Iterable[int],
    *,
    profile_id: str,
    profile_name: str,
    icon_path: str | None = None,
) -> int:
    """为 EdgePod 启动的隔离浏览器窗口替换图标并分配独立任务栏分组（区别于本地原生 Edge）。"""
    if os.name != "nt":  # pragma: no cover
        return 0
    ico = icon_path or resolve_asset_path("pod_edge.ico") or resolve_asset_path("app.ico")
    if not ico or not os.path.isfile(ico):
        return 0

    hicon_big = _load_cached_hicon(ico, 32)
    hicon_small = _load_cached_hicon(ico, 16)
    if not hicon_big and not hicon_small:
        return 0

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SendMessageTimeoutW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
        wintypes.UINT,
        wintypes.UINT,
        ctypes.POINTER(ctypes.c_size_t),
    ]
    user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t

    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    ole32 = ctypes.WinDLL("ole32", use_last_error=True)
    shell32.SHGetPropertyStoreForWindow.argtypes = [
        wintypes.HWND,
        ctypes.POINTER(_GUID),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    shell32.SHGetPropertyStoreForWindow.restype = wintypes.LONG

    ole32.CoInitialize(None)
    applied = 0
    app_id = f"EdgePod.Browser.{profile_id[:12]}"
    relaunch_icon = f"{ico},0"
    relaunch_name = f"EdgePod - {profile_name}"

    for hwnd in hwnds:
        cache_key = (int(hwnd), profile_id)
        with _icon_cache_lock:
            if cache_key in _branded_hwnds:
                continue
        try:
            res_out = ctypes.c_size_t(0)
            if hicon_big:
                user32.SendMessageTimeoutW(
                    hwnd, WM_SETICON, ICON_BIG, hicon_big, SMTO_ABORTIFHUNG, 500, ctypes.byref(res_out)
                )
            if hicon_small:
                user32.SendMessageTimeoutW(
                    hwnd, WM_SETICON, ICON_SMALL, hicon_small, SMTO_ABORTIFHUNG, 500, ctypes.byref(res_out)
                )

            store_ptr = ctypes.c_void_p()
            hr = shell32.SHGetPropertyStoreForWindow(
                hwnd, ctypes.byref(_IID_IPROPERTYSTORE), ctypes.byref(store_ptr)
            )
            if hr == 0 and store_ptr.value:
                vtbl = ctypes.cast(store_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
                set_value = ctypes.WINFUNCTYPE(
                    wintypes.LONG,
                    ctypes.c_void_p,
                    ctypes.POINTER(_PROPERTYKEY),
                    ctypes.POINTER(_PROPVARIANT),
                )(vtbl[6])
                commit = ctypes.WINFUNCTYPE(wintypes.LONG, ctypes.c_void_p)(vtbl[7])
                release = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(vtbl[2])
                try:
                    pv_id = _PROPVARIANT(vt=VT_LPWSTR, pwszVal=app_id)
                    pv_ico = _PROPVARIANT(vt=VT_LPWSTR, pwszVal=relaunch_icon)
                    pv_name = _PROPVARIANT(vt=VT_LPWSTR, pwszVal=relaunch_name)
                    set_value(store_ptr, ctypes.byref(_PKEY_APPUSERMODEL_ID), ctypes.byref(pv_id))
                    set_value(store_ptr, ctypes.byref(_PKEY_APPUSERMODEL_RELAUNCH_ICON), ctypes.byref(pv_ico))
                    set_value(
                        store_ptr,
                        ctypes.byref(_PKEY_APPUSERMODEL_RELAUNCH_DISPLAY_NAME),
                        ctypes.byref(pv_name),
                    )
                    commit(store_ptr)
                finally:
                    release(store_ptr)

            with _icon_cache_lock:
                _branded_hwnds.add(cache_key)
            applied += 1
        except Exception:
            continue

    return applied


def _schedule_branding_after_launch(profile: Profile) -> None:
    """在后台短暂等待隔离 Edge 主窗口创建完成并自动应用 Pod 独立图标与任务栏分组。"""
    if os.name != "nt" or profile.app_mode:
        return

    def _worker() -> None:
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            st = get_single_profile_status(profile.data_dir)
            if st.running and st.browser_pids:
                wins = _find_top_level_windows_by_pids(set(st.browser_pids), visible_only=True)
                hwnds = [h for lst in wins.values() for h in lst]
                if hwnds:
                    apply_pod_window_branding(
                        hwnds,
                        profile_id=profile.id,
                        profile_name=profile.name,
                    )
                    return
            time.sleep(0.3)

    threading.Thread(target=_worker, daemon=True).start()


@dataclass
class EdgeProcessInfo:
    """单个运行中的 msedge.exe 进程信息。"""

    pid: int
    command_line: str
    user_data_dir_key: str
    is_browser_main: bool


@dataclass
class ProfileRuntimeStatus:
    """单个配置的运行态汇总。"""

    running: bool = False
    browser_pids: list[int] = field(default_factory=list)
    all_pids: list[int] = field(default_factory=list)
    window_count: int = 0

    @property
    def label(self) -> str:
        if not self.running:
            return "未运行"
        if self.window_count > 0:
            return f"运行中 ({self.window_count} 窗口)"
        return "后台运行中"


@dataclass
class CloseProfileResult:
    """优雅关闭结果。"""

    status: str  # "not_running" | "close_sent" | "no_window"
    windows_notified: int = 0
    pids: list[int] = field(default_factory=list)
    message: str = ""


@dataclass
class ForegroundEdgeMatch:
    """当前系统前台窗口与 EdgePod 配置的匹配结果。"""

    hwnd: int = 0
    pid: int = 0
    is_self: bool = False
    profile_id: str = ""
    profile_name: str = ""


def parse_windows_command_line(command_line: str) -> list[str]:
    """使用 Win32 CommandLineToArgvW 解析 Windows 命令行。"""
    text = (command_line or "").strip()
    if not text:
        return []
    if os.name != "nt":  # pragma: no cover
        return text.split()

    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    shell32.CommandLineToArgvW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
    shell32.CommandLineToArgvW.restype = ctypes.POINTER(wintypes.LPWSTR)
    kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel32.LocalFree.restype = wintypes.HLOCAL

    argc = ctypes.c_int(0)
    argv = shell32.CommandLineToArgvW(text, ctypes.byref(argc))
    if not argv:
        return []
    try:
        return [argv[i] for i in range(argc.value)]
    finally:
        kernel32.LocalFree(argv)


def extract_edge_cmdline_meta(command_line: str) -> tuple[str, bool]:
    """从 msedge.exe 命令行中提取归一化的 --user-data-dir 与是否为主浏览器进程。"""
    args = parse_windows_command_line(command_line)
    if not args:
        return "", False

    user_data_dir = ""
    has_type_flag = False
    i = 1  # 跳过可执行文件本身
    while i < len(args):
        token = args[i]
        lower = token.lower()
        if lower.startswith("--user-data-dir="):
            user_data_dir = token.split("=", 1)[1]
        elif lower == "--user-data-dir" and i + 1 < len(args):
            user_data_dir = args[i + 1]
            i += 1
        elif lower.startswith("--type=") or lower == "--type":
            has_type_flag = True
        i += 1

    key = normalize_path_key(user_data_dir) if user_data_dir else ""
    return key, (not has_type_flag)


def _get_process_command_line(pid: int) -> str:
    """使用 NtQueryInformationProcess(ProcessCommandLineInformation) 读取进程命令行。"""
    if os.name != "nt":  # pragma: no cover
        return ""

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    ntdll = ctypes.WinDLL("ntdll")

    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    ntdll.NtQueryInformationProcess.argtypes = [
        wintypes.HANDLE,
        wintypes.ULONG,
        wintypes.LPVOID,
        wintypes.ULONG,
        ctypes.POINTER(wintypes.ULONG),
    ]
    ntdll.NtQueryInformationProcess.restype = wintypes.LONG

    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""

    try:
        buf_size = wintypes.ULONG(0)
        status = (
            ntdll.NtQueryInformationProcess(
                handle,
                PROCESS_COMMAND_LINE_INFORMATION,
                None,
                0,
                ctypes.byref(buf_size),
            )
            & 0xFFFFFFFF
        )
        if status not in (STATUS_INFO_LENGTH_MISMATCH, STATUS_BUFFER_TOO_SMALL):
            return ""

        for _ in range(3):
            alloc_size = max(buf_size.value, 256)
            buf = ctypes.create_string_buffer(alloc_size)
            ret_len = wintypes.ULONG(0)
            status = (
                ntdll.NtQueryInformationProcess(
                    handle,
                    PROCESS_COMMAND_LINE_INFORMATION,
                    buf,
                    alloc_size,
                    ctypes.byref(ret_len),
                )
                & 0xFFFFFFFF
            )
            if status == 0:
                us = ctypes.cast(buf, ctypes.POINTER(UNICODE_STRING)).contents
                if not us.Buffer or us.Length == 0:
                    return ""
                return us.Buffer[: us.Length // 2]
            if status in (STATUS_INFO_LENGTH_MISMATCH, STATUS_BUFFER_TOO_SMALL):
                buf_size = ret_len
                continue
            return ""
        return ""
    finally:
        kernel32.CloseHandle(handle)


def get_process_session_id(pid: int) -> int | None:
    """获取指定 PID 所属的 Windows 登录会话 ID（用于隔离多用户并发会话）。"""
    if os.name != "nt" or not pid:  # pragma: no cover
        return None
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.ProcessIdToSessionId.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
        kernel32.ProcessIdToSessionId.restype = wintypes.BOOL
        sid = wintypes.DWORD(0)
        if kernel32.ProcessIdToSessionId(int(pid), ctypes.byref(sid)):
            return int(sid.value)
    except Exception:
        pass
    return None


def get_current_session_id() -> int | None:
    """获取当前 EdgePod 进程所属的 Windows 登录会话 ID。"""
    return get_process_session_id(os.getpid())


def enumerate_edge_processes() -> list[EdgeProcessInfo]:
    """扫描当前登录会话中运行的全部 msedge.exe 进程并提取其 --user-data-dir。"""
    if os.name != "nt":  # pragma: no cover
        return []

    my_session = get_current_session_id()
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
        return []

    results: list[EdgeProcessInfo] = []
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while ok:
            exe_name = entry.szExeFile.lower()
            if exe_name == "msedge.exe":
                pid = int(entry.th32ProcessID)
                if my_session is not None:
                    proc_sid = get_process_session_id(pid)
                    if proc_sid is not None and proc_sid != my_session:
                        ok = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
                        continue
                cmdline = _get_process_command_line(pid)
                if cmdline:
                    dir_key, is_main = extract_edge_cmdline_meta(cmdline)
                    if dir_key:
                        results.append(
                            EdgeProcessInfo(
                                pid=pid,
                                command_line=cmdline,
                                user_data_dir_key=dir_key,
                                is_browser_main=is_main,
                            )
                        )
            ok = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)

    return results


def _find_top_level_windows_by_pids(
    pids: set[int],
    *,
    visible_only: bool = True,
) -> dict[int, list[int]]:
    """查找指定 PID 集合对应的顶层窗口句柄（按 PID 分组）。"""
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
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int

    class_buf = ctypes.create_unicode_buffer(128)

    def _callback(hwnd: int, _lparam: int) -> bool:
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        pid_val = int(pid.value)
        if pid_val not in pids:
            return True
        if user32.GetWindow(hwnd, GW_OWNER):
            return True
        if visible_only and not user32.IsWindowVisible(hwnd):
            return True

        length = user32.GetClassNameW(hwnd, class_buf, len(class_buf))
        cls_name = class_buf.value[:length] if length > 0 else ""
        # Edge 主窗口与 --app 窗口类名均为 Chrome_WidgetWin_1
        if visible_only or cls_name == "Chrome_WidgetWin_1":
            windows_by_pid[pid_val].append(int(hwnd))
        return True

    user32.EnumWindows(WNDENUMPROC(_callback), 0)
    return windows_by_pid


def query_profiles_runtime_status(
    profiles: Iterable[Profile],
) -> dict[str, ProfileRuntimeStatus]:
    """批量查询每个配置的运行状态（返回 profile.id -> ProfileRuntimeStatus）。"""
    profile_list = list(profiles)
    statuses: dict[str, ProfileRuntimeStatus] = {
        p.id: ProfileRuntimeStatus() for p in profile_list
    }
    if not profile_list:
        return statuses

    processes = enumerate_edge_processes()
    if not processes:
        return statuses

    procs_by_dir: dict[str, list[EdgeProcessInfo]] = {}
    for proc in processes:
        procs_by_dir.setdefault(proc.user_data_dir_key, []).append(proc)

    candidate_pids: set[int] = set()
    matched_by_id: dict[str, list[EdgeProcessInfo]] = {}
    for prof in profile_list:
        dir_key = normalize_path_key(prof.data_dir)
        matched = procs_by_dir.get(dir_key, [])
        if matched:
            matched_by_id[prof.id] = matched
            for proc in matched:
                if proc.is_browser_main:
                    candidate_pids.add(proc.pid)

    windows_by_pid = _find_top_level_windows_by_pids(candidate_pids, visible_only=True)
    active_hwnds: set[int] = {h for lst in windows_by_pid.values() for h in lst}
    with _icon_cache_lock:
        if _branded_hwnds:
            _branded_hwnds.intersection_update({k for k in _branded_hwnds if k[0] in active_hwnds})

    prof_by_id = {p.id: p for p in profile_list}
    for prof_id, matched in matched_by_id.items():
        browser_pids = [p.pid for p in matched if p.is_browser_main]
        all_pids = [p.pid for p in matched]
        prof_hwnds = [h for pid in browser_pids for h in windows_by_pid.get(pid, [])]
        prof_obj = prof_by_id.get(prof_id)
        if prof_obj is not None and not prof_obj.app_mode and prof_hwnds:
            apply_pod_window_branding(
                prof_hwnds,
                profile_id=prof_obj.id,
                profile_name=prof_obj.name,
            )
        statuses[prof_id] = ProfileRuntimeStatus(
            running=True,
            browser_pids=browser_pids,
            all_pids=all_pids,
            window_count=len(prof_hwnds),
        )

    return statuses


def get_single_profile_status(data_dir: str) -> ProfileRuntimeStatus:
    """查询单个数据目录对应的 Edge 运行状态。"""
    dummy = Profile(id="single", name="single", data_dir=data_dir)
    return query_profiles_runtime_status([dummy])["single"]


def graceful_close_profile(data_dir: str) -> CloseProfileResult:
    """向指定配置的 Edge 顶层窗口发送 WM_CLOSE 正常关闭消息，绝不强杀进程。"""
    status = get_single_profile_status(data_dir)
    if not status.running:
        return CloseProfileResult(
            status="not_running",
            message="该配置当前未运行。",
        )

    target_pids = set(status.browser_pids or status.all_pids)
    windows_by_pid = _find_top_level_windows_by_pids(target_pids, visible_only=True)
    hwnds = [hwnd for pid in target_pids for hwnd in windows_by_pid.get(pid, [])]

    # 若没有可见窗口（例如托盘/后台驻留），尝试查找隐藏的 Chrome_WidgetWin_1 主窗口
    if not hwnds:
        hidden_by_pid = _find_top_level_windows_by_pids(target_pids, visible_only=False)
        hwnds = [hwnd for pid in target_pids for hwnd in hidden_by_pid.get(pid, [])]

    if not hwnds:
        return CloseProfileResult(
            status="no_window",
            pids=sorted(target_pids),
            message=(
                "检测到该配置仅在后台运行（无可用浏览器窗口），"
                "为避免损坏浏览器数据，未执行强杀。请在系统托盘或 Edge 设置中关闭后台运行。"
            ),
        )

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.PostMessageW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    user32.PostMessageW.restype = wintypes.BOOL

    notified = 0
    for hwnd in hwnds:
        if user32.PostMessageW(hwnd, WM_CLOSE, 0, 0):
            notified += 1

    return CloseProfileResult(
        status="close_sent",
        windows_notified=notified,
        pids=sorted(target_pids),
        message=f"已向 {notified} 个 Edge 窗口发送正常关闭请求，等待浏览器保存数据并退出…",
    )


def launch_edge_profile(
    profile: Profile,
    edge_exe: str,
    *,
    override_url: str | None = None,
    force_normal_window: bool = False,
) -> int:
    """确保数据目录存在并以隔离参数启动 Edge，返回新启动进程 PID。"""
    if not edge_exe or not os.path.isfile(edge_exe):
        raise FileNotFoundError(f"找不到 Microsoft Edge 可执行文件：{edge_exe or '(未设置)'}")

    data_dir = os.path.normpath(profile.data_dir.strip())
    os.makedirs(data_dir, exist_ok=True)

    args = build_edge_args(
        profile,
        override_url=override_url,
        force_normal_window=force_normal_window,
    )
    proc = subprocess.Popen(
        [edge_exe, *args],
        close_fds=True,
    )
    if override_url is None and not force_normal_window:
        _schedule_branding_after_launch(profile)
    elif not profile.app_mode or force_normal_window:
        _schedule_branding_after_launch(
            Profile(id=profile.id, name=profile.name, data_dir=profile.data_dir, app_mode=False)
        )
    return int(proc.pid)


def open_directory(path: str, *, create_if_missing: bool = True) -> str:
    """在 Windows 资源管理器中打开指定目录。"""
    norm = os.path.normpath(path.strip())
    if create_if_missing:
        os.makedirs(norm, exist_ok=True)
    elif not os.path.isdir(norm):
        raise FileNotFoundError(f"目录不存在：{norm}")

    if os.name == "nt":
        os.startfile(norm)
    return norm


def move_directory_to_recycle_bin(path: str) -> None:
    """使用 Win32 SHFileOperationW 将目录移入 Windows 回收站（可恢复）。"""
    if os.name != "nt":  # pragma: no cover
        raise OSError("仅支持在 Windows 上移入回收站。")

    norm = os.path.normpath(os.path.abspath(path))
    if not os.path.exists(norm):
        return

    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    shell32.SHFileOperationW.argtypes = [ctypes.POINTER(SHFILEOPSTRUCTW)]
    shell32.SHFileOperationW.restype = ctypes.c_int

    op = SHFILEOPSTRUCTW()
    op.hwnd = None
    op.wFunc = FO_DELETE
    # SHFileOperationW 要求 pFrom 以双空字符结尾
    op.pFrom = norm + "\0\0"
    op.pTo = None
    op.fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI
    op.fAnyOperationsAborted = False
    op.hNameMappings = None
    op.lpszProgressTitle = None

    ret = shell32.SHFileOperationW(ctypes.byref(op))
    if ret != 0 or op.fAnyOperationsAborted:
        raise OSError(
            f"移入回收站失败（错误码 {ret}，可能存在文件占用或权限不足）：{norm}"
        )
    if os.path.exists(norm):
        raise OSError(f"目录仍存在，可能存在文件被占用：{norm}")


def detect_foreground_edge_profile(profiles: Iterable[Profile]) -> ForegroundEdgeMatch:
    """快速检测当前 Windows 前台激活窗口是否属于某个 EdgePod 隔离 Edge 配置。"""
    if os.name != "nt":  # pragma: no cover
        return ForegroundEdgeMatch()

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetForegroundWindow.argtypes = []
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD

    hwnd = int(user32.GetForegroundWindow() or 0)
    if not hwnd:
        return ForegroundEdgeMatch()

    pid_dw = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid_dw))
    pid = int(pid_dw.value)
    if not pid:
        return ForegroundEdgeMatch(hwnd=hwnd)

    if pid == os.getpid():
        return ForegroundEdgeMatch(hwnd=hwnd, pid=pid, is_self=True)

    cmdline = _get_process_command_line(pid)
    if not cmdline:
        return ForegroundEdgeMatch(hwnd=hwnd, pid=pid)

    args = parse_windows_command_line(cmdline)
    if not args or os.path.basename(args[0]).lower() != "msedge.exe":
        return ForegroundEdgeMatch(hwnd=hwnd, pid=pid)

    dir_key, _is_main = extract_edge_cmdline_meta(cmdline)
    if not dir_key:
        return ForegroundEdgeMatch(hwnd=hwnd, pid=pid)

    for prof in profiles:
        if normalize_path_key(prof.data_dir) == dir_key:
            return ForegroundEdgeMatch(
                hwnd=hwnd,
                pid=pid,
                profile_id=prof.id,
                profile_name=prof.name,
            )

    return ForegroundEdgeMatch(hwnd=hwnd, pid=pid)


def focus_window(hwnd: int) -> bool:
    """将指定仍存在的可见窗口恢复并切回前台（供浮窗复制 2FA 后无缝回焦 Edge）。"""
    if os.name != "nt" or not hwnd:  # pragma: no cover
        return False

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindow.restype = wintypes.BOOL
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsIconic.restype = wintypes.BOOL
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL

    if not user32.IsWindow(hwnd) or not user32.IsWindowVisible(hwnd):
        return False
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    return bool(user32.SetForegroundWindow(hwnd))


def get_primary_dpi_scale() -> float:
    """获取当前进程主显示器 DPI 缩放倍率（如 1.0、1.25、1.5、2.0）。"""
    if os.name != "nt":  # pragma: no cover
        return 1.0
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        if hasattr(user32, "GetDpiForSystem"):
            user32.GetDpiForSystem.argtypes = []
            user32.GetDpiForSystem.restype = wintypes.UINT
            dpi = int(user32.GetDpiForSystem() or 96)
            if 96 <= dpi <= 480:
                return dpi / 96.0
    except Exception:
        pass
    return 1.0


def get_work_area_rect() -> tuple[int, int, int, int]:
    """返回主显示器工作区 (left, top, right, bottom)，自动避开任务栏。"""
    if os.name != "nt":  # pragma: no cover
        return (0, 0, 1280, 720)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SystemParametersInfoW.argtypes = [
        wintypes.UINT,
        wintypes.UINT,
        ctypes.POINTER(wintypes.RECT),
        wintypes.UINT,
    ]
    user32.SystemParametersInfoW.restype = wintypes.BOOL
    rect = wintypes.RECT()
    if user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0):
        return (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))
    return (0, 0, 1280, 720)


def get_logical_work_area_rect() -> tuple[int, int, int, int]:
    """返回换算为 96-DPI 逻辑坐标的主显示器工作区（供 pywebview x/y 定位，防高分屏越界）。"""
    left, top, right, bottom = get_work_area_rect()
    scale = get_primary_dpi_scale()
    if scale <= 1.0:
        return (left, top, right, bottom)
    return (
        int(round(left / scale)),
        int(round(top / scale)),
        int(round(right / scale)),
        int(round(bottom / scale)),
    )


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


def get_window_dpi_scale(hwnd: int) -> float:
    """获取指定窗口所在显示器的实时 DPI 缩放倍率（兼容多屏混合 DPI）。"""
    if os.name != "nt" or not hwnd:  # pragma: no cover
        return get_primary_dpi_scale()
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        if hasattr(user32, "GetDpiForWindow"):
            user32.GetDpiForWindow.argtypes = [wintypes.HWND]
            user32.GetDpiForWindow.restype = wintypes.UINT
            dpi = int(user32.GetDpiForWindow(hwnd) or 0)
            if 96 <= dpi <= 480:
                return dpi / 96.0
    except Exception:
        pass
    return get_primary_dpi_scale()


def get_window_raw_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """读取指定窗口当前物理屏幕坐标（含隐藏态，用于获取浮窗物理宽高与位置）。"""
    if os.name != "nt" or not hwnd:  # pragma: no cover
        return None
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindow.restype = wintypes.BOOL
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL
    if not user32.IsWindow(hwnd):
        return None
    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    return (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))


def get_window_visible_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """读取可见且未最小化窗口的精确可见边框（优先 DWM 真实边框，去除 Win11 隐形阴影）。"""
    if os.name != "nt" or not hwnd:  # pragma: no cover
        return None
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindow.restype = wintypes.BOOL
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsIconic.restype = wintypes.BOOL

    if not user32.IsWindow(hwnd) or not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
        return None

    try:
        dwmapi = ctypes.WinDLL("dwmapi")
        dwmapi.DwmGetWindowAttribute.argtypes = [
            wintypes.HWND,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        dwmapi.DwmGetWindowAttribute.restype = wintypes.LONG
        rect = wintypes.RECT()
        hr = dwmapi.DwmGetWindowAttribute(
            hwnd,
            DWMWA_EXTENDED_FRAME_BOUNDS,
            ctypes.byref(rect),
            ctypes.sizeof(rect),
        )
        if hr == 0 and rect.right > rect.left and rect.bottom > rect.top:
            return (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))
    except Exception:
        pass

    return get_window_raw_rect(hwnd)


def get_monitor_work_area_for_window(hwnd: int) -> tuple[int, int, int, int]:
    """获取指定窗口所在显示器的实时物理工作区（支持多屏、负坐标与任意任务栏位置）。"""
    if os.name != "nt" or not hwnd:  # pragma: no cover
        return get_work_area_rect()
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        user32.MonitorFromWindow.restype = wintypes.HANDLE
        user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MONITORINFO)]
        user32.GetMonitorInfoW.restype = wintypes.BOOL
        hmon = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        if hmon:
            mi = _MONITORINFO()
            mi.cbSize = ctypes.sizeof(_MONITORINFO)
            if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                w = mi.rcWork
                return (int(w.left), int(w.top), int(w.right), int(w.bottom))
    except Exception:
        pass
    return get_work_area_rect()


def set_window_topmost_pos(hwnd: int, x: int, y: int) -> bool:
    """以物理像素直接将置顶窗口移动到 (x, y)，绝不抢占前台焦点。"""
    if os.name != "nt" or not hwnd:  # pragma: no cover
        return False
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    user32.SetWindowPos.restype = wintypes.BOOL
    return bool(
        user32.SetWindowPos(
            hwnd,
            wintypes.HWND(HWND_TOPMOST),
            int(x),
            int(y),
            0,
            0,
            SWP_NOSIZE | SWP_NOACTIVATE,
        )
    )


def set_window_visible_no_activate(hwnd: int, visible: bool) -> bool:
    """切换窗口显隐而不抢占当前前台焦点（状态未变时跳过调用）。"""
    if os.name != "nt" or not hwnd:  # pragma: no cover
        return False
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindow.restype = wintypes.BOOL
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL
    if not user32.IsWindow(hwnd):
        return False
    cur_vis = bool(user32.IsWindowVisible(hwnd))
    if cur_vis == visible:
        return True
    user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE if visible else SW_HIDE)
    return True


def compute_docked_float_position(
    *,
    float_width: int,
    float_height: int,
    monitor_work_area: tuple[int, int, int, int],
    anchor_rect: tuple[int, int, int, int] | None = None,
    app_mode: bool = False,
    dpi_scale: float = 1.0,
    custom_offset: tuple[int, int] | None = None,
) -> tuple[int, int]:
    """计算浮窗在目标显示器工作区内的物理吸附坐标，并严格钳制在可视工作区内。"""
    wl, wt, wr, wb = monitor_work_area
    scale = max(1.0, min(4.0, float(dpi_scale or 1.0)))
    margin = max(8, int(round(10 * scale)))

    if anchor_rect is not None:
        al, at, ar, _ab = anchor_rect
        if custom_offset is not None:
            x = al + int(custom_offset[0])
            y = at + int(custom_offset[1])
        else:
            right_pad = int(round(18 * scale))
            top_pad = int(round((44 if app_mode else 94) * scale))
            x = ar - float_width - right_pad
            y = at + top_pad
    else:
        x = wr - float_width - int(round(22 * scale))
        y = wt + int(round(64 * scale))

    max_x = max(wl + margin, wr - float_width - margin)
    max_y = max(wt + margin, wb - float_height - margin)
    final_x = max(wl + margin, min(max_x, int(x)))
    final_y = max(wt + margin, min(max_y, int(y)))
    return (final_x, final_y)
