"""模型、校验与本地 JSON 存储测试。"""

from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest

from edgepod.models import (
    AppConfig,
    AppSettings,
    DEFAULT_PROFILES_ROOT,
    Profile,
    sanitize_filename,
    suggest_profile_dir,
    validate_profile_input,
)
from edgepod.storage import ConfigLoadError, ConfigStore


class TestModelsAndStorage(unittest.TestCase):
    def test_sanitize_filename_handles_illegal_and_reserved(self) -> None:
        self.assertEqual(sanitize_filename('ChatGPT: Plus / 主号*?'), "ChatGPT- Plus - 主号")
        self.assertEqual(sanitize_filename("   "), "profile")
        self.assertTrue(sanitize_filename("CON").endswith("_profile"))
        self.assertTrue(sanitize_filename("nul.txt").endswith("_profile"))
        self.assertTrue(sanitize_filename("COM1").endswith("_profile"))

    def test_suggest_profile_dir_avoids_collisions_case_insensitive(self) -> None:
        existing = {r"D:\Edge-Profiles\ChatGPT", r"D:\Edge-Profiles\chatgpt-2"}
        suggested = suggest_profile_dir("chatgpt", r"D:\Edge-Profiles", existing)
        self.assertEqual(os.path.normpath(suggested), os.path.normpath(r"D:\Edge-Profiles\chatgpt-3"))

    def test_validate_profile_input_rules(self) -> None:
        existing = [
            Profile(
                id="p1",
                name="ChatGPT 主号",
                data_dir=r"D:\Edge-Profiles\chatgpt-main",
                startup_url="https://chatgpt.com",
            )
        ]

        # 合法新配置
        ok = validate_profile_input(
            name="Claude Pro",
            data_dir=r"D:\Edge-Profiles\claude-pro",
            startup_url="https://claude.ai",
            app_mode=True,
            proxy="http://127.0.0.1:7890",
            existing_profiles=existing,
        )
        self.assertEqual(ok, [])

        # --app 缺网址
        errs = validate_profile_input(
            name="No URL App",
            data_dir=r"D:\Edge-Profiles\no-url",
            startup_url="",
            app_mode=True,
            proxy="",
            existing_profiles=existing,
        )
        self.assertTrue(any("--app" in e for e in errs))

        # 根目录禁止
        errs = validate_profile_input(
            name="Root",
            data_dir=r"D:\\",
            startup_url="",
            app_mode=False,
            proxy="",
            existing_profiles=existing,
        )
        self.assertTrue(any("根目录" in e for e in errs))

        # 同名和同目录冲突
        errs = validate_profile_input(
            name="chatgpt 主号",
            data_dir=r"d:\edge-profiles\ChatGPT-Main",
            startup_url="",
            app_mode=False,
            proxy="",
            existing_profiles=existing,
        )
        self.assertEqual(len(errs), 2)

        # 编辑自身允许保留原名称和原目录
        edit_ok = validate_profile_input(
            name="ChatGPT 主号",
            data_dir=r"D:\Edge-Profiles\chatgpt-main",
            startup_url="https://chatgpt.com",
            app_mode=False,
            proxy="",
            existing_profiles=existing,
            editing_id="p1",
        )
        self.assertEqual(edit_ok, [])

    def test_config_store_roundtrip_and_corrupted_backup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "profiles.json"
            store = ConfigStore(cfg_path)

            # 文件不存在返回默认配置
            default_cfg = store.load()
            self.assertEqual(default_cfg.settings.profiles_root, DEFAULT_PROFILES_ROOT)
            self.assertFalse(default_cfg.settings.auto_check_updates)
            self.assertEqual(default_cfg.settings.ignored_update_version, "")
            self.assertEqual(default_cfg.profiles, [])

            # 保存与重新加载
            cfg = AppConfig(
                settings=AppSettings(
                    profiles_root=r"D:\Edge-Profiles",
                    edge_exe="",
                    auto_refresh_seconds=5,
                    auto_check_updates=True,
                    ignored_update_version="1.2.8",
                ),
                profiles=[
                    Profile(
                        name="ChatGPT Plus",
                        data_dir=r"D:\Edge-Profiles\chatgpt-plus",
                        notes="主力订阅账号",
                        startup_url="https://chatgpt.com",
                        app_mode=True,
                        proxy="socks5://127.0.0.1:1080",
                    )
                ],
            )
            store.save(cfg)
            loaded = store.load()
            self.assertEqual(loaded.settings.auto_refresh_seconds, 5)
            self.assertTrue(loaded.settings.auto_check_updates)
            self.assertEqual(loaded.settings.ignored_update_version, "1.2.8")
            self.assertEqual(len(loaded.profiles), 1)
            self.assertEqual(loaded.profiles[0].name, "ChatGPT Plus")
            self.assertTrue(loaded.profiles[0].app_mode)
            self.assertEqual(loaded.profiles[0].proxy, "socks5://127.0.0.1:1080")

            # 损坏 JSON 自动备份并抛出异常
            cfg_path.write_text("{invalid json", encoding="utf-8")
            with self.assertRaises(ConfigLoadError) as ctx:
                store.load()
            self.assertIsNotNone(ctx.exception.backup_path)
            self.assertTrue(ctx.exception.backup_path.exists())


if __name__ == "__main__":
    unittest.main()
