"""本地 JSON 配置持久化（原子写入、损坏备份保护，绝不联网）。"""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import sys

from .models import AppConfig


ENV_CONFIG_PATH = "EDGEPOD_CONFIG"


class ConfigLoadError(RuntimeError):
    """配置文件损坏或无法解析时抛出。"""

    def __init__(self, message: str, backup_path: Path | None = None) -> None:
        super().__init__(message)
        self.backup_path = backup_path


def app_base_dir() -> Path:
    """获取程序便携根目录：打包成 exe 时为 exe 所在目录，源码运行时为项目根目录。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def bundle_resource_dir() -> Path:
    """获取只读内嵌资源目录（PyInstaller 打包后位于 _MEIPASS，源码运行时为包目录）。"""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass) / "edgepod"
    return Path(__file__).resolve().parent


def resolve_asset_path(filename: str) -> str | None:
    """查找随程序打包的静态图标/资源文件（优先便携目录下的 assets/）。"""
    candidates = [
        app_base_dir() / "assets" / filename,
        bundle_resource_dir().parent / "assets" / filename,
        Path(__file__).resolve().parent.parent / "assets" / filename,
    ]
    for path in candidates:
        if path.is_file():
            return os.path.normpath(str(path))
    return None


def default_config_path() -> Path:
    """获取默认配置文件路径（便携模式：位于程序目录下 data/profiles.json）。"""
    override = os.environ.get(ENV_CONFIG_PATH, "").strip()
    if override:
        return Path(override).expanduser().resolve()
    return app_base_dir() / "data" / "profiles.json"


class ConfigStore:
    """管理 AppConfig 的读取与原子保存。"""

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path is not None else default_config_path()

    def load(self) -> AppConfig:
        """读取本地配置文件；若不存在则返回默认空配置。"""
        if not self.path.exists():
            return AppConfig()

        try:
            raw_text = self.path.read_text(encoding="utf-8")
            if not raw_text.strip():
                return AppConfig()
            data = json.loads(raw_text)
            if not isinstance(data, dict):
                raise ValueError("配置文件根节点必须是 JSON 对象。")
            return AppConfig.from_dict(data)
        except Exception as exc:
            backup_path = self._backup_corrupted_file()
            raise ConfigLoadError(
                f"配置文件读取失败：{exc}",
                backup_path=backup_path,
            ) from exc

    def save(self, config: AppConfig) -> None:
        """原子写入配置文件，避免异常中断造成配置损坏。"""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_suffix(self.path.suffix + ".tmp")
        payload = json.dumps(config.to_dict(), ensure_ascii=False, indent=2) + "\n"

        with open(tmp_path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())

        os.replace(tmp_path, self.path)

    def _backup_corrupted_file(self) -> Path | None:
        if not self.path.exists():
            return None
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = self.path.with_name(f"{self.path.name}.bak.{stamp}")
        try:
            shutil.copy2(self.path, backup)
            return backup
        except OSError:
            return None
