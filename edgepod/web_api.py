"""WebView2 前端与 Python 核心逻辑桥接层（pywebview JS API + 窗口启动）。"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import threading
from typing import Any

from . import __version__
from .codex_integration import (
    CodexDeviceLoginManager,
    find_codex_cli,
    get_codex_desktop_status,
    launch_codex_desktop,
    restart_codex_desktop,
)
from .codex_quota import (
    CODEX_USAGE_URL,
    CodexActiveQuotaResult,
    parse_usage_clipboard_text,
    query_codex_active_status,
)
from .edge_args import build_command_preview, find_edge_executable
from .models import (
    AppConfig,
    AppSettings,
    Profile,
    suggest_profile_dir,
    utc_now_iso,
    validate_profile_input,
)
from .safety import format_bytes, validate_directory_for_deletion
from .shortcut import create_desktop_shortcut
from .storage import ConfigLoadError, ConfigStore, app_base_dir, bundle_resource_dir
from .win_process import (
    ProfileRuntimeStatus,
    get_single_profile_status,
    graceful_close_profile,
    launch_edge_profile,
    move_directory_to_recycle_bin,
    open_directory,
    query_profiles_runtime_status,
)


CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002


def _set_windows_clipboard(text: str) -> None:
    """使用 Win32 API 可靠写入剪贴板（不依赖 WebView 剪贴板权限）。"""
    if os.name != "nt":  # pragma: no cover
        return
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = wintypes.BOOL
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL

    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = wintypes.LPVOID
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.restype = wintypes.BOOL
    kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalFree.restype = wintypes.HGLOBAL

    encoded = text.encode("utf-16-le") + b"\x00\x00"
    if not user32.OpenClipboard(None):
        raise OSError("无法打开系统剪贴板。")
    try:
        user32.EmptyClipboard()
        hmem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(encoded))
        if not hmem:
            raise OSError("分配剪贴板内存失败。")
        ptr = kernel32.GlobalLock(hmem)
        if not ptr:
            kernel32.GlobalFree(hmem)
            raise OSError("锁定剪贴板内存失败。")
        try:
            ctypes.memmove(ptr, encoded, len(encoded))
        finally:
            kernel32.GlobalUnlock(hmem)
        if not user32.SetClipboardData(CF_UNICODETEXT, hmem):
            kernel32.GlobalFree(hmem)
            raise OSError("写入系统剪贴板失败。")
    finally:
        user32.CloseClipboard()


def _get_windows_clipboard() -> str:
    """使用 Win32 API 读取剪贴板 Unicode 文本。"""
    if os.name != "nt":  # pragma: no cover
        return ""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
    user32.IsClipboardFormatAvailable.restype = wintypes.BOOL
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = wintypes.HANDLE
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL

    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = wintypes.LPVOID
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.restype = wintypes.BOOL

    if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
        return ""
    if not user32.OpenClipboard(None):
        raise OSError("无法打开系统剪贴板。")
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ""
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return ""
        try:
            return ctypes.wstring_at(ptr)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


class LauncherApi:
    """暴露给 WebView2 前端的桥接 API（内部状态全部使用下划线前缀，避免 pywebview 递归序列化）。"""

    def __init__(self, store: ConfigStore | None = None) -> None:
        self._store = store or ConfigStore()
        self._lock = threading.RLock()
        self._window: Any = None
        self._load_warning: str = ""
        self._config: AppConfig = self._load_initial_config()
        self._codex_login = CodexDeviceLoginManager()
        self._last_codex_quota: dict[str, Any] | None = None
        self._matched_codex_profile_id: str = self._config.settings.active_codex_profile_id

    def _attach_window(self, window: Any) -> None:
        self._window = window

    def _cleanup(self) -> None:
        self._codex_login.cancel()

    def _load_initial_config(self) -> AppConfig:
        try:
            return self._store.load()
        except ConfigLoadError as exc:
            msg = str(exc)
            if exc.backup_path:
                msg += f"（原损坏文件已备份至：{exc.backup_path}）"
            self._load_warning = msg
            return AppConfig()

    def _save_locked(self) -> None:
        self._store.save(self._config)

    def _find_profile_locked(self, profile_id: str) -> Profile | None:
        for prof in self._config.profiles:
            if prof.id == profile_id:
                return prof
        return None

    def _current_edge_exe_locked(self) -> str | None:
        return find_edge_executable(self._config.settings.edge_exe)

    def _current_codex_exe_locked(self) -> str | None:
        return find_codex_cli(self._config.settings.codex_exe)

    def _serialize_status(self, st: ProfileRuntimeStatus, data_dir: str) -> dict[str, Any]:
        return {
            "running": st.running,
            "browser_pids": list(st.browser_pids),
            "process_count": len(st.all_pids),
            "window_count": st.window_count,
            "label": st.label,
            "dir_exists": os.path.isdir(data_dir),
        }

    def _serialize_state_locked(self, *, include_runtime: bool = True) -> dict[str, Any]:
        edge_exe = self._current_edge_exe_locked()
        detected_edge = find_edge_executable("")
        codex_exe = self._current_codex_exe_locked()
        detected_codex = find_codex_cli("")
        codex_desktop = get_codex_desktop_status(check_installed=True)
        statuses = (
            query_profiles_runtime_status(self._config.profiles)
            if include_runtime
            else {}
        )

        items: list[dict[str, Any]] = []
        active_codex_id = self._matched_codex_profile_id or self._config.settings.active_codex_profile_id
        for prof in self._config.profiles:
            st = statuses.get(prof.id, ProfileRuntimeStatus())
            data = prof.to_dict()
            data["runtime"] = self._serialize_status(st, prof.data_dir)
            data["command_preview"] = build_command_preview(prof, edge_exe)
            data["is_active_codex"] = bool(active_codex_id and prof.id == active_codex_id)
            items.append(data)

        return {
            "version": __version__,
            "config_path": str(self._store.path),
            "app_dir": str(app_base_dir()),
            "edge_exe": edge_exe or "",
            "detected_edge": detected_edge or "",
            "codex_exe": codex_exe or "",
            "detected_codex": detected_codex or "",
            "codex_desktop": codex_desktop.to_dict(),
            "codex_quota": self._last_codex_quota,
            "matched_codex_profile_id": active_codex_id,
            "codex_usage_url": CODEX_USAGE_URL,
            "settings": self._config.settings.to_dict(),
            "profiles": items,
            "load_warning": self._load_warning,
        }

    def _apply_codex_quota_locked(
        self,
        result: CodexActiveQuotaResult,
        *,
        prefer_profile_id: str = "",
    ) -> str:
        """将当前 Codex 状态/额度与本地配置卡片对齐并持久化缓存，返回匹配到的 profile_id。"""
        self._last_codex_quota = result.to_dict()
        if not result.logged_in:
            self._matched_codex_profile_id = ""
            return ""

        email_cf = result.account_email.casefold() if result.account_email else ""
        target: Profile | None = None

        if prefer_profile_id:
            target = self._find_profile_locked(prefer_profile_id)
        if target is None and email_cf:
            for prof in self._config.profiles:
                if prof.codex_account_email and prof.codex_account_email.casefold() == email_cf:
                    target = prof
                    break
        if target is None and self._config.settings.active_codex_profile_id:
            cand = self._find_profile_locked(self._config.settings.active_codex_profile_id)
            if cand is not None:
                # 若候选卡片尚未绑定邮箱，或接口未返回邮箱，或邮箱一致，则匹配；
                # 若邮箱明显不同（用户在外部分切换了另一个账号），避免覆盖旧卡片快照。
                if (
                    not cand.codex_account_email
                    or not email_cf
                    or cand.codex_account_email.casefold() == email_cf
                ):
                    target = cand

        if target is None:
            self._matched_codex_profile_id = ""
            return ""

        changed = False
        if self._config.settings.active_codex_profile_id != target.id:
            self._config.settings.active_codex_profile_id = target.id
            changed = True

        if result.account_email:
            for other in self._config.profiles:
                if (
                    other.id != target.id
                    and other.codex_account_email
                    and other.codex_account_email.casefold() == email_cf
                ):
                    other.codex_account_email = ""
                    changed = True
            if target.codex_account_email != result.account_email:
                target.codex_account_email = result.account_email
                changed = True

        if result.snapshot is not None:
            target.quota_snapshot = result.snapshot
            changed = True

        self._matched_codex_profile_id = target.id
        if changed:
            try:
                self._save_locked()
            except Exception:
                pass
        return target.id

    # ---- 前端调用的公开方法 ----

    def get_state(self) -> dict[str, Any]:
        with self._lock:
            return self._serialize_state_locked(include_runtime=True)

    def refresh_statuses(self) -> dict[str, Any]:
        with self._lock:
            profiles = list(self._config.profiles)
        statuses = query_profiles_runtime_status(profiles)
        codex_desktop = get_codex_desktop_status(check_installed=False)
        mapped = {
            prof.id: self._serialize_status(
                statuses.get(prof.id, ProfileRuntimeStatus()),
                prof.data_dir,
            )
            for prof in profiles
        }
        return {"ok": True, "statuses": mapped, "codex_desktop": codex_desktop.to_dict()}

    def suggest_dir(self, name: str, exclude_id: str = "") -> dict[str, Any]:
        with self._lock:
            existing = {
                p.data_dir for p in self._config.profiles if not exclude_id or p.id != exclude_id
            }
            suggested = suggest_profile_dir(
                name or "",
                self._config.settings.profiles_root,
                existing,
            )
            return {"ok": True, "data_dir": suggested}

    def preview_command(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            edge_exe = self._current_edge_exe_locked()
            root = self._config.settings.profiles_root
        temp = Profile(
            name=str(payload.get("name") or "未命名").strip(),
            data_dir=str(payload.get("data_dir") or root).strip(),
            notes=str(payload.get("notes") or "").strip(),
            startup_url=str(payload.get("startup_url") or "").strip(),
            app_mode=bool(payload.get("app_mode", False)),
            proxy=str(payload.get("proxy") or "").strip(),
        )
        return {"ok": True, "command": build_command_preview(temp, edge_exe)}

    def save_profile(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            editing_id = str(payload.get("id") or "").strip() or None
            name = str(payload.get("name") or "").strip()
            raw_dir = str(payload.get("data_dir") or "").strip()
            data_dir = os.path.normpath(raw_dir) if raw_dir else ""
            startup_url = str(payload.get("startup_url") or "").strip()
            app_mode = bool(payload.get("app_mode", False))
            proxy = str(payload.get("proxy") or "").strip()
            notes = str(payload.get("notes") or "").strip()

            errors = validate_profile_input(
                name=name,
                data_dir=data_dir,
                startup_url=startup_url,
                app_mode=app_mode,
                proxy=proxy,
                existing_profiles=self._config.profiles,
                editing_id=editing_id,
            )
            if errors:
                return {"ok": False, "errors": errors}

            now = utc_now_iso()
            if editing_id:
                existing = self._find_profile_locked(editing_id)
                if existing is None:
                    return {"ok": False, "errors": ["要编辑的配置不存在。"]}
                updated = Profile(
                    id=existing.id,
                    name=name,
                    data_dir=data_dir,
                    notes=notes,
                    startup_url=startup_url,
                    app_mode=app_mode,
                    proxy=proxy,
                    codex_account_email=existing.codex_account_email,
                    quota_snapshot=existing.quota_snapshot,
                    created_at=existing.created_at,
                    updated_at=now,
                )
                for idx, item in enumerate(self._config.profiles):
                    if item.id == editing_id:
                        self._config.profiles[idx] = updated
                        break
                saved = updated
                msg = f"已更新配置「{saved.name}」。"
            else:
                created = Profile(
                    name=name,
                    data_dir=data_dir,
                    notes=notes,
                    startup_url=startup_url,
                    app_mode=app_mode,
                    proxy=proxy,
                    created_at=now,
                    updated_at=now,
                )
                self._config.profiles.append(created)
                saved = created
                msg = f"已创建配置「{saved.name}」。"

            try:
                self._save_locked()
            except Exception as exc:
                return {"ok": False, "errors": [f"保存配置失败：{exc}"]}

            return {
                "ok": True,
                "message": msg,
                "profile_id": saved.id,
                "state": self._serialize_state_locked(include_runtime=True),
            }

    def duplicate_profile(self, profile_id: str) -> dict[str, Any]:
        with self._lock:
            prof = self._find_profile_locked(profile_id)
            if prof is None:
                return {"ok": False, "message": "未找到要复制的配置。"}

            base_name = f"{prof.name} 副本"
            existing_names = {p.name.casefold() for p in self._config.profiles}
            name = base_name
            idx = 2
            while name.casefold() in existing_names:
                name = f"{base_name} {idx}"
                idx += 1

            new_dir = suggest_profile_dir(
                name,
                self._config.settings.profiles_root,
                {p.data_dir for p in self._config.profiles},
            )
            clone = Profile(
                name=name,
                data_dir=new_dir,
                notes=prof.notes,
                startup_url=prof.startup_url,
                app_mode=prof.app_mode,
                proxy=prof.proxy,
            )
            self._config.profiles.append(clone)
            try:
                self._save_locked()
            except Exception as exc:
                return {"ok": False, "message": f"保存配置失败：{exc}"}

            return {
                "ok": True,
                "profile_id": clone.id,
                "message": f"已复制为「{clone.name}」（已分配独立目录）。",
                "state": self._serialize_state_locked(include_runtime=True),
            }

    def launch_profile(self, profile_id: str) -> dict[str, Any]:
        with self._lock:
            prof = self._find_profile_locked(profile_id)
            edge_exe = self._current_edge_exe_locked()

        if prof is None:
            return {"ok": False, "message": "未找到对应配置。"}
        if not edge_exe:
            return {
                "ok": False,
                "message": "未能自动检测到 Microsoft Edge，请在「设置」中手动指定 msedge.exe 路径。",
            }

        try:
            pid = launch_edge_profile(prof, edge_exe)
        except Exception as exc:
            return {"ok": False, "message": f"启动 Edge 失败：{exc}"}

        return {
            "ok": True,
            "pid": pid,
            "message": f"已启动「{prof.name}」（PID {pid}）。",
        }

    def close_profile(self, profile_id: str) -> dict[str, Any]:
        with self._lock:
            prof = self._find_profile_locked(profile_id)
        if prof is None:
            return {"ok": False, "status": "not_found", "message": "未找到对应配置。"}

        res = graceful_close_profile(prof.data_dir)
        return {
            "ok": res.status in ("close_sent", "not_running"),
            "status": res.status,
            "windows_notified": res.windows_notified,
            "message": res.message,
        }

    def open_profile_dir(self, profile_id: str) -> dict[str, Any]:
        with self._lock:
            prof = self._find_profile_locked(profile_id)
        if prof is None:
            return {"ok": False, "message": "未找到对应配置。"}
        try:
            opened = open_directory(prof.data_dir, create_if_missing=True)
        except Exception as exc:
            return {"ok": False, "message": f"打开目录失败：{exc}"}
        return {"ok": True, "path": opened, "message": f"已打开数据目录：{opened}"}

    def create_shortcut(self, profile_id: str) -> dict[str, Any]:
        with self._lock:
            prof = self._find_profile_locked(profile_id)
            edge_exe = self._current_edge_exe_locked()
        if prof is None:
            return {"ok": False, "message": "未找到对应配置。"}
        if not edge_exe:
            return {
                "ok": False,
                "message": "未能自动检测到 Microsoft Edge，请先在「设置」中指定 msedge.exe 路径。",
            }
        try:
            lnk_path = create_desktop_shortcut(prof, edge_exe)
        except Exception as exc:
            return {"ok": False, "message": f"生成桌面快捷方式失败：{exc}"}
        return {
            "ok": True,
            "path": str(lnk_path),
            "message": f"已生成桌面快捷方式：{lnk_path.name}",
        }

    def check_delete_safety(self, profile_id: str) -> dict[str, Any]:
        with self._lock:
            prof = self._find_profile_locked(profile_id)
            if prof is None:
                return {"ok": False, "message": "未找到对应配置。"}
            root = self._config.settings.profiles_root
            profiles_snapshot = list(self._config.profiles)

        live_status = get_single_profile_status(prof.data_dir)
        safety = validate_directory_for_deletion(
            target_dir=prof.data_dir,
            profiles_root=root,
            all_profiles=profiles_snapshot,
            deleting_profile_id=prof.id,
            is_running=live_status.running,
        )
        size_text = format_bytes(safety.total_bytes) + ("+" if safety.truncated_scan else "")
        return {
            "ok": True,
            "profile_id": prof.id,
            "profile_name": prof.name,
            "is_running": live_status.running,
            "allowed": safety.allowed,
            "reason": safety.reason,
            "normalized_target": safety.normalized_target,
            "exists": safety.exists,
            "file_count": safety.file_count,
            "size_text": size_text,
            "truncated_scan": safety.truncated_scan,
        }

    def delete_profile(
        self,
        profile_id: str,
        delete_directory: bool = False,
        confirm_name: str = "",
    ) -> dict[str, Any]:
        with self._lock:
            prof = self._find_profile_locked(profile_id)
            if prof is None:
                return {"ok": False, "message": "未找到对应配置。"}
            root = self._config.settings.profiles_root
            profiles_snapshot = list(self._config.profiles)

        if delete_directory:
            if (confirm_name or "").strip() != prof.name:
                return {
                    "ok": False,
                    "message": f"二次确认名称不匹配，请输入完整配置名称「{prof.name}」。",
                }
            live_status = get_single_profile_status(prof.data_dir)
            recheck = validate_directory_for_deletion(
                target_dir=prof.data_dir,
                profiles_root=root,
                all_profiles=profiles_snapshot,
                deleting_profile_id=prof.id,
                is_running=live_status.running,
            )
            if not recheck.allowed:
                return {"ok": False, "message": f"安全校验拦截：{recheck.reason}"}
            try:
                move_directory_to_recycle_bin(recheck.normalized_target)
            except Exception as exc:
                return {
                    "ok": False,
                    "message": f"移入回收站失败，已中止删除以保护配置记录：{exc}",
                }

        with self._lock:
            self._config.profiles = [p for p in self._config.profiles if p.id != prof.id]
            if self._config.settings.active_codex_profile_id == prof.id:
                self._config.settings.active_codex_profile_id = ""
            if self._matched_codex_profile_id == prof.id:
                self._matched_codex_profile_id = ""
            try:
                self._save_locked()
            except Exception as exc:
                return {"ok": False, "message": f"保存配置失败：{exc}"}
            state = self._serialize_state_locked(include_runtime=True)

        msg = (
            f"已删除配置「{prof.name}」，并将本地数据目录移入 Windows 回收站。"
            if delete_directory
            else f"已删除配置记录「{prof.name}」（本地数据目录已保留）。"
        )
        return {"ok": True, "message": msg, "state": state}

    def save_settings(self, payload: dict[str, Any]) -> dict[str, Any]:
        root = str(payload.get("profiles_root") or "").strip()
        edge_exe = str(payload.get("edge_exe") or "").strip().strip('"')
        codex_exe = str(payload.get("codex_exe") or "").strip().strip('"')
        raw_refresh = payload.get("auto_refresh_seconds", 3)
        raw_theme = str(payload.get("theme") or "system").strip().lower()

        errors: list[str] = []
        if not root or not os.path.isabs(root):
            errors.append("默认数据根目录必须是有效的绝对路径。")
        if edge_exe and not os.path.isfile(edge_exe):
            errors.append(f"找不到指定的 Edge 文件：{edge_exe}")
        if codex_exe and not os.path.isfile(codex_exe):
            errors.append(f"找不到指定的 Codex CLI 文件：{codex_exe}")
        try:
            refresh = int(raw_refresh)
            if refresh < 0 or refresh > 60:
                raise ValueError
        except (TypeError, ValueError):
            errors.append("自动刷新间隔必须是 0 到 60 之间的整数。")
            refresh = 3

        theme = raw_theme if raw_theme in ("system", "light", "dark") else "system"
        if errors:
            return {"ok": False, "errors": errors}

        with self._lock:
            prev_active = self._config.settings.active_codex_profile_id
            self._config.settings = AppSettings(
                profiles_root=os.path.normpath(root),
                edge_exe=os.path.normpath(edge_exe) if edge_exe else "",
                codex_exe=os.path.normpath(codex_exe) if codex_exe else "",
                auto_refresh_seconds=refresh,
                theme=theme,
                active_codex_profile_id=prev_active,
            )
            try:
                self._save_locked()
            except Exception as exc:
                return {"ok": False, "errors": [f"保存设置失败：{exc}"]}
            state = self._serialize_state_locked(include_runtime=True)

        return {"ok": True, "message": "全局设置已保存。", "state": state}

    def set_theme(self, theme: str) -> dict[str, Any]:
        cleaned = (theme or "system").strip().lower()
        if cleaned not in ("system", "light", "dark"):
            cleaned = "system"
        with self._lock:
            self._config.settings.theme = cleaned
            try:
                self._save_locked()
            except Exception:
                pass
        return {"ok": True, "theme": cleaned}

    def open_config_dir(self) -> dict[str, Any]:
        try:
            opened = open_directory(str(self._store.path.parent), create_if_missing=True)
            return {"ok": True, "path": opened, "message": f"已打开配置目录：{opened}"}
        except Exception as exc:
            return {"ok": False, "message": f"打开配置目录失败：{exc}"}

    def pick_directory(self, initial_dir: str = "") -> dict[str, Any]:
        if self._window is None:
            return {"ok": False, "path": ""}
        import webview

        directory = (initial_dir or "").strip()
        if not directory or not os.path.isdir(directory):
            with self._lock:
                root = self._config.settings.profiles_root
            directory = root if os.path.isdir(root) else ""

        result = self._window.create_file_dialog(
            webview.FileDialog.FOLDER,
            directory=directory,
        )
        if result and len(result) > 0:
            return {"ok": True, "path": os.path.normpath(str(result[0]))}
        return {"ok": False, "path": ""}

    def pick_edge_exe(self) -> dict[str, Any]:
        if self._window is None:
            return {"ok": False, "path": ""}
        import webview

        detected = find_edge_executable("")
        directory = str(Path(detected).parent) if detected else ""
        result = self._window.create_file_dialog(
            webview.FileDialog.OPEN,
            directory=directory,
            file_types=("Microsoft Edge (msedge.exe)", "可执行文件 (*.exe)"),
        )
        if result and len(result) > 0:
            return {"ok": True, "path": os.path.normpath(str(result[0]))}
        return {"ok": False, "path": ""}

    def pick_codex_exe(self) -> dict[str, Any]:
        if self._window is None:
            return {"ok": False, "path": ""}
        import webview

        detected = find_codex_cli("")
        directory = str(Path(detected).parent) if detected else ""
        result = self._window.create_file_dialog(
            webview.FileDialog.OPEN,
            directory=directory,
            file_types=("Codex CLI (codex.exe;codex.cmd)", "可执行文件 (*.exe;*.cmd)"),
        )
        if result and len(result) > 0:
            return {"ok": True, "path": os.path.normpath(str(result[0]))}
        return {"ok": False, "path": ""}

    # ---- Codex 设备码登录联动与 Codex 桌面端管理 ----

    def start_codex_device_login(self, profile_id: str, method: str = "browser") -> dict[str, Any]:
        with self._lock:
            prof = self._find_profile_locked(profile_id)
            edge_exe = self._current_edge_exe_locked()
            codex_exe = self._current_codex_exe_locked()

        if prof is None:
            return {"ok": False, "message": "未找到对应的 Edge 隔离配置。"}
        if not edge_exe:
            return {
                "ok": False,
                "message": "未能检测到 Microsoft Edge，请先在「设置」中指定 msedge.exe 路径。",
            }
        if not codex_exe:
            return {
                "ok": False,
                "message": "未能检测到本机 codex CLI，请确认已安装 Codex 或在「设置」中手动指定 codex.exe 路径。",
            }

        return self._codex_login.start(
            profile=prof,
            edge_exe=edge_exe,
            codex_exe=codex_exe,
            method=method,
            copy_clipboard_fn=_set_windows_clipboard,
        )

    def get_codex_login_status(self, session_id: str = "") -> dict[str, Any]:
        return self._codex_login.get_status(session_id)

    def reopen_codex_auth_page(self) -> dict[str, Any]:
        return self._codex_login.reopen_in_edge()

    def cancel_codex_device_login(self) -> dict[str, Any]:
        return self._codex_login.cancel()

    def get_codex_desktop_info(self) -> dict[str, Any]:
        st = get_codex_desktop_status(check_installed=True)
        return {"ok": True, "desktop": st.to_dict()}

    def restart_codex_desktop_app(self) -> dict[str, Any]:
        res = restart_codex_desktop(wait_timeout=10.0)
        res["desktop"] = get_codex_desktop_status(check_installed=False).to_dict()
        return res

    def launch_codex_desktop_app(self) -> dict[str, Any]:
        ok, msg = launch_codex_desktop()
        return {
            "ok": ok,
            "message": msg,
            "desktop": get_codex_desktop_status(check_installed=False).to_dict(),
        }

    # ---- Codex 额度查询、Usage 页面打开与剪贴板额度导入 ----

    def refresh_codex_quota(self, prefer_profile_id: str = "") -> dict[str, Any]:
        with self._lock:
            codex_exe = self._current_codex_exe_locked()

        result = query_codex_active_status(codex_exe)
        with self._lock:
            matched_id = self._apply_codex_quota_locked(
                result,
                prefer_profile_id=(prefer_profile_id or "").strip(),
            )
            state = self._serialize_state_locked(include_runtime=True)

        return {
            "ok": result.ok,
            "codex_quota": result.to_dict(),
            "matched_profile_id": matched_id,
            "message": result.status_text,
            "state": state,
        }

    def bind_active_codex_profile(self, profile_id: str) -> dict[str, Any]:
        with self._lock:
            prof = self._find_profile_locked(profile_id)
            if prof is None:
                return {"ok": False, "message": "未找到对应配置。"}
            codex_exe = self._current_codex_exe_locked()

        result = query_codex_active_status(codex_exe)
        with self._lock:
            if result.logged_in:
                self._apply_codex_quota_locked(result, prefer_profile_id=prof.id)
            else:
                self._config.settings.active_codex_profile_id = prof.id
                self._matched_codex_profile_id = prof.id
                try:
                    self._save_locked()
                except Exception:
                    pass
            state = self._serialize_state_locked(include_runtime=True)

        return {
            "ok": True,
            "message": f"已将当前 Codex 生效账号关联至「{prof.name}」。",
            "state": state,
        }

    def open_usage_page(self, profile_id: str) -> dict[str, Any]:
        with self._lock:
            prof = self._find_profile_locked(profile_id)
            edge_exe = self._current_edge_exe_locked()

        if prof is None:
            return {"ok": False, "message": "未找到对应配置。"}
        if not edge_exe:
            return {
                "ok": False,
                "message": "未能自动检测到 Microsoft Edge，请先在「设置」中指定 msedge.exe 路径。",
            }

        try:
            launch_edge_profile(
                prof,
                edge_exe,
                override_url=CODEX_USAGE_URL,
                force_normal_window=True,
            )
        except Exception as exc:
            return {"ok": False, "message": f"打开 Usage 页面失败：{exc}"}

        return {
            "ok": True,
            "url": CODEX_USAGE_URL,
            "message": f"已在「{prof.name}」隔离 Edge 打开 Codex Usage 页面；复制页面额度文本后点击「导入额度」即可更新卡片。",
        }

    def import_usage_from_clipboard(
        self,
        profile_id: str,
        raw_text: str = "",
    ) -> dict[str, Any]:
        with self._lock:
            prof = self._find_profile_locked(profile_id)
        if prof is None:
            return {"ok": False, "message": "未找到对应配置。"}

        text = (raw_text or "").strip()
        if not text:
            try:
                text = _get_windows_clipboard()
            except Exception as exc:
                return {"ok": False, "message": f"读取剪贴板失败：{exc}"}

        try:
            snapshot = parse_usage_clipboard_text(text)
        except ValueError as exc:
            return {"ok": False, "code": "parse_failed", "message": str(exc)}

        with self._lock:
            target = self._find_profile_locked(profile_id)
            if target is None:
                return {"ok": False, "message": "未找到对应配置。"}
            prev = target.quota_snapshot
            if prev is not None:
                if not snapshot.plan_type and prev.plan_type:
                    snapshot.plan_type = prev.plan_type
                if not snapshot.account_email and prev.account_email:
                    snapshot.account_email = prev.account_email
            elif target.codex_account_email:
                snapshot.account_email = target.codex_account_email

            target.quota_snapshot = snapshot
            try:
                self._save_locked()
            except Exception as exc:
                return {"ok": False, "message": f"保存额度快照失败：{exc}"}
            state = self._serialize_state_locked(include_runtime=True)

        parts: list[str] = []
        if snapshot.primary and snapshot.primary.used_percent is not None:
            rem5 = max(0, round(100 - snapshot.primary.used_percent))
            parts.append(f"5h 剩余 {rem5}%")
        if snapshot.secondary and snapshot.secondary.used_percent is not None:
            rem7 = max(0, round(100 - snapshot.secondary.used_percent))
            parts.append(f"周剩余 {rem7}%")
        summary = " · ".join(parts) if parts else "已记录重置时间"
        return {
            "ok": True,
            "message": f"已更新「{prof.name}」额度快照（{summary}）。",
            "snapshot": snapshot.to_dict(),
            "state": state,
        }

    def read_clipboard_text(self) -> dict[str, Any]:
        try:
            return {"ok": True, "text": _get_windows_clipboard()}
        except Exception as exc:
            return {"ok": False, "text": "", "message": str(exc)}

    def copy_to_clipboard(self, text: str) -> dict[str, Any]:
        try:
            _set_windows_clipboard(str(text or ""))
            return {"ok": True, "message": "已复制到剪贴板。"}
        except Exception as exc:
            return {"ok": False, "message": f"复制失败：{exc}"}


def _resolve_icon_path() -> str | None:
    candidates = [
        bundle_resource_dir().parent / "assets" / "app.ico",
        app_base_dir() / "assets" / "app.ico",
        Path(__file__).resolve().parent.parent / "assets" / "app.ico",
    ]
    for path in candidates:
        if path.is_file():
            return str(path)
    return None


def _webview_storage_dir() -> str:
    """将 WebView2 自身运行缓存放在 LocalAppData，保持绿色软件目录清爽无垃圾。"""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        path = Path(local_app_data) / "EdgePod" / "WebView2"
    else:
        path = app_base_dir() / "data" / "webview_cache"
    path.mkdir(parents=True, exist_ok=True)
    return str(path)


def run_webview_app(store: ConfigStore | None = None, *, debug: bool = False) -> None:
    """启动基于 Windows 11 系统原生 WebView2 的现代 GUI 桌面应用。"""
    import webview

    api = LauncherApi(store=store)
    web_index = bundle_resource_dir() / "web" / "index.html"
    if not web_index.is_file():
        raise FileNotFoundError(f"找不到前端入口文件：{web_index}")

    icon_path = _resolve_icon_path()
    window = webview.create_window(
        title="EdgePod",
        url=str(web_index),
        js_api=api,
        width=1140,
        height=720,
        min_size=(920, 600),
        resizable=True,
        text_select=True,
        background_color="#F3F6FA",
    )
    api._attach_window(window)
    window.events.closed += api._cleanup

    webview.start(
        gui="edgechromium",
        http_server=True,
        private_mode=True,
        storage_path=_webview_storage_dir(),
        icon=icon_path,
        debug=debug,
    )
