"""Codex 设备码解析、隔离 Edge 联动与桌面端检测测试。"""

from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest import mock

from edgepod.codex_integration import (
    CodexDeviceLoginManager,
    find_codex_cli,
    get_codex_desktop_status,
    parse_device_auth_output,
    strip_ansi,
)
from edgepod.edge_args import CLEAN_PROFILE_FLAGS, build_edge_args
from edgepod.models import Profile


class TestCodexIntegration(unittest.TestCase):
    def test_strip_ansi_and_parse_device_auth_output(self) -> None:
        sample = (
            "\x1b[1mWelcome to Codex [v0.174.0]\x1b[0m\n"
            "Follow these steps to sign in with ChatGPT using device code authorization:\n\n"
            "1. Open this link in your browser and sign in to your account\n"
            "   \x1b[36mhttps://auth.openai.com/codex/device\x1b[0m\n\n"
            "2. Enter this one-time code (expires in 15 minutes)\n"
            "   \x1b[1;33mWXYZ-49281\x1b[0m\n"
        )
        self.assertNotIn("\x1b", strip_ansi(sample))
        url, code = parse_device_auth_output(sample)
        self.assertEqual(url, "https://auth.openai.com/codex/device")
        self.assertEqual(code, "WXYZ-49281")

    def test_parse_ignores_dates_and_non_code_tokens(self) -> None:
        sample = (
            "Date: 2026-1216\n"
            "Version: codex-cli 0.174.0\n"
            "Visit https://auth.openai.com/codex/device.\n"
            "Code: AB12-CD34\n"
        )
        url, code = parse_device_auth_output(sample)
        self.assertEqual(url, "https://auth.openai.com/codex/device")
        self.assertEqual(code, "AB12-CD34")

    def test_override_url_forces_normal_window_while_keeping_isolation_and_proxy(self) -> None:
        prof = Profile(
            name="ChatGPT Plus",
            data_dir=r"D:\Edge-Profiles\chatgpt-plus",
            startup_url="https://chatgpt.com",
            app_mode=True,
            proxy="http://127.0.0.1:7890",
        )
        args = build_edge_args(
            prof,
            override_url="https://auth.openai.com/codex/device",
            force_normal_window=True,
        )
        self.assertEqual(
            args,
            [
                f"--user-data-dir={os.path.normpath(r'D:\Edge-Profiles\chatgpt-plus')}",
                *CLEAN_PROFILE_FLAGS,
                "--proxy-server=http://127.0.0.1:7890",
                "https://auth.openai.com/codex/device",
            ],
        )

    def test_detect_local_codex_without_side_effects(self) -> None:
        # 仅只读探测，不修改任何配置或重启桌面端
        cli = find_codex_cli("")
        self.assertTrue(cli is None or os.path.isfile(cli))
        dt = get_codex_desktop_status(check_installed=True)
        self.assertIsInstance(dt.installed, bool)
        self.assertIsInstance(dt.running, bool)

    def test_device_login_manager_lifecycle_with_mock_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stub_py = Path(tmp) / "fake_codex.py"
            stub_py.write_text(
                "import sys, time\n"
                "print('1. Open https://auth.openai.com/codex/device', flush=True)\n"
                "print('2. Code: QWER-56789', flush=True)\n"
                "time.sleep(0.4)\n"
                "print('Successfully logged in', flush=True)\n",
                encoding="utf-8",
            )
            stub_cmd = Path(tmp) / "fake_codex.cmd"
            stub_cmd.write_text(f'@"{sys.executable}" "{stub_py}" %*\r\n', encoding="utf-8")

            copied_codes: list[str] = []
            launched_calls: list[tuple[str, bool]] = []

            def fake_launch(profile, edge_exe, *, override_url=None, force_normal_window=False):
                launched_calls.append((override_url or "", force_normal_window))
                return 99999

            prof = Profile(
                name="测试账号",
                data_dir=str(Path(tmp) / "profile"),
                startup_url="https://chatgpt.com",
                app_mode=True,
            )
            mgr = CodexDeviceLoginManager()

            with mock.patch("edgepod.codex_integration.launch_edge_profile", side_effect=fake_launch):
                res = mgr.start(
                    profile=prof,
                    edge_exe=r"C:\fake\msedge.exe",
                    codex_exe=str(stub_cmd),
                    method="device",
                    copy_clipboard_fn=copied_codes.append,
                )
                self.assertTrue(res["ok"], res)
                sid = res["session"]["session_id"]

                final = None
                for _ in range(40):
                    st = mgr.get_status(sid)
                    if st["ok"] and st["session"]["status"] in ("succeeded", "failed"):
                        final = st["session"]
                        break
                    time.sleep(0.1)

            self.assertIsNotNone(final)
            self.assertEqual(final["status"], "succeeded", final)
            self.assertEqual(final["user_code"], "QWER-56789")
            self.assertEqual(final["verification_url"], "https://auth.openai.com/codex/device")
            self.assertEqual(copied_codes, ["QWER-56789"])
            self.assertEqual(launched_calls, [("https://auth.openai.com/codex/device", True)])

    def test_browser_oauth_manager_lifecycle_with_mock_app_server(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stub_py = Path(tmp) / "fake_app_server.py"
            stub_py.write_text(
                "import json, sys, time\n"
                "for line in sys.stdin:\n"
                "    msg = json.loads(line)\n"
                "    if msg.get('id') == 1:\n"
                "        print(json.dumps({'id': 1, 'result': {'codexHome': 'C:/fake'}}), flush=True)\n"
                "    elif msg.get('id') == 2 and msg.get('method') == 'account/login/start':\n"
                "        assert msg['params']['type'] == 'chatgpt'\n"
                "        print(json.dumps({'id': 2, 'result': {'type': 'chatgpt', 'loginId': 'lid-123', 'authUrl': 'https://auth.openai.com/oauth/authorize?state=abc'}}), flush=True)\n"
                "        time.sleep(0.25)\n"
                "        print(json.dumps({'method': 'account/login/completed', 'params': {'loginId': 'lid-123', 'success': True, 'error': None}}), flush=True)\n"
                "        break\n",
                encoding="utf-8",
            )
            stub_cmd = Path(tmp) / "fake_codex.cmd"
            stub_cmd.write_text(f'@"{sys.executable}" "{stub_py}" %*\r\n', encoding="utf-8")

            launched_calls: list[tuple[str, bool]] = []

            def fake_launch(profile, edge_exe, *, override_url=None, force_normal_window=False):
                launched_calls.append((override_url or "", force_normal_window))
                return 88888

            prof = Profile(
                name="Team 账号",
                data_dir=str(Path(tmp) / "team-profile"),
                startup_url="https://chatgpt.com",
                app_mode=True,
            )
            mgr = CodexDeviceLoginManager()

            with mock.patch("edgepod.codex_integration.launch_edge_profile", side_effect=fake_launch):
                res = mgr.start(
                    profile=prof,
                    edge_exe=r"C:\fake\msedge.exe",
                    codex_exe=str(stub_cmd),
                    method="browser",
                )
                self.assertTrue(res["ok"], res)
                sid = res["session"]["session_id"]

                final = None
                for _ in range(40):
                    st = mgr.get_status(sid)
                    if st["ok"] and st["session"]["status"] in ("succeeded", "failed"):
                        final = st["session"]
                        break
                    time.sleep(0.1)

            self.assertIsNotNone(final)
            self.assertEqual(final["method"], "browser")
            self.assertEqual(final["status"], "succeeded", final)
            self.assertEqual(final["verification_url"], "https://auth.openai.com/oauth/authorize?state=abc")
            self.assertEqual(
                launched_calls,
                [("https://auth.openai.com/oauth/authorize?state=abc", True)],
            )


if __name__ == "__main__":
    unittest.main()
