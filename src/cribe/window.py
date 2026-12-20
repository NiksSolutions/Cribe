"""The window: one local HTML page in a native web view, driven by WindowApi."""

from pathlib import Path

import webview

from cribe.config import Config
from cribe.window_api import PAGE, WindowApi


def _choose(kind: str, current: str) -> str | None:
    dialog = webview.FileDialog.FOLDER if kind == "folder" else webview.FileDialog.OPEN
    start = Path(current).expanduser()
    folder = start if start.is_dir() else start.parent
    chosen = webview.windows[0].create_file_dialog(dialog, directory=str(folder))
    return str(chosen[0]) if chosen else None


def run(config: Config, config_path: Path) -> None:
    webview.create_window(
        "Cribe",
        html=PAGE.read_text(encoding="utf-8"),  # from a string: no web server, no port
        js_api=WindowApi(config, config_path, choose=_choose),
        width=1040,
        height=700,
        min_size=(760, 480),
        text_select=True,
    )
    webview.start()
