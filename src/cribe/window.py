"""The window: one local HTML page in a native web view, driven by WindowApi."""

from pathlib import Path

import webview

from cribe.config import Config
from cribe.window_api import WindowApi

PAGE = Path(__file__).with_name("window.html")


def run(config: Config, config_path: Path) -> None:
    webview.create_window(
        "Cribe",
        html=PAGE.read_text(encoding="utf-8"),  # from a string: no web server, no port
        js_api=WindowApi(config, config_path),
        width=1040,
        height=700,
        min_size=(760, 480),
        text_select=True,
    )
    webview.start()
