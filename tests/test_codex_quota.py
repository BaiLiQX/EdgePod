"""Codex 额度查询、降级逻辑、剪贴板 Usage 解析与卡片缓存测试。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from edgepod.codex_integration import find_codex_cli
from edgepod.codex_quota import (
    CodexActiveQuotaResult,
    parse_usage_clipboard_text,
    query_codex_active_status,
)
from edgepod.models import QuotaSnapshot, QuotaWindow
from edgepod.storage import ConfigStore
from edgepod.web_api import LauncherApi


class TestCodexQuota(unittest.TestCase):
    def test_parse_english_usage_clipboard_text(self) -> None:
        now_dt = datetime(2026, 12, 16, 22, 0, 0)
        text = (
            "ChatGPT Plus\n"
            "Codex Usage\n"
            "5-hour usage limit\n"
            "66% remaining\n"
            "Resets in 3 hours 25 minutes\n\n"
            "Weekly usage limit\n"
            "81% remaining\n"
            "Resets Dec 22, 2026 3:45 PM\n"
        )
        snap = parse_usage_clipboard_text(text, now_ts=now_dt.timestamp())
        self.assertEqual(snap.plan_type, "plus")
        self.assertEqual(snap.source, "clipboard")
        self.assertIsNotNone(snap.primary)
        self.assertAlmostEqual(snap.primary.used_percent, 34.0)
        self.assertEqual(
            snap.primary.resets_at,
            int(datetime(2026, 12, 17, 1, 25, 0).timestamp()),
        )
        self.assertIsNotNone(snap.secondary)
        self.assertAlmostEqual(snap.secondary.used_percent, 19.0)
        self.assertEqual(
            snap.secondary.resets_at,
            int(datetime(2026, 12, 22, 15, 45, 0).timestamp()),
        )

    def test_parse_chinese_usage_clipboard_text(self) -> None:
        now_dt = datetime(2026, 12, 16, 20, 0, 0)
        text = (
            "5小时限额\n"
            "已用 42%\n"
            "2小时15分钟后重置\n"
            "每周限额\n"
            "剩余 75%\n"
            "将于 12月22日 15:45 重置\n"
        )
        snap = parse_usage_clipboard_text(text, now_ts=now_dt.timestamp())
        self.assertIsNotNone(snap.primary)
        self.assertAlmostEqual(snap.primary.used_percent, 42.0)
        self.assertEqual(
            snap.primary.resets_at,
            int(datetime(2026, 12, 16, 22, 15, 0).timestamp()),
        )
        self.assertIsNotNone(snap.secondary)
        self.assertAlmostEqual(snap.secondary.used_percent, 25.0)
        self.assertEqual(
            snap.secondary.resets_at,
            int(datetime(2026, 12, 22, 15, 45, 0).timestamp()),
        )

    def test_parse_invalid_clipboard_raises(self) -> None:
        with self.assertRaises(ValueError):
            parse_usage_clipboard_text("随便一段没有限额信息的普通文字")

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

    def test_launcher_api_caches_quota_and_protects_other_account_card(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root_dir = base / "Edge-Profiles"
            root_dir.mkdir()
            store = ConfigStore(base / "data" / "profiles.json")
            api = LauncherApi(store=store)
            api.save_settings({"profiles_root": str(root_dir), "auto_refresh_seconds": 3})

            p1 = api.save_profile({"name": "主号", "data_dir": str(root_dir / "main")})["profile_id"]
            p2 = api.save_profile({"name": "副号", "data_dir": str(root_dir / "alt")})["profile_id"]

            # 1. 绑定主号并写入额度快照
            q1 = CodexActiveQuotaResult(
                ok=True,
                mode="full",
                logged_in=True,
                status_text="已登录 ChatGPT (PLUS)",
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
                res1 = api.refresh_codex_quota(prefer_profile_id=p1)
                self.assertEqual(res1["matched_profile_id"], p1)

            # 编辑配置时必须保留已缓存的 quota_snapshot 和 codex_account_email
            edit_res = api.save_profile(
                {"id": p1, "name": "主号 Plus", "data_dir": str(root_dir / "main"), "notes": "已更新备注"}
            )
            self.assertTrue(edit_res["ok"])
            p1_state = next(p for p in edit_res["state"]["profiles"] if p["id"] == p1)
            self.assertIsNotNone(p1_state["quota_snapshot"])
            self.assertEqual(p1_state["codex_account_email"], "main@example.com")

            # 2. 若外部切换到另一个邮箱，绝不覆盖主号卡片快照
            q2 = CodexActiveQuotaResult(
                ok=True,
                mode="full",
                logged_in=True,
                status_text="已登录 ChatGPT (PRO)",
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
                res2 = api.refresh_codex_quota()
                self.assertEqual(res2["matched_profile_id"], "")
                p1_after = next(p for p in res2["state"]["profiles"] if p["id"] == p1)
                self.assertEqual(p1_after["quota_snapshot"]["primary"]["used_percent"], 30.0)

            # 3. 剪贴板导入额度更新副号快照
            imp = api.import_usage_from_clipboard(
                p2,
                "5-hour usage limit\n80% remaining\nResets in 2h 10m\nWeekly usage limit\n90% remaining\n",
            )
            self.assertTrue(imp["ok"], imp)
            p2_after = next(p for p in imp["state"]["profiles"] if p["id"] == p2)
            self.assertEqual(p2_after["quota_snapshot"]["primary"]["used_percent"], 20.0)
            self.assertEqual(p2_after["quota_snapshot"]["secondary"]["used_percent"], 10.0)


if __name__ == "__main__":
    unittest.main()
