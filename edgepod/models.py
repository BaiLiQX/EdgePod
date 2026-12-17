"""数据模型、路径命名规范与基础校验。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import os
import re
from typing import Any
import uuid


DEFAULT_PROFILES_ROOT = r"D:\Edge-Profiles"
DEFAULT_REFRESH_SECONDS = 3

_INVALID_WIN_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_WHITESPACE_RE = re.compile(r"\s+")
_RESERVED_WIN_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def utc_now_iso() -> str:
    """返回当前 UTC ISO8601 时间字符串。"""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def normalize_path_key(path: str) -> str:
    """将 Windows 路径归一化为可用于比较和哈希的键。"""
    cleaned = (path or "").strip().strip('"')
    if not cleaned:
        return ""
    return os.path.normcase(os.path.normpath(os.path.abspath(cleaned)))


def sanitize_filename(name: str, fallback: str = "profile") -> str:
    """将任意名称转为安全的 Windows 文件/目录名。"""
    text = (name or "").strip()
    text = _INVALID_WIN_CHARS_RE.sub("-", text)
    text = _WHITESPACE_RE.sub(" ", text).strip(" .")
    text = re.sub(r"-{2,}", "-", text).strip(" -.")
    if not text:
        text = fallback
    stem = text.split(".")[0].upper()
    if stem in _RESERVED_WIN_NAMES:
        text = f"{text}_profile"
    return text[:80]


def suggest_profile_dir(
    name: str,
    profiles_root: str,
    existing_dirs: set[str] | None = None,
) -> str:
    """基于配置名在根目录下生成不冲突的子目录路径。"""
    root = os.path.normpath((profiles_root or DEFAULT_PROFILES_ROOT).strip() or DEFAULT_PROFILES_ROOT)
    base = sanitize_filename(name, fallback="edge-profile")
    existing_keys = {normalize_path_key(p) for p in (existing_dirs or set()) if p}

    candidate = os.path.join(root, base)
    if normalize_path_key(candidate) not in existing_keys:
        return candidate

    index = 2
    while True:
        candidate = os.path.join(root, f"{base}-{index}")
        if normalize_path_key(candidate) not in existing_keys:
            return candidate
        index += 1


@dataclass
class QuotaWindow:
    """单个限额窗口（如 5 小时窗口或 7 天周窗口）。"""

    used_percent: float | None = None
    window_duration_mins: int | None = None
    resets_at: int | None = None
    reset_text: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "used_percent": self.used_percent,
            "window_duration_mins": self.window_duration_mins,
            "resets_at": self.resets_at,
            "reset_text": self.reset_text,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "QuotaWindow | None":
        if not isinstance(data, dict):
            return None
        used: float | None = None
        if data.get("used_percent") is not None:
            try:
                used = max(0.0, min(100.0, float(data["used_percent"])))
            except (TypeError, ValueError):
                used = None
        dur: int | None = None
        if data.get("window_duration_mins") is not None:
            try:
                dur = int(data["window_duration_mins"])
            except (TypeError, ValueError):
                dur = None
        resets: int | None = None
        if data.get("resets_at") is not None:
            try:
                resets = int(data["resets_at"])
            except (TypeError, ValueError):
                resets = None
        reset_text = str(data.get("reset_text") or "").strip()
        if used is None and resets is None and not reset_text:
            return None
        return cls(
            used_percent=used,
            window_duration_mins=dur,
            resets_at=resets,
            reset_text=reset_text,
        )


@dataclass
class QuotaSnapshot:
    """缓存到配置卡片的最近一次 Codex 额度快照。"""

    plan_type: str = ""
    account_email: str = ""
    primary: QuotaWindow | None = None
    secondary: QuotaWindow | None = None
    credits_balance: str = ""
    source: str = ""  # "app-server" | "clipboard" | "login-status"
    updated_at: str = field(default_factory=utc_now_iso)
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_type": self.plan_type,
            "account_email": self.account_email,
            "primary": self.primary.to_dict() if self.primary else None,
            "secondary": self.secondary.to_dict() if self.secondary else None,
            "credits_balance": self.credits_balance,
            "source": self.source,
            "updated_at": self.updated_at,
            "note": self.note,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "QuotaSnapshot | None":
        if not isinstance(data, dict):
            return None
        primary = QuotaWindow.from_dict(data.get("primary"))
        secondary = QuotaWindow.from_dict(data.get("secondary"))
        plan_type = str(data.get("plan_type") or "").strip()
        account_email = str(data.get("account_email") or "").strip()
        credits_balance = str(data.get("credits_balance") or "").strip()
        source = str(data.get("source") or "").strip()
        updated_at = str(data.get("updated_at") or "").strip() or utc_now_iso()
        note = str(data.get("note") or "").strip()
        if not any([primary, secondary, plan_type, note]):
            return None
        return cls(
            plan_type=plan_type,
            account_email=account_email,
            primary=primary,
            secondary=secondary,
            credits_balance=credits_balance,
            source=source,
            updated_at=updated_at,
            note=note,
        )


@dataclass
class AppSettings:
    """应用全局设置。"""

    profiles_root: str = DEFAULT_PROFILES_ROOT
    edge_exe: str = ""
    codex_exe: str = ""
    auto_refresh_seconds: int = DEFAULT_REFRESH_SECONDS
    theme: str = "system"  # "system" | "light" | "dark"
    active_codex_profile_id: str = ""
    quota_refresh_minutes: int = 0  # 0=关闭(仅手动+关键事件), 15, 30, 60
    quota_refresh_on_focus: bool = False  # 窗口重新聚焦冷却刷新（默认关闭，冷却 >= 15 分钟）
    totp_storage_mode: str = "dpapi"  # "dpapi" (本机加密) | "plain" (便携明文)
    auto_totp_float: bool = True  # 打开带 2FA 的隔离 Edge 时自动伴随浮窗，关闭 Edge 后自动消失
    auto_check_updates: bool = False  # 启动时静默检查 GitHub Releases 更新（默认关闭）
    ignored_update_version: str = ""  # 用户选择「忽略此版本」的版本号（不含前导 v）

    def to_dict(self) -> dict[str, Any]:
        return {
            "profiles_root": self.profiles_root,
            "edge_exe": self.edge_exe,
            "codex_exe": self.codex_exe,
            "auto_refresh_seconds": self.auto_refresh_seconds,
            "theme": self.theme,
            "active_codex_profile_id": self.active_codex_profile_id,
            "quota_refresh_minutes": self.quota_refresh_minutes,
            "quota_refresh_on_focus": bool(self.quota_refresh_on_focus),
            "totp_storage_mode": self.totp_storage_mode,
            "auto_totp_float": bool(self.auto_totp_float),
            "auto_check_updates": bool(self.auto_check_updates),
            "ignored_update_version": self.ignored_update_version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "AppSettings":
        if not isinstance(data, dict):
            return cls()
        root = str(data.get("profiles_root") or DEFAULT_PROFILES_ROOT).strip()
        edge_exe = str(data.get("edge_exe") or "").strip()
        codex_exe = str(data.get("codex_exe") or "").strip()
        raw_refresh = data.get("auto_refresh_seconds", DEFAULT_REFRESH_SECONDS)
        try:
            refresh = max(0, min(60, int(raw_refresh)))
        except (TypeError, ValueError):
            refresh = DEFAULT_REFRESH_SECONDS
        raw_theme = str(data.get("theme") or "system").strip().lower()
        theme = raw_theme if raw_theme in ("system", "light", "dark") else "system"
        active_codex_profile_id = str(data.get("active_codex_profile_id") or "").strip()

        raw_quota_mins = data.get("quota_refresh_minutes", 0)
        try:
            q_mins = int(raw_quota_mins)
            if q_mins not in (0, 15, 30, 60):
                q_mins = 0 if q_mins <= 0 else (15 if q_mins <= 20 else (30 if q_mins <= 45 else 60))
        except (TypeError, ValueError):
            q_mins = 0

        q_focus = bool(data.get("quota_refresh_on_focus", False))
        raw_totp_mode = str(data.get("totp_storage_mode") or "dpapi").strip().lower()
        totp_mode = raw_totp_mode if raw_totp_mode in ("dpapi", "plain") else "dpapi"
        auto_totp_float = bool(data.get("auto_totp_float", True))
        auto_check_updates = bool(data.get("auto_check_updates", False))
        ignored_update_version = str(data.get("ignored_update_version") or "").strip().lstrip("vV")
        return cls(
            profiles_root=root or DEFAULT_PROFILES_ROOT,
            edge_exe=edge_exe,
            codex_exe=codex_exe,
            auto_refresh_seconds=refresh,
            theme=theme,
            active_codex_profile_id=active_codex_profile_id,
            quota_refresh_minutes=q_mins,
            quota_refresh_on_focus=q_focus,
            totp_storage_mode=totp_mode,
            auto_totp_float=auto_totp_float,
            auto_check_updates=auto_check_updates,
            ignored_update_version=ignored_update_version,
        )


@dataclass
class Profile:
    """单个 Edge 隔离配置。"""

    name: str
    data_dir: str
    notes: str = ""
    startup_url: str = ""
    app_mode: bool = False
    proxy: str = ""
    allow_ms_sync: bool = False
    disable_extensions: bool = False
    subscription_expires_at: str = ""  # YYYY-MM-DD（支持自动解码填充或手动覆盖）
    subscription_expires_source: str = ""  # "" | "codex-jwt" | "manual"
    totp_secret: str = ""  # "" | "dpapi:<b64>" | "plain:<base32_or_otpauth>"
    codex_account_email: str = ""
    quota_snapshot: QuotaSnapshot | None = None
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "data_dir": self.data_dir,
            "notes": self.notes,
            "startup_url": self.startup_url,
            "app_mode": bool(self.app_mode),
            "proxy": self.proxy,
            "allow_ms_sync": bool(self.allow_ms_sync),
            "disable_extensions": bool(self.disable_extensions),
            "subscription_expires_at": self.subscription_expires_at,
            "subscription_expires_source": self.subscription_expires_source,
            "totp_secret": self.totp_secret,
            "codex_account_email": self.codex_account_email,
            "quota_snapshot": self.quota_snapshot.to_dict() if self.quota_snapshot else None,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Profile":
        now = utc_now_iso()
        return cls(
            id=str(data.get("id") or uuid.uuid4().hex),
            name=str(data.get("name") or "").strip(),
            data_dir=str(data.get("data_dir") or "").strip(),
            notes=str(data.get("notes") or "").strip(),
            startup_url=str(data.get("startup_url") or "").strip(),
            app_mode=bool(data.get("app_mode", False)),
            proxy=str(data.get("proxy") or "").strip(),
            allow_ms_sync=bool(data.get("allow_ms_sync", False)),
            disable_extensions=bool(data.get("disable_extensions", False)),
            subscription_expires_at=str(data.get("subscription_expires_at") or "").strip(),
            subscription_expires_source=str(data.get("subscription_expires_source") or "").strip(),
            totp_secret=str(data.get("totp_secret") or "").strip(),
            codex_account_email=str(data.get("codex_account_email") or "").strip(),
            quota_snapshot=QuotaSnapshot.from_dict(data.get("quota_snapshot")),
            created_at=str(data.get("created_at") or now),
            updated_at=str(data.get("updated_at") or now),
        )


@dataclass
class AppConfig:
    """完整配置文件结构。"""

    version: int = 1
    settings: AppSettings = field(default_factory=AppSettings)
    profiles: list[Profile] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "settings": self.settings.to_dict(),
            "profiles": [p.to_dict() for p in self.profiles],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "AppConfig":
        if not isinstance(data, dict):
            return cls()
        raw_profiles = data.get("profiles", [])
        profiles: list[Profile] = []
        if isinstance(raw_profiles, list):
            for item in raw_profiles:
                if isinstance(item, dict):
                    p = Profile.from_dict(item)
                    if p.name and p.data_dir:
                        profiles.append(p)
        return cls(
            version=int(data.get("version", 1) or 1),
            settings=AppSettings.from_dict(data.get("settings")),
            profiles=profiles,
        )


def validate_profile_input(
    *,
    name: str,
    data_dir: str,
    startup_url: str,
    app_mode: bool,
    proxy: str,
    existing_profiles: list[Profile],
    editing_id: str | None = None,
) -> list[str]:
    """校验新建/编辑配置输入，返回错误消息列表（空列表表示合法）。"""
    errors: list[str] = []
    clean_name = (name or "").strip()
    clean_dir = (data_dir or "").strip()
    clean_url = (startup_url or "").strip()
    clean_proxy = (proxy or "").strip()

    if not clean_name:
        errors.append("配置名称不能为空。")

    if not clean_dir:
        errors.append("数据目录不能为空。")
    elif not os.path.isabs(clean_dir):
        errors.append("数据目录必须是绝对路径（例如 D:\\Edge-Profiles\\chatgpt-main）。")
    else:
        norm = os.path.normpath(clean_dir)
        drive, tail = os.path.splitdrive(norm)
        if drive and tail in ("", "\\", "/"):
            errors.append("数据目录不能直接使用磁盘根目录，请指定子文件夹。")

    if app_mode and not clean_url:
        errors.append("启用 --app 应用模式时，必须填写默认启动网址。")

    if clean_url and any(ch.isspace() for ch in clean_url):
        errors.append("默认启动网址不能包含空格。")

    if clean_proxy and ("\n" in clean_proxy or "\r" in clean_proxy):
        errors.append("代理参数不能包含换行符。")

    target_key = normalize_path_key(clean_dir) if clean_dir else ""
    for other in existing_profiles:
        if editing_id and other.id == editing_id:
            continue
        if other.name.casefold() == clean_name.casefold():
            errors.append(f"已存在同名配置「{other.name}」，请使用其他名称。")
            break

    if target_key:
        for other in existing_profiles:
            if editing_id and other.id == editing_id:
                continue
            other_key = normalize_path_key(other.data_dir)
            if other_key == target_key:
                errors.append(
                    f"数据目录与配置「{other.name}」重复，为确保环境隔离请使用独立目录。"
                )
                break

    return errors
