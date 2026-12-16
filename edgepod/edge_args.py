"""Edge 可执行文件探测、启动参数拼接与命令预览格式化。"""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
from typing import Iterable

from .models import Profile

try:
    import winreg
except ImportError:  # pragma: no cover - non-Windows fallback
    winreg = None  # type: ignore[assignment]


_URL_SCHEME_PREFIXES = (
    "http://",
    "https://",
    "edge://",
    "about:",
    "file://",
)


def candidate_edge_paths() -> list[Path]:
    """返回 Windows 上常见的 Microsoft Edge 安装路径。"""
    candidates: list[Path] = []
    for env_key in ("ProgramFiles(x86)", "ProgramFiles", "LocalAppData"):
        base = os.environ.get(env_key)
        if base:
            candidates.append(Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe")
    # 兜底常见默认路径
    candidates.extend(
        [
            Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
            Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
        ]
    )
    deduped: list[Path] = []
    seen: set[str] = set()
    for path in candidates:
        key = os.path.normcase(str(path))
        if key not in seen:
            seen.add(key)
            deduped.append(path)
    return deduped


def _find_edge_in_registry() -> str | None:
    if winreg is None:
        return None
    reg_subkey = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe"
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(root, reg_subkey) as key:
                value, _ = winreg.QueryValueEx(key, None)
                if value and os.path.isfile(str(value)):
                    return str(value)
        except OSError:
            continue
    return None


def find_edge_executable(configured_path: str = "") -> str | None:
    """查找 msedge.exe 路径；优先使用用户手动配置的有效路径。"""
    manual = (configured_path or "").strip().strip('"')
    if manual and os.path.isfile(manual):
        return os.path.normpath(manual)

    for candidate in candidate_edge_paths():
        if candidate.is_file():
            return os.path.normpath(str(candidate))

    reg_path = _find_edge_in_registry()
    if reg_path:
        return os.path.normpath(reg_path)

    which_path = shutil.which("msedge") or shutil.which("msedge.exe")
    if which_path and os.path.isfile(which_path):
        return os.path.normpath(which_path)

    return None


def normalize_url(raw_url: str) -> str:
    """规范化启动网址；留空返回空串，缺省协议默认补 https://。"""
    text = (raw_url or "").strip()
    if not text:
        return ""
    lower = text.lower()
    if any(lower.startswith(prefix) for prefix in _URL_SCHEME_PREFIXES):
        return text
    return f"https://{text}"


def split_windows_flags(text: str) -> list[str]:
    """按空白拆分命令行参数，保留反斜杠并支持双引号包裹。"""
    tokens: list[str] = []
    current: list[str] = []
    in_quotes = False

    for ch in text.strip():
        if ch == '"':
            in_quotes = not in_quotes
        elif ch.isspace() and not in_quotes:
            if current:
                tokens.append("".join(current))
                current.clear()
        else:
            current.append(ch)

    if current:
        tokens.append("".join(current))
    return tokens


def parse_proxy_args(proxy_raw: str) -> list[str]:
    """将代理字段解析为 Edge 启动参数列表。

    - 留空：返回 []（不生效）
    - 填地址（如 http://127.0.0.1:7890 / socks5://127.0.0.1:1080）：转为 ["--proxy-server=..."]
    - 直接填完整参数（如 --proxy-server=... --proxy-bypass-list=...）：按参数拆分透传
    """
    text = (proxy_raw or "").strip()
    if not text:
        return []
    if text.startswith("--"):
        return split_windows_flags(text)
    return [f"--proxy-server={text}"]


CLEAN_PROFILE_FLAGS = (
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-sync",
    "--disable-features=msImplicitSignIn,msEdgeAccountConsistency",
)


def build_edge_args(
    profile: Profile,
    *,
    override_url: str | None = None,
    force_normal_window: bool = False,
) -> list[str]:
    """根据配置构建传给 msedge.exe 的参数列表（不含可执行文件本身）。"""
    data_dir = os.path.normpath(profile.data_dir.strip())
    args: list[str] = [f"--user-data-dir={data_dir}"]

    if not profile.allow_ms_sync:
        args.extend(CLEAN_PROFILE_FLAGS)
    if profile.disable_extensions:
        args.append("--disable-extensions")

    args.extend(parse_proxy_args(profile.proxy))

    raw_url = profile.startup_url if override_url is None else override_url
    url = normalize_url(raw_url)
    use_app_mode = profile.app_mode and not force_normal_window
    if use_app_mode:
        if url:
            args.append(f"--app={url}")
    elif url:
        args.append(url)

    return args


def format_windows_args(args: Iterable[str]) -> str:
    """按 Windows 命令行转义规则格式化参数字符串。"""
    return subprocess.list2cmdline(list(args))


def build_command_preview(profile: Profile, edge_exe: str | None = None) -> str:
    """生成可读的完整命令行预览。"""
    exe = edge_exe or "msedge.exe"
    return format_windows_args([exe, *build_edge_args(profile)])
