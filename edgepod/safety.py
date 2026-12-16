"""删除本地目录的防误删安全校验。"""

from __future__ import annotations

import ctypes
from dataclasses import dataclass
import os
from pathlib import Path
from typing import Iterable

from .models import Profile, normalize_path_key


FILE_ATTRIBUTE_REPARSE_POINT = 0x0400
INVALID_FILE_ATTRIBUTES = 0xFFFFFFFF


@dataclass(frozen=True)
class DeleteSafetyResult:
    """目录删除前安全检查结果。"""

    allowed: bool
    reason: str
    normalized_target: str
    exists: bool
    file_count: int = 0
    total_bytes: int = 0
    truncated_scan: bool = False


def is_reparse_point(path: str) -> bool:
    """检测路径是否为符号链接或 Windows 目录联接（Junction / Reparse Point）。"""
    if not path:
        return False
    if os.path.islink(path):
        return True
    if os.name == "nt":
        try:
            attrs = ctypes.windll.kernel32.GetFileAttributesW(str(path))
            if attrs != INVALID_FILE_ATTRIBUTES and (attrs & FILE_ATTRIBUTE_REPARSE_POINT):
                return True
        except OSError:
            pass
    return False


def _has_reparse_in_relative_ancestors(target: Path, root: Path) -> bool:
    """检查从 root 到 target 之间的每一层目录是否包含符号链接/Junction。"""
    current = target
    root_key = normalize_path_key(str(root))
    visited: set[str] = set()
    while True:
        key = normalize_path_key(str(current))
        if not key or key in visited:
            break
        visited.add(key)
        if is_reparse_point(str(current)):
            return True
        if key == root_key:
            break
        parent = current.parent
        if parent == current:
            break
        current = parent
    return False


def _protected_system_paths() -> set[str]:
    """收集绝不允许删除的系统目录、用户关键目录、Edge 默认数据目录和本程序目录。"""
    raw_paths: list[str] = []
    for env_key in (
        "SystemRoot",
        "WINDIR",
        "ProgramFiles",
        "ProgramFiles(x86)",
        "ProgramData",
        "USERPROFILE",
        "APPDATA",
        "LOCALAPPDATA",
        "PUBLIC",
    ):
        val = os.environ.get(env_key)
        if val:
            raw_paths.append(val)

    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        raw_paths.append(os.path.join(local_app_data, "Microsoft", "Edge"))
        raw_paths.append(os.path.join(local_app_data, "Microsoft", "Edge", "User Data"))

    home = Path.home()
    for sub in ("Desktop", "Documents", "Downloads", "Pictures", "Videos", "OneDrive"):
        raw_paths.append(str(home / sub))

    # 本启动器自身目录及配置目录（兼容源码运行与打包 exe 运行）
    from .storage import app_base_dir

    app_root = app_base_dir()
    raw_paths.append(str(app_root))
    raw_paths.append(str(app_root / "data"))

    protected: set[str] = set()
    for path in raw_paths:
        try:
            protected.add(normalize_path_key(os.path.realpath(path)))
            protected.add(normalize_path_key(path))
        except OSError:
            continue
    return {p for p in protected if p}


def _is_same_or_inside(child_key: str, parent_key: str) -> bool:
    """判断 child_key 是否等于或在 parent_key 内部（要求均已归一化）。"""
    if not child_key or not parent_key:
        return False
    try:
        return os.path.commonpath([child_key, parent_key]) == parent_key
    except ValueError:
        # 不同盘符
        return False


def _is_strictly_inside(child_key: str, parent_key: str) -> bool:
    return child_key != parent_key and _is_same_or_inside(child_key, parent_key)


def estimate_dir_usage(path: str, max_files: int = 5000) -> tuple[int, int, bool]:
    """轻量估算目录内文件数量与总字节数，超过上限立即截断以防界面卡顿。"""
    file_count = 0
    total_bytes = 0
    truncated = False

    try:
        for dirpath, _, filenames in os.walk(path, followlinks=False):
            for name in filenames:
                file_count += 1
                if file_count > max_files:
                    truncated = True
                    return file_count - 1, total_bytes, truncated
                try:
                    total_bytes += os.path.getsize(os.path.join(dirpath, name))
                except OSError:
                    pass
    except OSError:
        pass
    return file_count, total_bytes, truncated


def format_bytes(size: int) -> str:
    """将字节数格式化为易读字符串。"""
    value = float(max(0, size))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024.0 or unit == "TB":
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.1f} {unit}"
        value /= 1024.0
    return f"{int(size)} B"


