"""WebView2 桥接层 LauncherApi 单元测试。"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from edgepod.storage import ConfigStore
from edgepod.web_api import LauncherApi


class TestLauncherApi(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.root_dir = self.base / "Edge-Profiles"
        self.root_dir.mkdir()
        self.store = ConfigStore(self.base / "data" / "profiles.json")
        self.api = LauncherApi(store=self.store)
        res = self.api.save_settings(
            {
                "profiles_root": str(self.root_dir),
                "edge_exe": "",
                "auto_refresh_seconds": 3,
                "theme": "dark",
            }
        )
        self.assertTrue(res["ok"], res)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_crud_duplicate_and_safe_delete_flow(self) -> None:
        # 1. 创建配置
        suggested = self.api.suggest_dir("ChatGPT Plus")
        self.assertTrue(suggested["ok"])
        create_res = self.api.save_profile(
            {
                "name": "ChatGPT Plus",
                "data_dir": suggested["data_dir"],
                "startup_url": "https://chatgpt.com",
                "app_mode": True,
                "proxy": "http://127.0.0.1:7890",
                "notes": "主力账号",
            }
        )
        self.assertTrue(create_res["ok"], create_res)
        pid = create_res["profile_id"]

        # 2. 命令预览包含代理与 --app
        st = self.api.get_state()
        self.assertEqual(len(st["profiles"]), 1)
        self.assertEqual(st["settings"]["theme"], "dark")
        cmd = st["profiles"][0]["command_preview"]
        self.assertIn("--proxy-server=http://127.0.0.1:7890", cmd)
        self.assertIn("--app=https://chatgpt.com", cmd)

        # 3. 复制配置应分配独立新目录
        dup_res = self.api.duplicate_profile(pid)
        self.assertTrue(dup_res["ok"], dup_res)
        self.assertEqual(len(dup_res["state"]["profiles"]), 2)
        dirs = {p["data_dir"] for p in dup_res["state"]["profiles"]}
        self.assertEqual(len(dirs), 2)

        # 4. 启用删除目录时若二次确认名称不匹配必须拦截
        target_dir = Path(suggested["data_dir"])
        target_dir.mkdir(parents=True, exist_ok=True)
        (target_dir / "marker.txt").write_text("x", encoding="utf-8")

        safety = self.api.check_delete_safety(pid)
        self.assertTrue(safety["ok"])
        self.assertTrue(safety["allowed"], safety)

        bad_del = self.api.delete_profile(pid, delete_directory=True, confirm_name="错误名称")
        self.assertFalse(bad_del["ok"])
        self.assertTrue(target_dir.exists())

        # 5. 默认仅删除配置记录应保留磁盘目录
        keep_del = self.api.delete_profile(pid, delete_directory=False)
        self.assertTrue(keep_del["ok"])
        self.assertTrue(target_dir.exists())
        self.assertEqual(len(keep_del["state"]["profiles"]), 1)

    def test_theme_persistence_and_refresh_statuses(self) -> None:
        res = self.api.set_theme("light")
        self.assertEqual(res["theme"], "light")
        reloaded = ConfigStore(self.store.path).load()
        self.assertEqual(reloaded.settings.theme, "light")

        statuses = self.api.refresh_statuses()
        self.assertTrue(statuses["ok"])
        self.assertIsInstance(statuses["statuses"], dict)

    def test_update_settings_and_ignore_version_persistence(self) -> None:
        st = self.api.get_state()
        self.assertFalse(st["settings"]["auto_check_updates"])
        self.assertEqual(st["settings"]["ignored_update_version"], "")
        self.assertIn("update", st)

        ig = self.api.ignore_update_version("v1.2.9")
        self.assertTrue(ig["ok"], ig)
        self.assertEqual(ig["ignored_version"], "1.2.9")

        # 保存设置时应支持修改 auto_check_updates 且保留已忽略版本
        saved = self.api.save_settings(
            {
                "profiles_root": str(self.root_dir),
                "edge_exe": "",
                "auto_refresh_seconds": 3,
                "theme": "dark",
                "auto_check_updates": True,
            }
        )
        self.assertTrue(saved["ok"], saved)
        reloaded = ConfigStore(self.store.path).load()
        self.assertTrue(reloaded.settings.auto_check_updates)
        self.assertEqual(reloaded.settings.ignored_update_version, "1.2.9")

        upd_st = self.api.get_update_status()
        self.assertTrue(upd_st["ok"])
        self.assertEqual(upd_st["ignored_version"], "1.2.9")


if __name__ == "__main__":
    unittest.main()
