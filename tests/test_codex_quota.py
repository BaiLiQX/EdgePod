"""Codex 官方额度查询、降级逻辑、防风控冷却与卡片缓存测试。"""

from __future__ import annotations

import base64
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from edgepod.codex_integration import find_codex_cli
from edgepod.codex_quota import (
    CodexActiveQuotaResult,
    decode_subscription_expiry_from_jwt,
    query_codex_active_status,
    read_codex_subscription_expiry,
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

    def test_jwt_subscription_expiry_decode_autofill_and_manual_override(self) -> None:
        header = base64.urlsafe_b64encode(b'{"alg":"RS256"}').decode().rstrip("=")
        payload_obj = {
            "https://api.openai.com/auth": {
                "chatgpt_plan_type": "plus",
                "chatgpt_subscription_active_until": "2027-01-09T04:24:21+00:00",
            }
        }
        payload = (
            base64.urlsafe_b64encode(json.dumps(payload_obj).encode("utf-8"))
            .decode()
            .rstrip("=")
        )
        fake_jwt = f"{header}.{payload}.sig"
        date_str, raw_iso = decode_subscription_expiry_from_jwt(fake_jwt)
        self.assertEqual(date_str, "2027-01-09")
        self.assertEqual(raw_iso, "2027-01-09T04:24:21+00:00")

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            auth_file = base / "auth.json"
            auth_file.write_text(
                json.dumps({"tokens": {"id_token": fake_jwt}}),
                encoding="utf-8",
            )
            d2, iso2 = read_codex_subscription_expiry(auth_file)
            self.assertEqual(d2, "2027-01-09")
            self.assertEqual(iso2, "2027-01-09T04:24:21+00:00")

            # 自动填充 + 手动覆盖不被自动刷新冲掉
            root_dir = base / "Edge-Profiles"
            root_dir.mkdir()
            store = ConfigStore(base / "data" / "profiles.json")
            api = LauncherApi(store=store)
            api.save_settings({"profiles_root": str(root_dir)})
            p1 = api.save_profile({"name": "主号", "data_dir": str(root_dir / "main")})["profile_id"]

            q_auto = CodexActiveQuotaResult(
                ok=True,
                mode="full",
                logged_in=True,
                status_text="已登录 ChatGPT",
                account_type="chatgpt",
                account_email="main@example.com",
                plan_type="plus",
                subscription_expires_date="2027-01-09",
                subscription_active_until="2027-01-09T04:24:21+00:00",
            )
            with mock.patch("edgepod.web_api.query_codex_active_status", return_value=q_auto):
                res = api.refresh_codex_quota(prefer_profile_id=p1, force=True)
                p1_state = next(p for p in res["state"]["profiles"] if p["id"] == p1)
                self.assertEqual(p1_state["subscription_expires_at"], "2027-01-09")
                self.assertEqual(p1_state["subscription_expires_source"], "codex-jwt")

            # 手动修改日期覆盖
            edit_res = api.save_profile(
                {
                    "id": p1,
                    "name": "主号",
                    "data_dir": str(root_dir / "main"),
                    "subscription_expires_at": "2027-02-20",
                }
            )
            self.assertTrue(edit_res["ok"], edit_res)
            p1_manual = next(p for p in edit_res["state"]["profiles"] if p["id"] == p1)
            self.assertEqual(p1_manual["subscription_expires_at"], "2027-02-20")
            self.assertEqual(p1_manual["subscription_expires_source"], "manual")

            # 再次自动刷新时，不得覆盖用户手动设置的日期
            with mock.patch("edgepod.web_api.query_codex_active_status", return_value=q_auto):
                res_after = api.refresh_codex_quota(prefer_profile_id=p1, force=True)
                p1_keep = next(p for p in res_after["state"]["profiles"] if p["id"] == p1)
                self.assertEqual(p1_keep["subscription_expires_at"], "2027-02-20")
                self.assertEqual(p1_keep["subscription_expires_source"], "manual")


if __name__ == "__main__":
    unittest.main()