def validate_directory_for_deletion(
    *,
    target_dir: str,
    profiles_root: str,
    all_profiles: Iterable[Profile],
    deleting_profile_id: str,
    is_running: bool = False,
) -> DeleteSafetyResult:
    """对即将删除的本地数据目录执行多层防误删校验。"""
    raw_target = (target_dir or "").strip()
    if not raw_target or not os.path.isabs(raw_target):
        return DeleteSafetyResult(
            allowed=False,
            reason="目录路径无效或不是绝对路径，已禁止删除。",
            normalized_target=raw_target,
            exists=False,
        )

    norm_target = os.path.normpath(os.path.abspath(raw_target))
    drive, tail = os.path.splitdrive(norm_target)
    if drive and tail in ("", "\\", "/"):
        return DeleteSafetyResult(
            allowed=False,
            reason="禁止删除磁盘根目录。",
            normalized_target=norm_target,
            exists=os.path.exists(norm_target),
        )

    if not os.path.exists(norm_target):
        return DeleteSafetyResult(
            allowed=False,
            reason="本地目录尚不存在，无需删除磁盘文件（直接删除配置记录即可）。",
            normalized_target=norm_target,
            exists=False,
        )

    if not os.path.isdir(norm_target):
        return DeleteSafetyResult(
            allowed=False,
            reason="目标路径不是文件夹，已禁止删除。",
            normalized_target=norm_target,
            exists=True,
        )

    if is_running:
        return DeleteSafetyResult(
            allowed=False,
            reason="该配置对应的 Edge 正在运行，请先正常关闭后再删除本地目录。",
            normalized_target=norm_target,
            exists=True,
        )

    raw_root = (profiles_root or "").strip()
    if not raw_root or not os.path.isabs(raw_root):
        return DeleteSafetyResult(
            allowed=False,
            reason="受管数据根目录配置无效，已禁止删除本地目录。",
            normalized_target=norm_target,
            exists=True,
        )

    norm_root = os.path.normpath(os.path.abspath(raw_root))

    # 符号链接 / Windows Junction 防护
    if is_reparse_point(norm_target) or _has_reparse_in_relative_ancestors(
        Path(norm_target), Path(norm_root)
    ):
        return DeleteSafetyResult(
            allowed=False,
            reason="检测到目标路径或其上层包含符号链接/目录联接（Junction），为防止误删已禁止操作。",
            normalized_target=norm_target,
            exists=True,
        )

    real_target_key = normalize_path_key(os.path.realpath(norm_target))
    real_root_key = normalize_path_key(os.path.realpath(norm_root))

    # 必须是受管根目录下的严格子目录
    if not _is_strictly_inside(real_target_key, real_root_key):
        return DeleteSafetyResult(
            allowed=False,
            reason=(
                f"该目录不在受管根目录（{norm_root}）内。"
                "为防止误删，不支持在软件内删除受管根目录以外的目录，请手动前往资源管理器处理。"
            ),
            normalized_target=norm_target,
            exists=True,
        )

    # 系统/受保护目录防护
    protected = _protected_system_paths()
    for prot in protected:
        if real_target_key == prot or _is_same_or_inside(prot, real_target_key):
            return DeleteSafetyResult(
                allowed=False,
                reason="目标路径命中系统关键目录或受保护目录，已禁止删除。",
                normalized_target=norm_target,
                exists=True,
            )

    # 检查是否与其他配置共享、包含或嵌套同一目录
    for other in all_profiles:
        if other.id == deleting_profile_id:
            continue
        other_dir = (other.data_dir or "").strip()
        if not other_dir:
            continue
        other_key = normalize_path_key(os.path.realpath(other_dir))
        if (
            other_key == real_target_key
            or _is_same_or_inside(other_key, real_target_key)
            or _is_same_or_inside(real_target_key, other_key)
        ):
            return DeleteSafetyResult(
                allowed=False,
                reason=f"该目录与另一配置「{other.name}」存在共享或嵌套关系，已禁止删除。",
                normalized_target=norm_target,
                exists=True,
            )

    file_count, total_bytes, truncated = estimate_dir_usage(norm_target)
    return DeleteSafetyResult(
        allowed=True,
        reason="安全校验通过，删除时将移入 Windows 回收站。",
        normalized_target=norm_target,
        exists=True,
        file_count=file_count,
        total_bytes=total_bytes,
        truncated_scan=truncated,
    )
