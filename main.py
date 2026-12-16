"""命令行启动入口：默认启动 EdgePod 现代 WebView2 桌面界面，支持 --tk 回退经典界面。"""

from __future__ import annotations

import sys


def main() -> None:
    if "--tk" in sys.argv:
        from edgepod.gui import run_gui

        run_gui()
        return

    try:
        import webview  # noqa: F401
    except ImportError:
        from edgepod.gui import run_gui

        run_gui()
        return

    from edgepod.web_api import run_webview_app

    run_webview_app(debug="--debug" in sys.argv)


if __name__ == "__main__":
    main()
