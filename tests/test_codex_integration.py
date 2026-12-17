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
    _find_bundled_msix_codex_exe,
    _resolve_native_codex_from_npm_cmd,
    build_codex_subprocess_argv,
    decode_process_bytes,
    find_codex_cli,
    get_codex_desktop_status,
    parse_device_auth_output,
    strip_ansi,
)
from edgepod.codex_quota import query_codex_active_status, query_codex_login_status
from edgepod.edge_args import CLEAN_PROFILE_FLAGS, build_edge_args
from edgepod.models import Profile
from edgepod.win_process import get_current_session_id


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

    def test_decode_process_bytes_handles_utf8_and_gbk_without_mojibake(self) -> None:
        msg = "'node' 不是内部或外部命令，也不是可运行的程序。"
        self.assertEqual(decode_process_bytes(msg.encode("utf-8")), msg)
        self.assertEqual(decode_process_bytes(msg.encode("gb18030")), msg)
        self.assertNotIn("\ufffd", decode_process_bytes("拒绝访问。".encode("gbk")))

    def test_find_codex_cli_filters_ps1_and_wraps_cmd_safely(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ps1 = Path(tmp) / "codex.ps1"
            ps1.write_text("# ps1", encoding="utf-8")
            cmd = Path(tmp) / "codex.cmd"
            cmd.write_text("@echo off\r\n", encoding="utf-8")
            exe = Path(tmp) / "codex.exe"
            exe.write_bytes(b"")

            # 手动配置 .ps1 在 Windows 上不被误判为可直接执行的二进制
            if os.name == "nt":
                with mock.patch("shutil.which", return_value=None), mock.patch.dict(
                    os.environ, {"LOCALAPPDATA": tmp, "APPDATA": tmp}, clear=False
                ):
                    self.assertNotEqual(find_codex_cli(str(ps1)), os.path.normpath(str(ps1)))

            self.assertEqual(find_codex_cli(str(exe)), os.path.normpath(str(exe)))
            self.assertEqual(find_codex_cli(str(cmd)), os.path.normpath(str(cmd)))

            if os.name == "nt":
                argv_cmd = build_codex_subprocess_argv(str(cmd), ["app-server", "--stdio"])
                self.assertEqual(argv_cmd[1:3], ["/d", "/c"])
                self.assertEqual(argv_cmd[3], str(cmd))
                argv_exe = build_codex_subprocess_argv(str(exe), ["app-server", "--stdio"])
                self.assertEqual(argv_exe[0], str(exe))

    @unittest.skipUnless(os.name == "nt", "仅在 Windows 环境下运行")
    def test_gbk_cli_error_does_not_garble_status_badge_and_session_id_valid(self) -> None:
        self.assertIsInstance(get_current_session_id(), int)
        with tempfile.TemporaryDirectory() as tmp:
            # 模拟一个失败并以 GBK 中文报错退出的 .cmd 垫片
            bad_py = Path(tmp) / "gbk_fail.py"
            bad_py.write_text(
                "import sys\n"
                "sys.stderr.buffer.write('拒绝访问：无法启动 codex。\\n'.encode('gbk'))\n"
                "sys.exit(1)\n",
                encoding="utf-8",
            )
            bad_cmd = Path(tmp) / "bad_codex.cmd"
            bad_cmd.write_text(f'@"{sys.executable}" "{bad_py}" %*\r\n', encoding="utf-8")

            with self.assertRaises(RuntimeError) as ctx:
                query_codex_login_status(str(bad_cmd))
            self.assertIn("拒绝访问", str(ctx.exception))
            self.assertNotIn("\ufffd", str(ctx.exception))

            res = query_codex_active_status(str(bad_cmd))
            self.assertFalse(res.ok)
            self.assertEqual(res.status_text, "Codex CLI 异常")
            self.assertIn("拒绝访问", res.degraded_reason)
            self.assertNotIn("\ufffd", res.degraded_reason)

    @unittest.skipUnless(os.name == "nt", "仅在 Windows 环境下运行")
    def test_resolve_native_codex_from_npm_and_msix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            npm_dir = Path(tmp) / "npm"
            npm_dir.mkdir()
            cmd = npm_dir / "codex.cmd"
            cmd.write_text("@echo off\r\n", encoding="utf-8")
            native = (
                npm_dir
                / "node_modules"
                / "@openai"
                / "codex-win32-x64"
                / "vendor"
                / "x86_64-pc-windows-msvc"
                / "codex"
                / "codex.exe"
            )
            native.parent.mkdir(parents=True, exist_ok=True)
            native.write_bytes(b"\x00" * 1_100_000)

            resolved = _resolve_native_codex_from_npm_cmd(str(cmd))
            self.assertEqual(resolved, os.path.normpath(str(native)))

        # 若本机装有 OpenAI.Codex 桌面端，应能探测到其内置的原生 resources\codex.exe
        msix_exe = _find_bundled_msix_codex_exe()
        if msix_exe is not None:
            self.assertTrue(msix_exe.lower().endswith(r"\app\resources\codex.exe"))
            self.assertTrue(os.path.isfile(msix_exe))


if __name__ == "__main__":
    unittest.main()
