"""离线 RFC 6238 TOTP 2FA 引擎、Windows DPAPI / 便携明文存储与 API 集成测试。"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from edgepod.storage import ConfigStore
from edgepod.totp import (
    TOTP_STORAGE_DPAPI,
    TOTP_STORAGE_PLAIN,
    TotpDecryptError,
    TotpError,
    can_read_stored_totp,
    convert_totp_storage,
    decode_totp_from_storage,
    detect_totp_storage,
    encode_totp_for_storage,
    generate_totp,
    parse_totp_input,
)
from edgepod.web_api import LauncherApi
from edgepod.win_process import ForegroundEdgeMatch, compute_docked_float_position


# RFC 6238 附录 B 官方测试向量密钥：ASCII "12345678901234567890"
RFC_SHA1_SECRET = base64.b32encode(b"12345678901234567890").decode("ascii")
RFC_SHA256_SECRET = base64.b32encode(b"12345678901234567890123456789012").decode("ascii")


class TotpEngineTests(unittest.TestCase):
    def test_rfc6238_official_vectors(self) -> None:
        # RFC 6238 Appendix B: T=59 (8 digits SHA1 -> 94287082, 6 digits -> 287082)
        uri_sha1_8 = f"otpauth://totp/Test:user?secret={RFC_SHA1_SECRET}&digits=8&period=30&algorithm=SHA1"
        res_59 = generate_totp(uri_sha1_8, timestamp=59)
        self.assertEqual(res_59.code, "94287082")
        self.assertEqual(res_59.formatted_code, "9428 7082")
        self.assertEqual(res_59.remaining_seconds, 1)

        res_6 = generate_totp(RFC_SHA1_SECRET, timestamp=59)
        self.assertEqual(res_6.code, "287082")
        self.assertEqual(res_6.formatted_code, "287 082")

        # T=1111111109 (8 digits SHA1 -> 07081804)
        res_111 = generate_totp(uri_sha1_8, timestamp=1111111109)
        self.assertEqual(res_111.code, "07081804")

        # T=59 SHA256 8 digits -> 46119246
        uri_sha256 = f"otpauth://totp/Test?secret={RFC_SHA256_SECRET}&digits=8&period=30&algorithm=SHA256"
        res_256 = generate_totp(uri_sha256, timestamp=59)
        self.assertEqual(res_256.code, "46119246")

    def test_parse_base32_and_otpauth_variants(self) -> None:
        spaced = "jbsw y3dp-ehpk 3pxp"
        cfg = parse_totp_input(spaced)
        self.assertEqual(cfg.secret, "JBSWY3DPEHPK3PXP")
        self.assertEqual(cfg.digits, 6)
        self.assertEqual(cfg.period, 30)
        self.assertEqual(cfg.algorithm, "SHA1")

        uri = "otpauth://totp/OpenAI:alice%40example.com?secret=jbswy3dpehpk3pxp&issuer=OpenAI&digits=6&period=30"
        cfg2 = parse_totp_input(uri)
        self.assertEqual(cfg2.secret, "JBSWY3DPEHPK3PXP")
        self.assertEqual(cfg2.issuer, "OpenAI")
        self.assertEqual(cfg2.label, "alice@example.com")

        with self.assertRaises(TotpError):
            parse_totp_input("otpauth://hotp/Test?secret=JBSWY3DPEHPK3PXP&counter=1")
        with self.assertRaises(TotpError):
            parse_totp_input("not-valid-base32!!!")
        with self.assertRaises(TotpError):
            parse_totp_input("ABCD")

    @unittest.skipUnless(os.name == "nt", "DPAPI 仅在 Windows 上可用")
    def test_dpapi_and_plain_storage_roundtrip_and_convert(self) -> None:
        raw = "JBSW Y3DP EHPK 3PXP"
        dpapi_val = encode_totp_for_storage(raw, TOTP_STORAGE_DPAPI)
        self.assertTrue(dpapi_val.startswith("dpapi:"))
        self.assertNotIn("JBSWY3DPEHPK3PXP", dpapi_val)
        self.assertEqual(detect_totp_storage(dpapi_val), TOTP_STORAGE_DPAPI)
        self.assertTrue(can_read_stored_totp(dpapi_val))

        decoded = decode_totp_from_storage(dpapi_val)
        self.assertEqual(decoded.secret, "JBSWY3DPEHPK3PXP")

        # 转换为便携明文
        plain_val, converted, err = convert_totp_storage(dpapi_val, TOTP_STORAGE_PLAIN)
        self.assertTrue(converted)
        self.assertEqual(err, "")
        self.assertEqual(plain_val, "plain:JBSWY3DPEHPK3PXP")
        self.assertEqual(detect_totp_storage(plain_val), TOTP_STORAGE_PLAIN)

        # 再转回 DPAPI
        dpapi_val2, converted2, err2 = convert_totp_storage(plain_val, TOTP_STORAGE_DPAPI)
        self.assertTrue(converted2)
        self.assertEqual(err2, "")
        self.assertTrue(dpapi_val2.startswith("dpapi:"))
        self.assertEqual(decode_totp_from_storage(dpapi_val2).secret, "JBSWY3DPEHPK3PXP")

        # 损坏的 DPAPI 密文优雅报错
        bad_dpapi = "dpapi:" + base64.b64encode(b"corrupted-ciphertext").decode("ascii")
        self.assertFalse(can_read_stored_totp(bad_dpapi))
        with self.assertRaises(TotpDecryptError):
            decode_totp_from_storage(bad_dpapi)


class TotpWebApiTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "DPAPI 仅在 Windows 上可用")
    def test_profile_totp_lifecycle_and_settings_migration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "profiles.json"
            root_dir = Path(tmp) / "profiles"
            api = LauncherApi(ConfigStore(cfg_path))
            api.save_settings({"profiles_root": str(root_dir), "totp_storage_mode": "dpapi"})

            # 1. 创建带 2FA 密钥的配置（默认 DPAPI 加密）
            created = api.save_profile(
                {
                    "name": "ChatGPT 主号",
                    "data_dir": str(root_dir / "chatgpt-main"),
                    "startup_url": "https://chatgpt.com",
                    "totp_secret_input": "JBSW Y3DP EHPK 3PXP",
                    "totp_storage_mode": "dpapi",
                }
            )
            self.assertTrue(created["ok"])
            pid = created["profile_id"]

            # 前端 state 绝不暴露原始或密文 totp_secret
            prof_state = created["state"]["profiles"][0]
            self.assertNotIn("totp_secret", prof_state)
            self.assertTrue(prof_state["has_totp"])
            self.assertEqual(prof_state["totp_storage"], "dpapi")
            self.assertTrue(prof_state["totp_readable"])

            # 磁盘 JSON 中是 dpapi: 密文，不含明文密钥
            raw_disk = cfg_path.read_text(encoding="utf-8")
            self.assertIn("dpapi:", raw_disk)
            self.assertNotIn("JBSWY3DPEHPK3PXP", raw_disk)

            # 2. 按需获取实时 6 位验证码
            code_res = api.get_profile_totp(pid)
            self.assertTrue(code_res["ok"])
            self.assertEqual(len(code_res["code"]), 6)
            self.assertTrue(code_res["code"].isdigit())
            self.assertEqual(code_res["storage_mode"], "dpapi")

            # 3. 编辑配置不重填密钥、但仅切换存储方式为 plain -> 自动转换
            switched = api.save_profile(
                {
                    "id": pid,
                    "name": "ChatGPT 主号",
                    "data_dir": str(root_dir / "chatgpt-main"),
                    "startup_url": "https://chatgpt.com",
                    "totp_secret_input": "",
                    "totp_storage_mode": "plain",
                }
            )
            self.assertTrue(switched["ok"])
            self.assertEqual(switched["state"]["profiles"][0]["totp_storage"], "plain")
            disk_json = json.loads(cfg_path.read_text(encoding="utf-8"))
            self.assertEqual(disk_json["profiles"][0]["totp_secret"], "plain:JBSWY3DPEHPK3PXP")

            # 4. 复制配置不会带走 2FA 密钥
            dup = api.duplicate_profile(pid)
            self.assertTrue(dup["ok"])
            dup_prof = next(p for p in dup["state"]["profiles"] if p["id"] == dup["profile_id"])
            self.assertFalse(dup_prof["has_totp"])

            # 5. 全局设置一键将所有已有 2FA 密钥迁移回 DPAPI
            migrated = api.save_settings(
                {
                    "profiles_root": str(root_dir),
                    "totp_storage_mode": "dpapi",
                    "migrate_existing_totp": True,
                }
            )
            self.assertTrue(migrated["ok"])
            self.assertIn("1 个配置", migrated["message"])
            self.assertEqual(
                next(p for p in migrated["state"]["profiles"] if p["id"] == pid)["totp_storage"],
                "dpapi",
            )

            # 6. 清除 2FA 密钥
            cleared = api.save_profile(
                {
                    "id": pid,
                    "name": "ChatGPT 主号",
                    "data_dir": str(root_dir / "chatgpt-main"),
                    "startup_url": "https://chatgpt.com",
                    "totp_clear": True,
                }
            )
            self.assertTrue(cleared["ok"])
            self.assertFalse(
                next(p for p in cleared["state"]["profiles"] if p["id"] == pid)["has_totp"]
            )

            # 7. 纯内存临时算码接口
            preview = api.preview_totp(RFC_SHA1_SECRET)
            self.assertTrue(preview["ok"])
            self.assertEqual(len(preview["code"]), 6)

    def test_totp_float_state_auto_follow_pin_and_refocus(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "profiles.json"
            root_dir = Path(tmp) / "profiles"
            api = LauncherApi(ConfigStore(cfg_path))
            api.save_settings({"profiles_root": str(root_dir), "totp_storage_mode": "plain"})

            p1 = api.save_profile(
                {
                    "name": "Account A",
                    "data_dir": str(root_dir / "acc-a"),
                    "totp_secret_input": "JBSWY3DPEHPK3PXP",
                    "totp_storage_mode": "plain",
                }
            )["profile_id"]
            p2 = api.save_profile(
                {
                    "name": "Account B",
                    "data_dir": str(root_dir / "acc-b"),
                    "totp_secret_input": RFC_SHA1_SECRET,
                    "totp_storage_mode": "plain",
                }
            )["profile_id"]
            p3 = api.save_profile(
                {
                    "name": "Account No2FA",
                    "data_dir": str(root_dir / "acc-no2fa"),
                }
            )["profile_id"]

            # 1. 前台切到 Account B 的隔离 Edge -> 自动跟随并实时出码
            with patch(
                "edgepod.web_api.detect_foreground_edge_profile",
                return_value=ForegroundEdgeMatch(hwnd=12345, pid=999, profile_id=p2, profile_name="Account B"),
            ):
                st = api.get_totp_float_state()
            self.assertEqual(st["mode"], "auto")
            self.assertEqual(st["source"], "foreground_live")
            self.assertEqual(st["target"]["id"], p2)
            self.assertTrue(st["totp"]["code"].isdigit())
            self.assertEqual(len(st["bound_profiles"]), 2)

            # 2. 用户点击浮窗本身（前台变成 EdgePod 自身）-> 保持跟随 Account B 且保留原 Edge hwnd
            with patch(
                "edgepod.web_api.detect_foreground_edge_profile",
                return_value=ForegroundEdgeMatch(hwnd=555, pid=os.getpid(), is_self=True),
            ):
                st2 = api.get_totp_float_state()
            self.assertEqual(st2["target"]["id"], p2)
            self.assertEqual(st2["source"], "foreground_recent")
            self.assertTrue(st2["can_refocus_edge"])

            # 3. 复制验证码并回焦原 Edge 窗口 (hwnd=12345)
            with (
                patch("edgepod.web_api._set_windows_clipboard") as mock_clip,
                patch("edgepod.web_api.focus_window", return_value=True) as mock_focus,
            ):
                copy_res = api.copy_totp_and_refocus("123456", True)
            self.assertTrue(copy_res["ok"])
            self.assertTrue(copy_res["refocused"])
            mock_clip.assert_called_once_with("123456")
            mock_focus.assert_called_once_with(12345)

            # 4. 手动锁定 Account A -> 即使前台切到 Account No2FA 仍保持显示 Account A
            api.set_totp_float_target("pinned", p1)
            with patch(
                "edgepod.web_api.detect_foreground_edge_profile",
                return_value=ForegroundEdgeMatch(hwnd=777, pid=888, profile_id=p3, profile_name="Account No2FA"),
            ):
                st3 = api.get_totp_float_state()
            self.assertEqual(st3["mode"], "pinned")
            self.assertEqual(st3["source"], "pinned")
            self.assertEqual(st3["target"]["id"], p1)
            self.assertIsNotNone(st3["totp"])

            # 5. 切回自动跟随且前台在未绑定 2FA 的隔离 Edge -> 明确提示未绑定
            with patch(
                "edgepod.web_api.detect_foreground_edge_profile",
                return_value=ForegroundEdgeMatch(hwnd=777, pid=888, profile_id=p3, profile_name="Account No2FA"),
            ):
                st4 = api.set_totp_float_target("auto", "")
            self.assertEqual(st4["target"]["id"], p3)
            self.assertIsNone(st4["totp"])
            self.assertIn("未绑定 2FA", st4["error"])

    def test_dock_position_multimonitor_dpi_and_auto_hide_sync(self) -> None:
        # 1. 双屏负坐标（左侧 1080p 副屏）吸附到 Edge 右上角
        x, y = compute_docked_float_position(
            float_width=320,
            float_height=160,
            monitor_work_area=(-1920, 0, 0, 1040),
            anchor_rect=(-1400, 100, -100, 900),
            app_mode=False,
            dpi_scale=1.0,
        )
        self.assertEqual((x, y), (-438, 194))
        self.assertGreaterEqual(x, -1920)
        self.assertLessEqual(x + 320, 0)

        # 2. 4K 150% DPI 下 Edge 拖出屏幕右边缘 -> 严格钳制回当前显示器可视工作区
        x2, y2 = compute_docked_float_position(
            float_width=480,
            float_height=240,
            monitor_work_area=(0, 0, 3840, 2100),
            anchor_rect=(3400, 2000, 4200, 2500),
            app_mode=True,
            dpi_scale=1.5,
        )
        self.assertLessEqual(x2 + 480, 3840)
        self.assertLessEqual(y2 + 240, 2100)
        self.assertGreaterEqual(x2, 0)
        self.assertGreaterEqual(y2, 0)

        # 3. _sync_float_window_once 状态机：隔离 Edge 前台吸附显示，切到其他软件自动隐藏，锁定模式保持可见
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "profiles.json"
            root_dir = Path(tmp) / "profiles"
            api = LauncherApi(ConfigStore(cfg_path))
            api.save_settings({"profiles_root": str(root_dir), "totp_storage_mode": "plain"})
            pid = api.save_profile(
                {
                    "name": "DockAcc",
                    "data_dir": str(root_dir / "dock-acc"),
                    "totp_secret_input": "JBSWY3DPEHPK3PXP",
                    "totp_storage_mode": "plain",
                }
            )["profile_id"]

            class _FakeHandle:
                def ToInt64(self) -> int:
                    return 9001

            class _FakeNative:
                Handle = _FakeHandle()

            class _FakeWin:
                native = _FakeNative()

            api._float_window = _FakeWin()

            # A. 隔离 Edge 在前台 -> 吸附到 Edge 右上角并显示
            with (
                patch("edgepod.web_api.get_window_raw_rect", return_value=(100, 100, 497, 295)),
                patch(
                    "edgepod.web_api.detect_foreground_edge_profile",
                    return_value=ForegroundEdgeMatch(hwnd=5001, pid=42, profile_id=pid, profile_name="DockAcc"),
                ),
                patch("edgepod.web_api.get_window_visible_rect", return_value=(1200, 40, 2400, 1300)),
                patch("edgepod.web_api.get_monitor_work_area_for_window", return_value=(0, 0, 2560, 1380)),
                patch("edgepod.web_api.get_window_dpi_scale", return_value=1.25),
                patch("edgepod.web_api.set_window_topmost_pos") as mock_pos,
                patch("edgepod.web_api.set_window_visible_no_activate") as mock_vis,
            ):
                api._sync_float_window_once()
                mock_pos.assert_called_once()
                nx, ny = mock_pos.call_args.args[1], mock_pos.call_args.args[2]
                self.assertEqual(nx, 2400 - 397 - round(18 * 1.25))
                self.assertEqual(ny, 40 + round(94 * 1.25))
                mock_vis.assert_called_with(9001, True)

            # B. 切到其他无关软件（自动模式）-> 自动隐藏
            with (
                patch("edgepod.web_api.get_window_raw_rect", return_value=(1981, 158, 2378, 353)),
                patch(
                    "edgepod.web_api.detect_foreground_edge_profile",
                    return_value=ForegroundEdgeMatch(hwnd=8888, pid=777),
                ),
                patch("edgepod.web_api.set_window_visible_no_activate") as mock_vis,
            ):
                api._sync_float_window_once()
                mock_vis.assert_called_with(9001, False)

            # C. 锁定模式切到其他软件，且窗口坐标跑出屏幕外 -> 保持可见并拉回可视区
            api._float_mode = "pinned"
            api._float_pinned_profile_id = pid
            with (
                patch("edgepod.web_api.get_window_raw_rect", return_value=(2800, 100, 3197, 295)),
                patch(
                    "edgepod.web_api.detect_foreground_edge_profile",
                    return_value=ForegroundEdgeMatch(hwnd=8888, pid=777),
                ),
                patch("edgepod.web_api.get_monitor_work_area_for_window", return_value=(0, 0, 2560, 1380)),
                patch("edgepod.web_api.get_window_dpi_scale", return_value=1.25),
                patch("edgepod.web_api.set_window_topmost_pos") as mock_pos,
                patch("edgepod.web_api.set_window_visible_no_activate") as mock_vis,
            ):
                api._sync_float_window_once()
                mock_pos.assert_called_once()
                clamped_x = mock_pos.call_args.args[1]
                self.assertLessEqual(clamped_x + 397, 2560)
                mock_vis.assert_called_with(9001, True)

    def test_companion_auto_spawn_auto_destroy_and_dismiss(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "profiles.json"
            root_dir = Path(tmp) / "profiles"
            api = LauncherApi(ConfigStore(cfg_path))
            api.save_settings({"profiles_root": str(root_dir), "totp_storage_mode": "plain"})
            pid_with = api.save_profile(
                {
                    "name": "Has2FA",
                    "data_dir": str(root_dir / "has-2fa"),
                    "totp_secret_input": "JBSWY3DPEHPK3PXP",
                    "totp_storage_mode": "plain",
                }
            )["profile_id"]
            pid_no = api.save_profile(
                {
                    "name": "No2FA",
                    "data_dir": str(root_dir / "no-2fa"),
                }
            )["profile_id"]

            # 1. 前台切到未绑 2FA 的隔离 Edge -> 不会自动弹出浮窗
            with (
                patch(
                    "edgepod.web_api.detect_foreground_edge_profile",
                    return_value=ForegroundEdgeMatch(hwnd=6001, pid=11, profile_id=pid_no, profile_name="No2FA"),
                ),
                patch.object(api, "_spawn_float_window") as mock_spawn,
            ):
                api._sync_float_window_once()
                mock_spawn.assert_not_called()

            # 2. 前台切到绑定了 2FA 的隔离 Edge -> 自动伴随弹出浮窗
            with (
                patch(
                    "edgepod.web_api.detect_foreground_edge_profile",
                    return_value=ForegroundEdgeMatch(hwnd=6002, pid=12, profile_id=pid_with, profile_name="Has2FA"),
                ),
                patch("edgepod.web_api.get_window_visible_rect", return_value=(1000, 40, 2200, 1100)),
                patch.object(api, "_spawn_float_window", return_value={"ok": True}) as mock_spawn,
            ):
                api._sync_float_window_once()
                mock_spawn.assert_called_once()
                self.assertEqual(mock_spawn.call_args.kwargs["anchor_hwnd"], 6002)

            # 3. 浮窗伴随中，切回 EdgePod 主窗口 -> 自动隐藏（不在主窗悬停）
            class _FakeHandle:
                def ToInt64(self) -> int:
                    return 9002

            class _FakeNative:
                Handle = _FakeHandle()

            class _FakeWin:
                native = _FakeNative()

            api._float_window = _FakeWin()
            api._float_mode = "auto"
            api._float_docked_hwnd = 6002

            with (
                patch(
                    "edgepod.web_api.get_window_raw_rect",
                    side_effect=lambda h: (100, 100, 497, 295) if h in (9002, 6002) else None,
                ),
                patch(
                    "edgepod.web_api.detect_foreground_edge_profile",
                    return_value=ForegroundEdgeMatch(hwnd=7001, pid=os.getpid(), is_self=True),
                ),
                patch("edgepod.web_api.set_window_visible_no_activate") as mock_vis,
            ):
                api._sync_float_window_once()
                mock_vis.assert_called_with(9002, False)

            # 4. 所伴随的隔离 Edge (6002) 关闭了 -> 自动销毁浮窗
            with (
                patch(
                    "edgepod.web_api.get_window_raw_rect",
                    side_effect=lambda h: (100, 100, 497, 295) if h == 9002 else None,
                ),
                patch(
                    "edgepod.web_api.detect_foreground_edge_profile",
                    return_value=ForegroundEdgeMatch(hwnd=7001, pid=os.getpid(), is_self=True),
                ),
                patch.object(api, "_destroy_float_window") as mock_destroy,
            ):
                api._sync_float_window_once()
                mock_destroy.assert_called_once_with(record_dismiss=False)

            # 5. 用户手动点 × 关闭当前 Edge 窗口的浮窗 -> 该 Edge 会话内不再重复弹出
            api._float_window = _FakeWin()
            api._float_mode = "auto"
            api._float_docked_hwnd = 6003
            api.close_totp_float_window()
            self.assertIn(6003, api._dismissed_edge_hwnds)
            with (
                patch(
                    "edgepod.web_api.detect_foreground_edge_profile",
                    return_value=ForegroundEdgeMatch(hwnd=6003, pid=13, profile_id=pid_with, profile_name="Has2FA"),
                ),
                patch("edgepod.web_api.get_window_visible_rect", return_value=(1000, 40, 2200, 1100)),
                patch.object(api, "_spawn_float_window") as mock_spawn,
            ):
                api._sync_float_window_once()
                mock_spawn.assert_not_called()

            # 6. 顶栏开关持久化切换
            t1 = api.toggle_auto_totp_float()
            self.assertTrue(t1["ok"])
            self.assertFalse(t1["enabled"])
            t2 = api.toggle_auto_totp_float()
            self.assertTrue(t2["enabled"])
            self.assertEqual(len(api._dismissed_edge_hwnds), 0)


if __name__ == "__main__":
    unittest.main()
