"""WebView2 前端与 Python 核心逻辑桥接层（pywebview JS API + 窗口启动）。"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from datetime import datetime
import os
from pathlib import Path
import threading
import time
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
    CodexActiveQuotaResult,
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
from .totp import (
    TotpDecryptError,
    TotpError,
    can_read_stored_totp,
    convert_totp_storage,
    decode_totp_from_storage,
    detect_totp_storage,
    encode_totp_for_storage,
    generate_totp,
    normalize_storage_mode,
)
from .updater import (
    GITHUB_RELEASES_PAGE,
    UpdateManager,
    normalize_version_str,
    open_release_url,
)
from .win_process import (
    ProfileRuntimeStatus,
    compute_docked_float_position,
    detect_foreground_edge_profile,
    focus_window,
    get_logical_work_area_rect,
    get_monitor_work_area_for_window,
    get_single_profile_status,
    get_window_dpi_scale,
    get_window_raw_rect,
    get_window_visible_rect,
    graceful_close_profile,
    launch_edge_profile,
    move_directory_to_recycle_bin,
    open_directory,
    query_profiles_runtime_status,
    set_window_topmost_pos,
    set_window_visible_no_activate,
)


CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
MIN_QUOTA_REFRESH_COOLDOWN_SEC = 30.0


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


class LauncherApi:
    """暴露给 WebView2 前端的桥接 API（内部状态全部使用下划线前缀，避免 pywebview 递归序列化）。"""

    def __init__(
        self,
        store: ConfigStore | None = None,
        *,
        updater: UpdateManager | None = None,
    ) -> None:
        self._store = store or ConfigStore()
        self._lock = threading.RLock()
        self._window: Any = None
        self._float_window: Any = None
        self._companion_stop_event: threading.Event = threading.Event()
        self._companion_started: bool = False
        self._float_spawning: bool = False
        self._float_mode: str = "auto"  # "auto" | "pinned"
        self._float_pinned_profile_id: str = ""
        self._last_fg_edge_profile_id: str = ""
        self._last_fg_edge_hwnd: int = 0
        self._float_docked_hwnd: int = 0
        self._float_last_applied_pos: tuple[int, int] | None = None
        self._float_custom_offsets: dict[int, tuple[int, int]] = {}
        self._dismissed_edge_hwnds: set[int] = set()
        self._load_warning: str = ""
        self._config: AppConfig = self._load_initial_config()
        self._codex_login = CodexDeviceLoginManager()
        self._updater = updater or UpdateManager()
        self._last_codex_quota: dict[str, Any] | None = None
        self._last_quota_query_mono: float = 0.0
        self._last_quota_query_iso: str = ""
        self._matched_codex_profile_id: str = self._config.settings.active_codex_profile_id

    def _attach_window(self, window: Any) -> None:
        self._window = window

    def _on_float_closed(self) -> None:
        with self._lock:
            self._float_window = None
            self._float_docked_hwnd = 0
            self._float_last_applied_pos = None

    def _cleanup(self) -> None:
        self._codex_login.cancel()
        if self._updater.get_status().get("phase") != "applying":
            self._updater.cancel_download()
        self._companion_stop_event.set()
        with self._lock:
            float_win = self._float_window
            self._float_window = None
        if float_win is not None:
            try:
                float_win.destroy()
            except Exception:
                pass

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
            # 绝不向前端状态树暴露原始/密文 2FA 密钥，仅下发状态元数据
            data.pop("totp_secret", None)
            data["has_totp"] = bool(prof.totp_secret)
            data["totp_storage"] = detect_totp_storage(prof.totp_secret)
            data["totp_readable"] = (
                can_read_stored_totp(prof.totp_secret) if prof.totp_secret else False
            )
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
            "last_quota_query_at": self._last_quota_query_iso,
            "matched_codex_profile_id": active_codex_id,
            "settings": self._config.settings.to_dict(),
            "profiles": items,
            "load_warning": self._load_warning,
            "update": self._updater.get_status(),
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

        # 仅当用户未手动覆盖订阅到期日时，自动填充只读解码得到的到期日期
        if result.subscription_expires_date and target.subscription_expires_source != "manual":
            if (
                target.subscription_expires_at != result.subscription_expires_date
                or target.subscription_expires_source != "codex-jwt"
            ):
                target.subscription_expires_at = result.subscription_expires_date
                target.subscription_expires_source = "codex-jwt"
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
            allow_ms_sync=bool(payload.get("allow_ms_sync", False)),
            disable_extensions=bool(payload.get("disable_extensions", False)),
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
            allow_ms_sync = bool(payload.get("allow_ms_sync", False))
            disable_extensions = bool(payload.get("disable_extensions", False))
            sub_expires = str(payload.get("subscription_expires_at") or "").strip()
            sub_reset_auto = bool(payload.get("reset_subscription_auto", False))
            totp_secret_input = str(payload.get("totp_secret_input") or "").strip()
            totp_clear = bool(payload.get("totp_clear", False))
            totp_mode = normalize_storage_mode(
                payload.get("totp_storage_mode") or self._config.settings.totp_storage_mode
            )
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
            if sub_expires:
                try:
                    datetime.strptime(sub_expires, "%Y-%m-%d")
                except ValueError:
                    errors.append("订阅到期日期格式无效，应为 YYYY-MM-DD（例如 2027-01-09）。")

            existing = self._find_profile_locked(editing_id) if editing_id else None
            if editing_id and existing is None:
                return {"ok": False, "errors": ["要编辑的配置不存在。"]}

            new_totp_secret = ""
            if totp_clear:
                new_totp_secret = ""
            elif totp_secret_input:
                try:
                    new_totp_secret = encode_totp_for_storage(totp_secret_input, totp_mode)
                except (TotpError, TotpDecryptError) as exc:
                    errors.append(str(exc))
            elif existing is not None and existing.totp_secret:
                if detect_totp_storage(existing.totp_secret) != totp_mode:
                    converted, _did_convert, conv_err = convert_totp_storage(
                        existing.totp_secret, totp_mode
                    )
                    if conv_err:
                        errors.append(f"无法切换现有 2FA 密钥存储方式：{conv_err}")
                    else:
                        new_totp_secret = converted
                else:
                    new_totp_secret = existing.totp_secret

            if errors:
                return {"ok": False, "errors": errors}

            now = utc_now_iso()
            if editing_id and existing is not None:
                if sub_reset_auto:
                    sub_source = ""
                    sub_expires = ""
                elif sub_expires != existing.subscription_expires_at:
                    sub_source = "manual" if sub_expires else ""
                else:
                    sub_source = existing.subscription_expires_source
                updated = Profile(
                    id=existing.id,
                    name=name,
                    data_dir=data_dir,
                    notes=notes,
                    startup_url=startup_url,
                    app_mode=app_mode,
                    proxy=proxy,
                    allow_ms_sync=allow_ms_sync,
                    disable_extensions=disable_extensions,
                    subscription_expires_at=sub_expires,
                    subscription_expires_source=sub_source,
                    totp_secret=new_totp_secret,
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
                    allow_ms_sync=allow_ms_sync,
                    disable_extensions=disable_extensions,
                    subscription_expires_at=sub_expires,
                    subscription_expires_source="manual" if sub_expires else "",
                    totp_secret=new_totp_secret,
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
                allow_ms_sync=prof.allow_ms_sync,
                disable_extensions=prof.disable_extensions,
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
        raw_quota_mins = payload.get("quota_refresh_minutes", 0)
        quota_on_focus = bool(payload.get("quota_refresh_on_focus", False))
        totp_storage_mode = normalize_storage_mode(payload.get("totp_storage_mode") or "dpapi")
        migrate_existing_totp = bool(payload.get("migrate_existing_totp", False))
        has_auto_float = "auto_totp_float" in payload
        has_auto_check_updates = "auto_check_updates" in payload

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

        try:
            quota_mins = int(raw_quota_mins)
            if quota_mins not in (0, 15, 30, 60):
                raise ValueError
        except (TypeError, ValueError):
            errors.append("Codex 额度定时刷新仅支持 关闭 / 15 / 30 / 60 分钟。")
            quota_mins = 0

        theme = raw_theme if raw_theme in ("system", "light", "dark") else "system"
        if errors:
            return {"ok": False, "errors": errors}

        converted_count = 0
        failed_names: list[str] = []
        should_close_auto_float = False
        with self._lock:
            prev_active = self._config.settings.active_codex_profile_id
            prev_ignored_update = self._config.settings.ignored_update_version
            auto_totp_float = (
                bool(payload.get("auto_totp_float"))
                if has_auto_float
                else self._config.settings.auto_totp_float
            )
            auto_check_updates = (
                bool(payload.get("auto_check_updates"))
                if has_auto_check_updates
                else self._config.settings.auto_check_updates
            )
            self._config.settings = AppSettings(
                profiles_root=os.path.normpath(root),
                edge_exe=os.path.normpath(edge_exe) if edge_exe else "",
                codex_exe=os.path.normpath(codex_exe) if codex_exe else "",
                auto_refresh_seconds=refresh,
                theme=theme,
                active_codex_profile_id=prev_active,
                quota_refresh_minutes=quota_mins,
                quota_refresh_on_focus=quota_on_focus,
                totp_storage_mode=totp_storage_mode,
                auto_totp_float=auto_totp_float,
                auto_check_updates=auto_check_updates,
                ignored_update_version=prev_ignored_update,
            )
            if auto_totp_float:
                self._dismissed_edge_hwnds.clear()
            elif self._float_window is not None and self._float_mode == "auto":
                should_close_auto_float = True
            if migrate_existing_totp:
                for prof in self._config.profiles:
                    if not prof.totp_secret:
                        continue
                    new_val, did_conv, err_msg = convert_totp_storage(
                        prof.totp_secret, totp_storage_mode
                    )
                    if err_msg:
                        failed_names.append(prof.name)
                    elif did_conv:
                        prof.totp_secret = new_val
                        prof.updated_at = utc_now_iso()
                        converted_count += 1
            try:
                self._save_locked()
            except Exception as exc:
                return {"ok": False, "errors": [f"保存设置失败：{exc}"]}
            state = self._serialize_state_locked(include_runtime=True)

        if should_close_auto_float:
            self._destroy_float_window(record_dismiss=False)

        msg = "全局设置已保存。"
        if migrate_existing_totp:
            mode_label = "DPAPI 本机加密" if totp_storage_mode == "dpapi" else "便携明文"
            if converted_count > 0:
                msg = f"全局设置已保存，并将 {converted_count} 个配置的 2FA 密钥转换为{mode_label}。"
            if failed_names:
                msg += f"（以下配置因跨设备加密无法自动转换：{'、'.join(failed_names)}）"
        return {"ok": True, "message": msg, "state": state}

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

    # ---- Codex 额度查询与卡片关联（内置 30 秒防连点冷却） ----

    def refresh_codex_quota(
        self,
        prefer_profile_id: str = "",
        force: bool = False,
    ) -> dict[str, Any]:
        now_mono = time.monotonic()
        with self._lock:
            elapsed = now_mono - self._last_quota_query_mono
            if (
                not force
                and self._last_quota_query_mono > 0
                and elapsed < MIN_QUOTA_REFRESH_COOLDOWN_SEC
            ):
                remain = int(MIN_QUOTA_REFRESH_COOLDOWN_SEC - elapsed + 0.99)
                return {
                    "ok": False,
                    "throttled": True,
                    "cooldown_remaining": remain,
                    "message": f"为降低账号风控风险，请等待 {remain} 秒后再刷新额度。",
                    "codex_quota": self._last_codex_quota,
                }
            codex_exe = self._current_codex_exe_locked()

        result = query_codex_active_status(codex_exe)
        with self._lock:
            self._last_quota_query_mono = time.monotonic()
            self._last_quota_query_iso = utc_now_iso()
            matched_id = self._apply_codex_quota_locked(
                result,
                prefer_profile_id=(prefer_profile_id or "").strip(),
            )
            state = self._serialize_state_locked(include_runtime=True)

        return {
            "ok": result.ok,
            "throttled": False,
            "cooldown_remaining": int(MIN_QUOTA_REFRESH_COOLDOWN_SEC),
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
            self._last_quota_query_mono = time.monotonic()
            self._last_quota_query_iso = utc_now_iso()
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

    def copy_to_clipboard(self, text: str) -> dict[str, Any]:
        try:
            _set_windows_clipboard(str(text or ""))
            return {"ok": True, "message": "已复制到剪贴板。"}
        except Exception as exc:
            return {"ok": False, "message": f"复制失败：{exc}"}

    # ---- 本地离线 2FA (TOTP) 验证码生成 ----

    def get_profile_totp(self, profile_id: str) -> dict[str, Any]:
        with self._lock:
            prof = self._find_profile_locked(profile_id)
            if prof is None:
                return {"ok": False, "message": "未找到对应配置。"}
            stored = prof.totp_secret
            name = prof.name
            pid = prof.id

        if not stored:
            return {
                "ok": False,
                "profile_id": pid,
                "profile_name": name,
                "storage_mode": "",
                "message": f"配置「{name}」尚未设置 2FA 密钥，可在「编辑配置」中添加。",
            }

        storage_mode = detect_totp_storage(stored)
        try:
            cfg = decode_totp_from_storage(stored)
            res = generate_totp(cfg)
        except TotpDecryptError as exc:
            return {
                "ok": False,
                "decrypt_failed": True,
                "profile_id": pid,
                "profile_name": name,
                "storage_mode": storage_mode,
                "message": str(exc),
            }
        except TotpError as exc:
            return {
                "ok": False,
                "profile_id": pid,
                "profile_name": name,
                "storage_mode": storage_mode,
                "message": str(exc),
            }

        return {
            "ok": True,
            "profile_id": pid,
            "profile_name": name,
            "storage_mode": storage_mode,
            **res.to_dict(),
        }

    def preview_totp(self, raw_secret: str) -> dict[str, Any]:
        """纯内存离线算码（用于顶栏临时 2FA 算码器及表单输入实时校验，绝不落盘）。"""
        try:
            res = generate_totp(str(raw_secret or ""))
        except TotpError as exc:
            return {"ok": False, "message": str(exc)}
        return {"ok": True, **res.to_dict()}

    # ---- 隔离 Edge 伴随式迷你 2FA 浮窗（启动隔离 Edge 自动出现，关闭 Edge 自动消失，多屏防越界） ----

    @staticmethod
    def _get_webview_hwnd(win: Any) -> int:
        if win is None:
            return 0
        try:
            native = getattr(win, "native", None)
            handle = getattr(native, "Handle", None)
            if handle is not None:
                return int(handle.ToInt64())
        except Exception:
            pass
        return 0

    def _start_companion_monitor(self) -> None:
        with self._lock:
            if self._companion_started:
                return
            self._companion_started = True
            self._companion_stop_event.clear()

        def _worker() -> None:
            while not self._companion_stop_event.is_set():
                try:
                    self._sync_float_window_once()
                except Exception:
                    pass
                interval = 0.15 if self._float_window is not None else 0.25
                self._companion_stop_event.wait(interval)

        threading.Thread(target=_worker, daemon=True).start()

    def _destroy_float_window(self, *, record_dismiss: bool = False) -> None:
        with self._lock:
            if record_dismiss and self._float_mode == "auto" and self._float_docked_hwnd:
                self._dismissed_edge_hwnds.add(self._float_docked_hwnd)
            float_win = self._float_window
            self._float_window = None
            self._float_docked_hwnd = 0
            self._float_last_applied_pos = None
            if not record_dismiss and self._float_mode == "auto":
                self._last_fg_edge_hwnd = 0
        if float_win is not None:
            def _destroy() -> None:
                try:
                    float_win.destroy()
                except Exception:
                    pass

            threading.Timer(0.03, _destroy).start()

    def _spawn_float_window(
        self,
        *,
        mode: str,
        pinned_profile_id: str = "",
        anchor_hwnd: int = 0,
        anchor_prof: Profile | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            if self._float_spawning:
                return {"ok": True, "already_open": True}
            if self._float_window is not None:
                return {"ok": True, "already_open": True}
            self._float_spawning = True
            theme = self._config.settings.theme

        try:
            html_path = bundle_resource_dir() / "web" / "totp_float.html"
            if not html_path.is_file():
                return {"ok": False, "message": f"找不到浮窗模板文件：{html_path}"}
            html_content = html_path.read_text(encoding="utf-8")

            import webview

            # WinForms 设置 FormBorderStyle=None 后会扣掉默认标题栏与边框，预留余量确保内容区完整
            width, height = 332, 194
            left, top, right, bottom = get_logical_work_area_rect()
            pos_x = max(left + 16, right - width - 24)
            pos_y = min(max(top + 16, top + 64), max(top + 16, bottom - height - 20))

            if anchor_hwnd:
                edge_rect = get_window_visible_rect(anchor_hwnd)
                mon_work = get_monitor_work_area_for_window(anchor_hwnd)
                dpi = get_window_dpi_scale(anchor_hwnd)
                if edge_rect is not None:
                    phys_x, phys_y = compute_docked_float_position(
                        float_width=int(round(width * dpi)),
                        float_height=int(round(height * dpi)),
                        monitor_work_area=mon_work,
                        anchor_rect=edge_rect,
                        app_mode=bool(anchor_prof.app_mode) if anchor_prof else False,
                        dpi_scale=dpi,
                    )
                    pos_x = int(round(phys_x / max(1.0, dpi)))
                    pos_y = int(round(phys_y / max(1.0, dpi)))

            bg_color = "#1C2128" if theme == "dark" else "#F8FAFC"
            float_win = webview.create_window(
                title="EdgePod 2FA",
                html=html_content,
                js_api=self,
                width=width,
                height=height,
                x=pos_x,
                y=pos_y,
                resizable=False,
                on_top=True,
                frameless=True,
                easy_drag=True,
                background_color=bg_color,
            )
            float_win.events.closed += self._on_float_closed

            with self._lock:
                self._float_window = float_win
                self._float_mode = mode
                self._float_pinned_profile_id = pinned_profile_id if mode == "pinned" else ""
                self._float_docked_hwnd = anchor_hwnd if mode == "auto" else 0
                self._float_last_applied_pos = None
                if anchor_hwnd and anchor_prof is not None:
                    self._last_fg_edge_hwnd = anchor_hwnd
                    self._last_fg_edge_profile_id = anchor_prof.id

            # 自动伴随弹出时立刻精确定位并将焦点平滑交回隔离 Edge，不打断用户输入
            if anchor_hwnd:
                def _align_and_refocus() -> None:
                    time.sleep(0.12)
                    try:
                        hwnd = self._get_webview_hwnd(float_win)
                        if hwnd:
                            frect = get_window_raw_rect(hwnd)
                            erect = get_window_visible_rect(anchor_hwnd)
                            if frect and erect:
                                fw = max(240, frect[2] - frect[0])
                                fh = max(120, frect[3] - frect[1])
                                mw = get_monitor_work_area_for_window(anchor_hwnd)
                                dp = get_window_dpi_scale(anchor_hwnd)
                                nx, ny = compute_docked_float_position(
                                    float_width=fw,
                                    float_height=fh,
                                    monitor_work_area=mw,
                                    anchor_rect=erect,
                                    app_mode=bool(anchor_prof.app_mode) if anchor_prof else False,
                                    dpi_scale=dp,
                                )
                                set_window_topmost_pos(hwnd, nx, ny)
                                with self._lock:
                                    self._float_last_applied_pos = (nx, ny)
                        focus_window(anchor_hwnd)
                    except Exception:
                        pass

                threading.Thread(target=_align_and_refocus, daemon=True).start()

            return {"ok": True, "already_open": False}
        except Exception as exc:
            return {"ok": False, "message": f"打开迷你 2FA 浮窗失败：{exc}"}
        finally:
            with self._lock:
                self._float_spawning = False

    def _sync_float_window_once(self) -> None:
        """单次伴随同步：隔离 Edge 出现时自动弹出吸附、切离自动隐藏、关闭隔离 Edge 自动销毁。"""
        with self._lock:
            float_win = self._float_window
            profiles = list(self._config.profiles)
            auto_enabled = bool(self._config.settings.auto_totp_float)
            mode = self._float_mode
            last_applied = self._float_last_applied_pos
            docked_hwnd = self._float_docked_hwnd
            dismissed = set(self._dismissed_edge_hwnds)
            is_spawning = self._float_spawning

        if is_spawning:
            return

        by_id = {p.id: p for p in profiles}
        has_any_totp = any(bool(p.totp_secret) for p in profiles)

        # 未打开浮窗且未开启伴随/无任何 2FA 配置时零开销直接返回
        if float_win is None and (not auto_enabled or not has_any_totp):
            return

        fg = detect_foreground_edge_profile(profiles)
        fg_is_edge = bool(fg.profile_id and fg.hwnd)
        fg_prof = by_id.get(fg.profile_id) if fg_is_edge else None
        fg_edge_has_totp = bool(fg_prof and fg_prof.totp_secret)

        # 阶段 A：当前尚无浮窗 -> 仅当前台切入「绑定了 2FA 的隔离 Edge」且未被本次会话手动关闭时自动弹出
        if float_win is None:
            if (
                auto_enabled
                and fg_is_edge
                and fg_edge_has_totp
                and fg.hwnd not in dismissed
                and get_window_visible_rect(fg.hwnd) is not None
            ):
                self._spawn_float_window(
                    mode="auto",
                    anchor_hwnd=fg.hwnd,
                    anchor_prof=fg_prof,
                )
            return

        # 阶段 B：浮窗已存在
        float_hwnd = self._get_webview_hwnd(float_win)
        if not float_hwnd:
            return
        float_rect = get_window_raw_rect(float_hwnd)
        if float_rect is None:
            return

        cur_fx, cur_fy = float_rect[0], float_rect[1]
        fw = max(240, float_rect[2] - float_rect[0])
        fh = max(120, float_rect[3] - float_rect[1])
        fg_is_float = bool(fg.hwnd and fg.hwnd == float_hwnd)

        # 1. 自动模式下：如果所伴随的隔离 Edge 窗口已经关闭，且当前不在另一个带 2FA 的隔离 Edge 中 -> 自动销毁浮窗
        if mode == "auto" and docked_hwnd and not (fg_is_edge and fg_edge_has_totp):
            if get_window_raw_rect(docked_hwnd) is None:
                with self._lock:
                    self._dismissed_edge_hwnds = {
                        h for h in self._dismissed_edge_hwnds if get_window_raw_rect(h) is not None
                    }
                self._destroy_float_window(record_dismiss=False)
                return

        # 2. 用户正在操作/拖动浮窗本身：保持可见且记录相对 Edge 的自定义偏移
        if fg_is_float:
            set_window_visible_no_activate(float_hwnd, True)
            if last_applied is not None and (
                abs(cur_fx - last_applied[0]) > 6 or abs(cur_fy - last_applied[1]) > 6
            ):
                if docked_hwnd:
                    edge_rect = get_window_visible_rect(docked_hwnd)
                    if edge_rect is not None:
                        with self._lock:
                            self._float_custom_offsets[docked_hwnd] = (
                                cur_fx - edge_rect[0],
                                cur_fy - edge_rect[1],
                            )
                with self._lock:
                    self._float_last_applied_pos = (cur_fx, cur_fy)
            return

        # 3. 锁定模式：始终置顶可见，并在多屏/分辨率变化时兜底防越界
        if mode == "pinned":
            if fg_is_edge:
                with self._lock:
                    self._last_fg_edge_profile_id = fg.profile_id
                    self._last_fg_edge_hwnd = fg.hwnd
            mon_work = get_monitor_work_area_for_window(float_hwnd)
            wl, wt, wr, wb = mon_work
            if cur_fx < wl or cur_fy < wt or (cur_fx + fw) > wr or (cur_fy + fh) > wb:
                dpi = get_window_dpi_scale(float_hwnd)
                nx, ny = compute_docked_float_position(
                    float_width=fw,
                    float_height=fh,
                    monitor_work_area=mon_work,
                    anchor_rect=None,
                    dpi_scale=dpi,
                )
                set_window_topmost_pos(float_hwnd, nx, ny)
                with self._lock:
                    self._float_last_applied_pos = (nx, ny)
            set_window_visible_no_activate(float_hwnd, True)
            return

        # 4. 自动模式 + 前台是带 2FA 的隔离 Edge -> 吸附到该 Edge 右上角并无焦点显示
        if fg_is_edge and fg_edge_has_totp and fg.hwnd not in dismissed:
            edge_rect = get_window_visible_rect(fg.hwnd)
            if edge_rect is not None:
                mon_work = get_monitor_work_area_for_window(fg.hwnd)
                dpi = get_window_dpi_scale(fg.hwnd)
                with self._lock:
                    custom_off = self._float_custom_offsets.get(fg.hwnd)
                    self._last_fg_edge_profile_id = fg.profile_id
                    self._last_fg_edge_hwnd = fg.hwnd
                    self._float_docked_hwnd = fg.hwnd
                nx, ny = compute_docked_float_position(
                    float_width=fw,
                    float_height=fh,
                    monitor_work_area=mon_work,
                    anchor_rect=edge_rect,
                    app_mode=bool(fg_prof.app_mode) if fg_prof else False,
                    dpi_scale=dpi,
                    custom_offset=custom_off,
                )
                if abs(nx - cur_fx) >= 2 or abs(ny - cur_fy) >= 2:
                    set_window_topmost_pos(float_hwnd, nx, ny)
                with self._lock:
                    self._float_last_applied_pos = (nx, ny)
                set_window_visible_no_activate(float_hwnd, True)
                return

        # 5. 自动模式下切到其他任何窗口（含 EdgePod 主窗、未绑 2FA 的 Edge、IDE、聊天软件、桌面）-> 自动隐藏
        set_window_visible_no_activate(float_hwnd, False)

    def toggle_auto_totp_float(self) -> dict[str, Any]:
        """一键开启/关闭「隔离 Edge 自动伴随 2FA 浮窗」。"""
        should_close = False
        with self._lock:
            new_val = not bool(self._config.settings.auto_totp_float)
            self._config.settings.auto_totp_float = new_val
            if new_val:
                self._dismissed_edge_hwnds.clear()
            elif self._float_window is not None and self._float_mode == "auto":
                should_close = True
            try:
                self._save_locked()
            except Exception as exc:
                return {"ok": False, "message": f"保存设置失败：{exc}"}
            state = self._serialize_state_locked(include_runtime=True)

        if should_close:
            self._destroy_float_window(record_dismiss=False)

        msg = (
            "已开启隔离 Edge 伴随 2FA 浮窗：打开带 2FA 的隔离 Edge 时自动浮现，关闭 Edge 后自动消失。"
            if new_val
            else "已关闭隔离 Edge 自动伴随 2FA 浮窗。"
        )
        return {"ok": True, "enabled": new_val, "message": msg, "state": state}

    def open_totp_float_window(self, profile_id: str = "") -> dict[str, Any]:
        """手动弹出迷你 2FA 浮窗（传入 profile_id 时以锁定置顶模式打开，便于随时对照查看）。"""
        clean_id = str(profile_id or "").strip()
        with self._lock:
            self._dismissed_edge_hwnds.clear()
            target_prof: Profile | None = None
            if clean_id:
                target_prof = self._find_profile_locked(clean_id)
                if target_prof is None:
                    return {"ok": False, "message": "未找到对应配置。"}
            else:
                for p in self._config.profiles:
                    if p.totp_secret:
                        target_prof = p
                        break
            existing = self._float_window

        if target_prof is None:
            return {"ok": False, "message": "还没有配置绑定 2FA 密钥，请先在「编辑配置」中添加。"}

        mode = "pinned"
        pinned_id = target_prof.id
        mode_msg = f"已弹出迷你 2FA 浮窗（当前锁定「{target_prof.name}」，在浮窗顶部可切回自动伴随模式）。"

        if existing is not None:
            with self._lock:
                self._float_mode = mode
                self._float_pinned_profile_id = pinned_id
                self._float_last_applied_pos = None
            hwnd = self._get_webview_hwnd(existing)
            if hwnd:
                set_window_visible_no_activate(hwnd, True)
            self._sync_float_window_once()
            return {"ok": True, "already_open": True, "message": mode_msg}

        res = self._spawn_float_window(mode=mode, pinned_profile_id=pinned_id)
        if not res.get("ok"):
            return res
        return {"ok": True, "already_open": False, "message": mode_msg}

    def close_totp_float_window(self) -> dict[str, Any]:
        self._destroy_float_window(record_dismiss=True)
        return {"ok": True}

    def set_totp_float_target(self, mode: str = "auto", profile_id: str = "") -> dict[str, Any]:
        clean_mode = "pinned" if str(mode or "").strip().lower() == "pinned" else "auto"
        clean_id = str(profile_id or "").strip()
        with self._lock:
            if clean_mode == "pinned" and clean_id and self._find_profile_locked(clean_id):
                self._float_mode = "pinned"
                self._float_pinned_profile_id = clean_id
            else:
                self._float_mode = "auto"
                self._float_pinned_profile_id = ""
                self._float_custom_offsets.clear()
                self._float_last_applied_pos = None
                self._dismissed_edge_hwnds.clear()
        return self.get_totp_float_state()

    def get_totp_float_state(self) -> dict[str, Any]:
        with self._lock:
            profiles = list(self._config.profiles)
            theme = self._config.settings.theme
            mode = self._float_mode
            pinned_id = self._float_pinned_profile_id
            active_codex_id = (
                self._matched_codex_profile_id or self._config.settings.active_codex_profile_id
            )

        fg = detect_foreground_edge_profile(profiles)
        with self._lock:
            if fg.profile_id:
                self._last_fg_edge_profile_id = fg.profile_id
                self._last_fg_edge_hwnd = fg.hwnd
            last_fg_id = self._last_fg_edge_profile_id
            last_fg_hwnd = self._last_fg_edge_hwnd

        by_id = {p.id: p for p in profiles}
        bound_profiles = [
            {
                "id": p.id,
                "name": p.name,
                "totp_storage": detect_totp_storage(p.totp_secret),
                "totp_readable": can_read_stored_totp(p.totp_secret),
            }
            for p in profiles
            if p.totp_secret
        ]

        target: Profile | None = None
        source = "none"

        if mode == "pinned" and pinned_id in by_id:
            target = by_id[pinned_id]
            source = "pinned"
        else:
            mode = "auto"
            if last_fg_id and last_fg_id in by_id:
                target = by_id[last_fg_id]
                source = "foreground_live" if fg.profile_id == target.id else "foreground_recent"
            elif active_codex_id and active_codex_id in by_id and by_id[active_codex_id].totp_secret:
                target = by_id[active_codex_id]
                source = "codex_active"
            elif bound_profiles:
                target = by_id[bound_profiles[0]["id"]]
                source = "first_bound"

        totp_data: dict[str, Any] | None = None
        error_msg = ""
        decrypt_failed = False

        if target is not None:
            if not target.totp_secret:
                error_msg = f"当前 Edge「{target.name}」未绑定 2FA 密钥"
            else:
                try:
                    cfg = decode_totp_from_storage(target.totp_secret)
                    totp_data = generate_totp(cfg).to_dict()
                except TotpDecryptError as exc:
                    decrypt_failed = True
                    error_msg = str(exc)
                except TotpError as exc:
                    error_msg = str(exc)

        return {
            "ok": True,
            "theme": theme,
            "mode": mode,
            "source": source,
            "can_refocus_edge": bool(last_fg_hwnd),
            "target": (
                {
                    "id": target.id,
                    "name": target.name,
                    "has_totp": bool(target.totp_secret),
                    "totp_storage": detect_totp_storage(target.totp_secret),
                }
                if target is not None
                else None
            ),
            "totp": totp_data,
            "error": error_msg,
            "decrypt_failed": decrypt_failed,
            "bound_profiles": bound_profiles,
        }

    def copy_totp_and_refocus(self, code: str, refocus: bool = True) -> dict[str, Any]:
        text = str(code or "").strip()
        if not text:
            return {"ok": False, "message": "暂无可复制的验证码。"}
        try:
            _set_windows_clipboard(text)
        except Exception as exc:
            return {"ok": False, "message": f"复制失败：{exc}"}

        refocused = False
        if refocus:
            with self._lock:
                hwnd = self._last_fg_edge_hwnd
            if hwnd:
                try:
                    refocused = focus_window(hwnd)
                except Exception:
                    refocused = False
        return {"ok": True, "refocused": refocused}

    def focus_main_window(self) -> dict[str, Any]:
        if self._window is None:
            return {"ok": False}
        try:
            self._window.restore()
            self._window.show()
            return {"ok": True}
        except Exception:
            return {"ok": False}

    # ---- 软件更新（GitHub Releases 检测、SHA-256 校验与便携版原地自更新） ----

    def get_update_status(self) -> dict[str, Any]:
        status = self._updater.get_status()
        with self._lock:
            status["ignored_version"] = self._config.settings.ignored_update_version
        return status

    def check_for_updates(self) -> dict[str, Any]:
        res = self._updater.check()
        with self._lock:
            ignored = self._config.settings.ignored_update_version
        if isinstance(res.get("status"), dict):
            res["status"]["ignored_version"] = ignored
        res["ignored_version"] = ignored
        return res

    def start_update_download(self) -> dict[str, Any]:
        res = self._updater.start_download()
        with self._lock:
            ignored = self._config.settings.ignored_update_version
        if isinstance(res.get("status"), dict):
            res["status"]["ignored_version"] = ignored
        return res

    def cancel_update_download(self) -> dict[str, Any]:
        res = self._updater.cancel_download()
        with self._lock:
            ignored = self._config.settings.ignored_update_version
        if isinstance(res.get("status"), dict):
            res["status"]["ignored_version"] = ignored
        return res

    def ignore_update_version(self, version: str = "") -> dict[str, Any]:
        cleaned = normalize_version_str(version)
        with self._lock:
            self._config.settings.ignored_update_version = cleaned
            try:
                self._save_locked()
            except Exception as exc:
                return {"ok": False, "message": f"保存忽略版本设置失败：{exc}"}
            state = self._serialize_state_locked(include_runtime=False)
        msg = f"已忽略 v{cleaned} 更新提醒。" if cleaned else "已清除忽略版本记录。"
        return {"ok": True, "ignored_version": cleaned, "message": msg, "state": state}

    def open_release_page(self, url: str = "") -> dict[str, Any]:
        target = (url or "").strip() or GITHUB_RELEASES_PAGE
        try:
            open_release_url(target)
        except Exception as exc:
            return {"ok": False, "message": f"无法打开下载页面：{exc}"}
        return {"ok": True, "url": target, "message": "已在默认浏览器打开 GitHub Releases 页面。"}

    def _schedule_graceful_app_exit(self, delay_sec: float = 0.35) -> None:
        """延迟退出当前 EdgePod 进程（仅关闭主窗与 2FA 浮窗，绝不触碰隔离 Edge）。"""

        def _exit_worker() -> None:
            time.sleep(max(0.05, delay_sec))
            self._cleanup()
            win = self._window
            if win is not None:
                try:
                    win.destroy()
                except Exception:
                    pass
            # 兜底确保进程按时退出，避免 WebView2 后台线程阻塞更新脚本替换
            time.sleep(2.5)
            os._exit(0)

        threading.Thread(
            target=_exit_worker,
            daemon=True,
            name="edgepod-update-exit",
        ).start()

    def apply_downloaded_update(self) -> dict[str, Any]:
        res = self._updater.launch_staged_update()
        if not res.get("ok"):
            return res
        if self._window is not None:
            self._schedule_graceful_app_exit()
        return res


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
        width=1120,
        height=640,
        min_size=(920, 540),
        resizable=True,
        text_select=True,
        background_color="#EDF1F7",
    )
    api._attach_window(window)
    window.events.closed += api._cleanup

    webview.start(
        api._start_companion_monitor,
        gui="edgechromium",
        http_server=True,
        private_mode=True,
        storage_path=_webview_storage_dir(),
        icon=icon_path,
        debug=debug,
    )
