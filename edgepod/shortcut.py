"""获取真实 Windows 桌面路径并生成 Edge 隔离配置桌面快捷方式（.lnk）。"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import subprocess

from .edge_args import build_edge_args, format_windows_args
from .models import Profile, sanitize_filename
from .storage import resolve_asset_path


CREATE_NO_WINDOW = 0x08000000


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


# FOLDERID_Desktop = {B4BFCC3A-DB2C-424C-B029-7FE99A87C641}
FOLDERID_DESKTOP = GUID(
    0xB4BFCC3A,
    0xDB2C,
    0x424C,
    (ctypes.c_ubyte * 8)(0xB0, 0x29, 0x7F, 0xE9, 0x9A, 0x87, 0xC6, 0x41),
)


def get_desktop_dir() -> Path:
    """获取当前用户的真实桌面目录（兼容 OneDrive 桌面重定向）。"""
    if os.name == "nt":
        try:
            shell32 = ctypes.WinDLL("shell32", use_last_error=True)
            ole32 = ctypes.WinDLL("ole32", use_last_error=True)
            shell32.SHGetKnownFolderPath.argtypes = [
                ctypes.POINTER(GUID),
                wintypes.DWORD,
                wintypes.HANDLE,
                ctypes.POINTER(wintypes.LPWSTR),
            ]
            shell32.SHGetKnownFolderPath.restype = wintypes.LONG
            ole32.CoTaskMemFree.argtypes = [wintypes.LPVOID]
            ole32.CoTaskMemFree.restype = None

            path_ptr = wintypes.LPWSTR()
            hr = shell32.SHGetKnownFolderPath(
                ctypes.byref(FOLDERID_DESKTOP),
                0,
                None,
                ctypes.byref(path_ptr),
            )
            if hr == 0 and path_ptr.value:
                try:
                    return Path(path_ptr.value)
                finally:
                    ole32.CoTaskMemFree(path_ptr)
        except OSError:
            pass

    return Path.home() / "Desktop"


def build_shortcut_filename(profile_name: str) -> str:
    """生成安全的快捷方式文件名。"""
    safe_name = sanitize_filename(profile_name, fallback="Edge-Profile")
    return f"Edge - {safe_name}.lnk"


def create_desktop_shortcut(
    profile: Profile,
    edge_exe: str,
    *,
    desktop_dir: Path | str | None = None,
) -> Path:
    """使用系统自带 WScript.Shell COM 生成 Windows 桌面 .lnk 快捷方式。

    全部字段通过环境变量传入 PowerShell，彻底避免特殊字符转义与命令注入问题。
    """
    if not edge_exe or not os.path.isfile(edge_exe):
        raise FileNotFoundError(f"找不到 Microsoft Edge 可执行文件：{edge_exe or '(未设置)'}")

    target_dir = Path(desktop_dir) if desktop_dir is not None else get_desktop_dir()
    target_dir.mkdir(parents=True, exist_ok=True)

    lnk_path = target_dir / build_shortcut_filename(profile.name)
    args_str = format_windows_args(build_edge_args(profile))
    desc = f"EdgePod 隔离配置：{profile.name}"
    if profile.notes:
        desc = f"{desc} - {profile.notes}"
    desc = desc.replace("\r", " ").replace("\n", " ")[:240]

    pod_icon = resolve_asset_path("pod_edge.ico")
    icon_loc = f"{pod_icon},0" if pod_icon else f"{os.path.normpath(edge_exe)},0"

    env = os.environ.copy()
    env.update(
        {
            "EDGE_LNK_PATH": str(lnk_path),
            "EDGE_LNK_TARGET": os.path.normpath(edge_exe),
            "EDGE_LNK_ARGS": args_str,
            "EDGE_LNK_WORKDIR": str(Path(edge_exe).parent),
            "EDGE_LNK_DESC": desc,
            "EDGE_LNK_ICON": icon_loc,
        }
    )

    ps_script = (
        "$ErrorActionPreference = 'Stop'; "
        "$ws = New-Object -ComObject WScript.Shell; "
        "$sc = $ws.CreateShortcut($env:EDGE_LNK_PATH); "
        "$sc.TargetPath = $env:EDGE_LNK_TARGET; "
        "$sc.Arguments = $env:EDGE_LNK_ARGS; "
        "$sc.WorkingDirectory = $env:EDGE_LNK_WORKDIR; "
        "$sc.Description = $env:EDGE_LNK_DESC; "
        "$sc.IconLocation = $env:EDGE_LNK_ICON; "
        "$sc.Save()"
    )

    creationflags = CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            ps_script,
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
        creationflags=creationflags,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "未知错误").strip()
        raise RuntimeError(f"创建桌面快捷方式失败：{err}")

    if not lnk_path.is_file():
        raise RuntimeError(f"快捷方式未成功生成：{lnk_path}")

    return lnk_path
