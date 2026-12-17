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
    CodexDesktopStatus,
    CodexDeviceLoginManager,
    _find_bundled_msix_codex_exe,
    _find_bundled_standalone_codex_exe,
    _is_codex_desktop_image_path,
    _resolve_native_codex_from_npm_cmd,
    build_codex_subprocess_argv,
    decode_process_bytes,
    discover_codex_desktop_install,
    discover_codex_desktop_standalone,
    find_codex_cli,
    get_codex_desktop_status,
    launch_codex_desktop,
    parse_device_auth_output,
    restart_codex_desktop,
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

    @unittest.skipUnless(os.name == "nt", "仅在 Windows 环境下运行")
    def test_standalone_codex_desktop_discovery_and_image_path_matching(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # 空目录不应误判为已安装
            self.assertIsNone(discover_codex_desktop_standalone(tmp))

            standalone_root = Path(tmp) / "Programs" / "OpenAI.Codex_Standalone"
            app_dir = standalone_root / "app"
            app_dir.mkdir(parents=True, exist_ok=True)
            # 缺少 ChatGPT.exe / Codex.exe 时仍返回 None
            self.assertIsNone(discover_codex_desktop_standalone(tmp))

            # 兼容 Codex.exe
            codex_gui = app_dir / "Codex.exe"
            codex_gui.write_bytes(b"gui")
            found_codex = discover_codex_desktop_standalone(tmp)
            self.assertIsNotNone(found_codex)
            assert found_codex is not None
            self.assertEqual(found_codex.mode, "standalone")
            self.assertEqual(found_codex.exe_path, os.path.normpath(str(codex_gui)))
            self.assertEqual(found_codex.launcher_vbs, "")

            # 存在 ChatGPT.exe 与 launch-codex.vbs 时优先匹配
            chatgpt_gui = app_dir / "ChatGPT.exe"
            chatgpt_gui.write_bytes(b"gui")
            vbs_path = standalone_root / "launch-codex.vbs"
            vbs_path.write_text("' launcher", encoding="utf-8")
            found = discover_codex_desktop_standalone(tmp)
            self.assertIsNotNone(found)
            assert found is not None
            self.assertEqual(found.exe_path, os.path.normpath(str(chatgpt_gui)))
            self.assertEqual(found.launcher_vbs, os.path.normpath(str(vbs_path)))

            # 独立版存在时 discover_codex_desktop_install 优先命中且不触发 MSIX 查询
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": tmp}, clear=False), mock.patch(
                "edgepod.codex_integration.discover_codex_desktop_aumid",
                side_effect=AssertionError("独立版存在时不应触发 MSIX 查询"),
            ):
                inst = discover_codex_desktop_install()
                self.assertEqual(inst.mode, "standalone")
                self.assertTrue(inst.installed)

            # 独立版不存在时自动回退 MSIX 探测
            with tempfile.TemporaryDirectory() as empty_tmp:
                with mock.patch.dict(os.environ, {"LOCALAPPDATA": empty_tmp}, clear=False), mock.patch(
                    "edgepod.codex_integration.discover_codex_desktop_aumid",
                    return_value="OpenAI.Codex_2p2nqsd0c76g0!App",
                ):
                    inst_msix = discover_codex_desktop_install()
                    self.assertEqual(inst_msix.mode, "msix")
                    self.assertEqual(inst_msix.aumid, "OpenAI.Codex_2p2nqsd0c76g0!App")

        # 进程路径匹配：独立版 & MSIX 均识别，且排除内置 CLI（app\resources\codex.exe）和无关程序
        self.assertTrue(
            _is_codex_desktop_image_path(
                r"C:\Users\BaiLiQX\AppData\Local\Programs\OpenAI.Codex_Standalone\app\ChatGPT.exe",
                standalone_dir=r"C:\Users\BaiLiQX\AppData\Local\Programs\OpenAI.Codex_Standalone",
            )
        )
        self.assertTrue(
            _is_codex_desktop_image_path(
                r"C:\Users\BaiLiQX\AppData\Local\Programs\OpenAI.Codex_Standalone\app\Codex.exe",
                standalone_dir=r"C:\Users\BaiLiQX\AppData\Local\Programs\OpenAI.Codex_Standalone",
            )
        )
        self.assertTrue(
            _is_codex_desktop_image_path(
                r"C:\Program Files\WindowsApps\OpenAI.Codex_26.310.0.0_x64__2p2nqsd0c76g0\app\ChatGPT.exe"
            )
        )
        self.assertFalse(
            _is_codex_desktop_image_path(
                r"C:\Users\BaiLiQX\AppData\Local\Programs\OpenAI.Codex_Standalone\app\resources\codex.exe",
                standalone_dir=r"C:\Users\BaiLiQX\AppData\Local\Programs\OpenAI.Codex_Standalone",
            )
        )
        self.assertFalse(
            _is_codex_desktop_image_path(
                r"C:\Program Files\WindowsApps\OpenAI.Codex_26.310.0.0_x64__2p2nqsd0c76g0\app\resources\codex.exe"
            )
        )
        self.assertFalse(_is_codex_desktop_image_path(r"C:\Program Files\OtherApp\ChatGPT.exe"))

    @unittest.skipUnless(os.name == "nt", "仅在 Windows 环境下运行")
    def test_launch_and_restart_codex_desktop_standalone_vs_msix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            standalone_root = Path(tmp) / "Programs" / "OpenAI.Codex_Standalone"
            app_dir = standalone_root / "app"
            app_dir.mkdir(parents=True, exist_ok=True)
            chatgpt_exe = app_dir / "ChatGPT.exe"
            chatgpt_exe.write_bytes(b"gui")
            vbs_path = standalone_root / "launch-codex.vbs"
            vbs_path.write_text("' vbs", encoding="utf-8")

            # 1) 独立版带 launch-codex.vbs 时走 wscript.exe //B //NoLogo
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": tmp}, clear=False), mock.patch(
                "edgepod.codex_integration._resolve_wscript_exe",
                return_value=r"C:\Windows\System32\wscript.exe",
            ), mock.patch("subprocess.Popen") as popen_mock:
                ok, _msg = launch_codex_desktop()
                self.assertTrue(ok)
                popen_mock.assert_called_once_with(
                    [
                        r"C:\Windows\System32\wscript.exe",
                        "//B",
                        "//NoLogo",
                        os.path.normpath(str(vbs_path)),
                    ],
                    cwd=os.path.normpath(str(standalone_root)),
                    close_fds=True,
                )

            # 2) 无 launch-codex.vbs 时直接启动 app\ChatGPT.exe
            vbs_path.unlink()
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": tmp}, clear=False), mock.patch(
                "subprocess.Popen"
            ) as popen_mock:
                ok, _msg = launch_codex_desktop()
                self.assertTrue(ok)
                popen_mock.assert_called_once_with(
                    [os.path.normpath(str(chatgpt_exe))],
                    cwd=os.path.normpath(str(app_dir)),
                    close_fds=True,
                )

            # 3) restart_codex_desktop 在独立版运行态下执行 WM_CLOSE 等待退出后重新拉起
            status_seq = [
                CodexDesktopStatus(installed=True, running=True, gui_pids=[1234], window_count=1, mode="standalone"),
                CodexDesktopStatus(installed=True, running=False, mode="standalone"),
            ]
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": tmp}, clear=False), mock.patch(
                "edgepod.codex_integration.get_codex_desktop_status",
                side_effect=status_seq,
            ), mock.patch(
                "edgepod.codex_integration.graceful_close_codex_desktop",
                return_value=("close_sent", 1, "已发送正常关闭请求"),
            ) as close_mock, mock.patch("subprocess.Popen") as popen_mock, mock.patch("time.sleep"):
                res = restart_codex_desktop(wait_timeout=3.0)
                self.assertTrue(res["ok"], res)
                self.assertEqual(res["status"], "restarted")
                close_mock.assert_called_once()
                popen_mock.assert_called_once_with(
                    [os.path.normpath(str(chatgpt_exe))],
                    cwd=os.path.normpath(str(app_dir)),
                    close_fds=True,
                )

        # 4) 无独立版时（如 OpticUsers）保持原有 MSIX shell:AppsFolder 启动逻辑
        with tempfile.TemporaryDirectory() as empty_tmp:
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": empty_tmp}, clear=False), mock.patch(
                "edgepod.codex_integration.discover_codex_desktop_aumid",
                return_value="OpenAI.Codex_2p2nqsd0c76g0!App",
            ), mock.patch("subprocess.Popen") as popen_mock:
                ok, _msg = launch_codex_desktop()
                self.assertTrue(ok)
                popen_mock.assert_called_once_with(
                    ["explorer.exe", r"shell:AppsFolder\OpenAI.Codex_2p2nqsd0c76g0!App"],
                    close_fds=True,
                )

    @unittest.skipUnless(os.name == "nt", "仅在 Windows 环境下运行")
    def test_find_codex_cli_standalone_companion_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cli_path = (
                Path(tmp)
                / "Programs"
                / "OpenAI.Codex_Standalone"
                / "app"
                / "resources"
                / "codex.exe"
            )
            cli_path.parent.mkdir(parents=True, exist_ok=True)
            cli_path.write_bytes(b"\x00" * 1_100_000)

            self.assertEqual(
                _find_bundled_standalone_codex_exe(tmp),
                os.path.normpath(str(cli_path)),
            )

            with mock.patch("shutil.which", return_value=None), mock.patch.dict(
                os.environ, {"LOCALAPPDATA": tmp, "APPDATA": tmp}, clear=False
            ), mock.patch(
                "edgepod.codex_integration.Path.home",
                return_value=Path(tmp) / "fake_home",
            ), mock.patch(
                "edgepod.codex_integration._find_bundled_msix_codex_exe",
                return_value=None,
            ):
                found = find_codex_cli("")
                self.assertEqual(found, os.path.normpath(str(cli_path)))


if __name__ == "__main__":
    unittest.main()
