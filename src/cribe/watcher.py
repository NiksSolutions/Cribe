"""Notices calls and the hotkey, through the helper's watch mode.

`cribe-capture --watch` reports which apps take audio from a microphone, and
presses of the hotkey. Cribe asks whether to record when a call app starts
using the microphone; it never records without the consent question.
"""

import json
import subprocess
import threading
from collections.abc import Callable
from pathlib import Path

# Bundle IDs (or their start) of apps a call is held in, and their names.
CALL_APPS = {
    "com.microsoft.teams": "Microsoft Teams",
    "us.zoom": "Zoom",
    "com.cisco.webex": "Webex",
    "Cisco-Systems.Spark": "Webex",
    "com.apple.FaceTime": "FaceTime",
    "com.tinyspeck.slackmacgap": "Slack",
    # Browsers take the microphone for Google Meet, Teams on the web and the like.
    "com.google.Chrome": "Chrome",
    "com.brave.Browser": "Brave",
    "com.microsoft.edgemac": "Edge",
    "com.apple.Safari": "Safari",
    "org.mozilla.firefox": "Firefox",
    "company.thebrowser.Browser": "Arc",
}


def call_app(bundle_id: str) -> str | None:
    """The name of the call app this process belongs to, or None."""
    for start, name in CALL_APPS.items():
        if bundle_id == start or bundle_id.startswith(start + "."):
            return name
    return None


class CallPrompt:
    """Decides when to ask: once per call, when a call app starts using the microphone."""

    def __init__(self) -> None:
        self._asked: set[str] = set()

    def seen(self, bundle_ids: list[str]) -> str | None:
        """The app to ask about now, if a call newly started in one."""
        calls = {name for name in map(call_app, bundle_ids) if name}
        self._asked &= calls  # a call that ended may be asked about again next time
        new = sorted(calls - self._asked)
        self._asked |= calls
        return new[0] if new else None


class Watcher:
    """Runs the helper's watch mode and hands its reports on, from a reading thread."""

    def __init__(
        self,
        helper: Path,
        hotkey: str,
        on_microphone: Callable[[list[str]], None],
        on_hotkey: Callable[[], None],
    ) -> None:
        self.hotkey = hotkey
        self._on_microphone = on_microphone
        self._on_hotkey = on_hotkey
        self._process: subprocess.Popen[str] | None = None
        if not helper.exists():
            return
        self._process = subprocess.Popen(
            [str(helper), "--watch", "--hotkey", hotkey],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        assert self._process and self._process.stdout
        for line in self._process.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get("event") == "microphone":
                self._on_microphone(list(event.get("apps", [])))
            elif event.get("event") == "hotkey":
                self._on_hotkey()

    def stop(self) -> None:
        if self._process and self._process.poll() is None:
            self._process.terminate()
