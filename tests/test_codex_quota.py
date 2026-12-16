"""Codex 官方额度查询、降级逻辑、防风控冷却与卡片缓存测试。"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest
from unittest import mock

from edgepod.codex_integration import find_codex_cli
from edgepod.codex_quota import (
    CodexActiveQuotaResult,
    query_codex_active_status,
)
from edgepod.models import QuotaSnapshot, QuotaWindow
from edgepod.storage import ConfigStore
from edgepod.web_api import LauncherApi


class TestCodexQuota(unittest.TestCase):
    def test_graceful_degradation_to_login_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_exe = Path(tmp) / "codex.exe"
            fake_exe.write_bytes(b"")
            with (
                mock.patch(
                    "edgepod.codex_quota.query_codex_app_server",
                    side_effect=RuntimeError("protocol unsupported"),
                ),
                mock.patch(
                    "edgepod.codex_quota.query_codex_login_status",
                    return_value=(True, "Logged in using ChatGPT"),
                ),
            ):
                res = query_codex_active_status(str(fake_exe))
                self.assertTrue(res.ok)
                self.assertTrue(res.logged_in)
                self.assertEqual(res.mode, "status_only")
                self.assertIn("Logged in", res.status_text)
                self.assertIn("降级", res.degraded_reason)

    def test_live_local_codex_quota_probe(self) -> None:
        cli = find_codex_cli("")
        if not cli:
            self.skipTest("当前环境未安装 codex CLI")
        res = query_codex_active_status(cli)
        self.assertTrue(res.ok, res)
        self.assertIn(res.mode, ("full", "partial", "status_only", "not_logged_in"))
        if res.mode == "full":
            self.assertIsNotNone(res.snapshot)
            self.assertTrue(res.snapshot.primary is not None or res.snapshot.secondary is not None)

    def test_quota_cooldown_and_safe_settings_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root_dir = base / "Edge-Profiles"
            root_dir.mkdir()
            store = ConfigStore(base / "data" / "profiles.json")
            api = LauncherApi(store=store)

            # 1. 非法高频定时必须被拦截，合法保守档位（0/15/30/60）通过
            bad = api.save_settings({"profiles_root": str(root_dir), "quota_refresh_minutes": 2})
            self.assertFalse(bad["ok"])

            ok = api.save_settings(
                {
                    "profiles_root": str(root_dir),
                    "auto_refresh_seconds": 3,
                    "quota_refresh_minutes": 30,
                    "quota_refresh_on_focus": True,
                }
            )
            self.assertTrue(ok["ok"], ok)
            reloaded = ConfigStore(store.path).load()
            self.assertEqual(reloaded.settings.quota_refresh_minutes, 30)
            self.assertTrue(reloaded.settings.quota_refresh_on_focus)

            # 2. 30 秒防连点冷却生效，且 force=True（登录后刷新）可放行
            p1 = api.save_profile({"name": "主号", "data_dir": str(root_dir / "main")})["profile_id"]
            q1 = CodexActiveQuotaResult(
                ok=True,
                mode="full",
                logged_in=True,
                status_text="已登录 ChatGPT",
                account_type="chatgpt",
                account_email="main@example.com",
                plan_type="plus",
                snapshot=QuotaSnapshot(
                    plan_type="plus",
                    account_email="main@example.com",
                    primary=QuotaWindow(used_percent=30.0, window_duration_mins=300, resets_at=1797447372),
                    secondary=QuotaWindow(used_percent=20.0, window_duration_mins=10080, resets_at=1797921049),
                    source="app-server",
                ),
            )
            with mock.patch("edgepod.web_api.query_codex_active_status", return_value=q1):
                res1 = api.refresh_codex_quota(prefer_profile_id=p1, force=True)
                self.assertTrue(res1["ok"])
                self.assertEqual(res1["matched_profile_id"], p1)

                # 紧接着再次非强制刷新应触发 30 秒冷却保护
                res_throttled = api.refresh_codex_quota()
                self.assertFalse(res_throttled["ok"])
                self.assertTrue(res_throttled["throttled"])
                self.assertGreater(res_throttled["cooldown_remaining"], 0)

                # 强制刷新（如刚完成新登录）放行
                res_force = api.refresh_codex_quota(force=True)
                self.assertTrue(res_force["ok"])

    def test_launcher_api_protects_other_account_card_and_preserves_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root_dir = base / "Edge-Profiles"
            root_dir.mkdir()
            store = ConfigStore(base / "data" / "profiles.json")
            api = LauncherApi(store=store)
            api.save_settings({"profiles_root": str(root_dir), "auto_refresh_seconds": 3})

            p1 = api.save_profile({"name": "主号", "data_dir": str(root_dir / "main")})["profile_id"]

            q1 = CodexActiveQuotaResult(
                ok=True,
                mode="full",
                logged_in=True,
                status_text="已登录 ChatGPT",
                account_type="chatgpt",
                account_email="main@example.com",
                plan_type="plus",
                snapshot=QuotaSnapshot(
                    plan_type="plus",
                    account_email="main@example.com",
                    primary=QuotaWindow(used_percent=30.0, window_duration_mins=300, resets_at=1797447372),
                    source="app-server",
                ),
            )
            with mock.patch("edgepod.web_api.query_codex_active_status", return_value=q1):
                api.refresh_codex_quota(prefer_profile_id=p1, force=True)

            # 编辑配置时必须保留已缓存的 quota_snapshot 和 codex_account_email
            edit_res = api.save_profile(
                {"id": p1, "name": "主号 Plus", "data_dir": str(root_dir / "main"), "notes": "已更新备注"}
            )
            self.assertTrue(edit_res["ok"])
            p1_state = next(p for p in edit_res["state"]["profiles"] if p["id"] == p1)
            self.assertIsNotNone(p1_state["quota_snapshot"])
            self.assertEqual(p1_state["codex_account_email"], "main@example.com")

            # 外部切换到另一个邮箱，绝不覆盖主号卡片快照
            q2 = CodexActiveQuotaResult(
                ok=True,
                mode="full",
                logged_in=True,
                status_text="已登录 ChatGPT",
                account_type="chatgpt",
                account_email="other@example.com",
                plan_type="pro",
                snapshot=QuotaSnapshot(
                    plan_type="pro",
                    account_email="other@example.com",
                    primary=QuotaWindow(used_percent=5.0, window_duration_mins=300, resets_at=1797450000),
                    source="app-server",
                ),
            )
            with mock.patch("edgepod.web_api.query_codex_active_status", return_value=q2):
                res2 = api.refresh_codex_quota(force=True)
                self.assertEqual(res2["matched_profile_id"], "")
                p1_after = next(p for p in res2["state"]["profiles"] if p["id"] == p1)
                self.assertEqual(p1_after["quota_snapshot"]["primary"]["used_percent"], 30.0)


if __name__ == "__main__":
    unittest.main()
