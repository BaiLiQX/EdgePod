"""Edge 启动参数拼接与代理字段解析测试。"""

from __future__ import annotations

import os
import unittest

from edgepod.edge_args import (
    CLEAN_PROFILE_FLAGS,
    build_command_preview,
    build_edge_args,
    normalize_url,
    parse_proxy_args,
)
from edgepod.models import Profile


class TestEdgeArgs(unittest.TestCase):
    def test_normalize_url(self) -> None:
        self.assertEqual(normalize_url(""), "")
        self.assertEqual(normalize_url("   "), "")
        self.assertEqual(normalize_url("chatgpt.com"), "https://chatgpt.com")
        self.assertEqual(normalize_url("http://localhost:3000"), "http://localhost:3000")
        self.assertEqual(normalize_url("https://claude.ai/new"), "https://claude.ai/new")
        self.assertEqual(normalize_url("edge://settings"), "edge://settings")

    def test_parse_proxy_args(self) -> None:
        self.assertEqual(parse_proxy_args(""), [])
        self.assertEqual(parse_proxy_args("   "), [])
        self.assertEqual(
            parse_proxy_args("http://127.0.0.1:7890"),
            ["--proxy-server=http://127.0.0.1:7890"],
        )
        self.assertEqual(
            parse_proxy_args("socks5://127.0.0.1:1080"),
            ["--proxy-server=socks5://127.0.0.1:1080"],
        )
        self.assertEqual(
            parse_proxy_args("--proxy-server=http://127.0.0.1:7890 --proxy-bypass-list=<-loopback>"),
            ["--proxy-server=http://127.0.0.1:7890", "--proxy-bypass-list=<-loopback>"],
        )

    def test_build_edge_args_normal_and_app_modes(self) -> None:
        p_normal = Profile(
            name="普通",
            data_dir=r"D:\Edge-Profiles\normal",
            startup_url="chatgpt.com",
            app_mode=False,
            proxy="",
        )
        self.assertEqual(
            build_edge_args(p_normal),
            [
                f"--user-data-dir={os.path.normpath(r'D:\Edge-Profiles\normal')}",
                *CLEAN_PROFILE_FLAGS,
                "https://chatgpt.com",
            ],
        )

        p_app = Profile(
            name="应用模式",
            data_dir=r"D:\Edge-Profiles\app mode",
            startup_url="https://chatgpt.com",
            app_mode=True,
            proxy="http://127.0.0.1:7890",
            disable_extensions=True,
        )
        self.assertEqual(
            build_edge_args(p_app),
            [
                f"--user-data-dir={os.path.normpath(r'D:\Edge-Profiles\app mode')}",
                *CLEAN_PROFILE_FLAGS,
                "--disable-extensions",
                "--proxy-server=http://127.0.0.1:7890",
                "--app=https://chatgpt.com",
            ],
        )

        p_sync = Profile(
            name="允许微软联动",
            data_dir=r"D:\Edge-Profiles\sync",
            startup_url="",
            app_mode=False,
            proxy="",
            allow_ms_sync=True,
        )
        self.assertEqual(
            build_edge_args(p_sync),
            [f"--user-data-dir={os.path.normpath(r'D:\Edge-Profiles\sync')}"],
        )

    def test_build_command_preview_quotes_spaces(self) -> None:
        p = Profile(
            name="带空格",
            data_dir=r"D:\Edge-Profiles\ChatGPT Plus",
            startup_url="https://chatgpt.com",
            app_mode=True,
        )
        preview = build_command_preview(p, r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
        self.assertIn('"C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe"', preview)
        self.assertIn('"--user-data-dir=D:\\Edge-Profiles\\ChatGPT Plus"', preview)
        self.assertIn("--app=https://chatgpt.com", preview)


if __name__ == "__main__":
    unittest.main()
