"""PyInstaller 独立可执行文件入口（EdgePod 现代 WebView2 桌面端）。"""

from __future__ import annotations

import ctypes
import sys

from edgepod.web_api import run_webview_app


def _show_fatal_error(message: str) -> None:
    try:
        ctypes.windll.user32.MessageBoxW(None, message, "EdgePod - 启动失败", 0x10)
    except Exception:
        print(message, file=sys.stderr)


def main() -> None:
    try:
        run_webview_app(debug="--debug" in sys.argv)
    except Exception as exc:
        _show_fatal_error(
            f"程序启动失败：{exc}\n\n"
            "请确认系统已安装 Microsoft Edge WebView2 Runtime（Windows 11 默认自带）。"
        )
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
