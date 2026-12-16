"""Windows 命令行解析、快捷方式生成与 GUI 初始化集成测试。"""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import tempfile
import tkinter as tk
import unittest

from edgepod.edge_args import find_edge_executable
from edgepod.gui import EdgeLauncherApp
from edgepod.models import Profile, normalize_path_key
from edgepod.shortcut import create_desktop_shortcut, get_desktop_dir
from edgepod.storage import ConfigStore
from edgepod.win_process import (
    enumerate_edge_processes,
    extract_edge_cmdline_meta,
    parse_windows_command_line,
)


class TestWindowsIntegration(unittest.TestCase):
    def test_parse_and_extract_edge_cmdline(self) -> None:
        cmd_main = (
            r'"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" '
            r'--user-data-dir="D:\Edge-Profiles\ChatGPT 主号" '
            r'--proxy-server=http://127.0.0.1:7890 --app=https://chatgpt.com'
        )
        argv = parse_windows_command_line(cmd_main)
        self.assertEqual(len(argv), 4)
        key, is_main = extract_edge_cmdline_meta(cmd_main)
        self.assertEqual(key, normalize_path_key(r"D:\Edge-Profiles\ChatGPT 主号"))
        self.assertTrue(is_main)

        cmd_child = (
            r'"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" '
            r'--type=renderer --user-data-dir "D:\Edge-Profiles\ChatGPT 主号"'
        )
        key2, is_main2 = extract_edge_cmdline_meta(cmd_child)
        self.assertEqual(key2, key)
        self.assertFalse(is_main2)

    def test_enumerate_edge_processes_does_not_crash(self) -> None:
        procs = enumerate_edge_processes()
        self.assertIsInstance(procs, list)

    def test_get_desktop_dir_and_create_shortcut_roundtrip(self) -> None:
        desktop = get_desktop_dir()
        self.assertTrue(desktop.is_dir(), f"桌面目录应存在: {desktop}")

        edge_exe = find_edge_executable("")
        if not edge_exe:
            self.skipTest("当前环境未安装 Microsoft Edge")

        with tempfile.TemporaryDirectory() as tmp:
            profile = Profile(
                name="ChatGPT Plus (主力)",
                data_dir=r"D:\Edge-Profiles\ChatGPT Plus",
                notes="测试备注 & 特殊字符 $100",
                startup_url="https://chatgpt.com",
                app_mode=True,
                proxy="http://127.0.0.1:7890",
            )
            lnk_path = create_desktop_shortcut(profile, edge_exe, desktop_dir=Path(tmp))
            self.assertTrue(lnk_path.is_file())
            self.assertEqual(lnk_path.suffix.lower(), ".lnk")

            # 使用 WScript.Shell 回读 .lnk 内容验证参数完整性
            env = os.environ.copy()
            env["TEST_LNK"] = str(lnk_path)
            proc = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "$ws = New-Object -ComObject WScript.Shell; "
                    "$sc = $ws.CreateShortcut($env:TEST_LNK); "
                    "Write-Output $sc.TargetPath; "
                    "Write-Output $sc.Arguments; "
                    "Write-Output $sc.Description",
                ],
                env=env,
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            lines = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
            self.assertEqual(os.path.normcase(lines[0]), os.path.normcase(edge_exe))
            self.assertIn("--user-data-dir=D:\\Edge-Profiles\\ChatGPT Plus", lines[1])
            self.assertIn("--proxy-server=http://127.0.0.1:7890", lines[1])
            self.assertIn("--app=https://chatgpt.com", lines[1])
            self.assertIn("特殊字符 $100", lines[2])

    def test_gui_smoke_initialization(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ConfigStore(Path(tmp) / "profiles.json")
            root = tk.Tk()
            root.withdraw()
            try:
                app = EdgeLauncherApp(root, store=store)
                root.update_idletasks()
                self.assertEqual(len(app.config.profiles), 0)
                app._on_window_close()
            except Exception:
                try:
                    root.destroy()
                except tk.TclError:
                    pass
                raise


if __name__ == "__main__":
    unittest.main()
