"""Lets the window control the recording that the menu bar app owns.

A Unix socket in Cribe's support folder, open to the user only. One JSON object
per line in, one out. Commands: status, start, title, stop, retry, process, reload.
"""

import json
import socket
import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from cribe.recordings import LeftOver
from cribe.session import Session

# Not a setting: the window must find the app whatever the settings say.
CONTROL_SOCKET = Path.home() / "Library" / "Application Support" / "Cribe" / "control.sock"


class ControlServer:
    def __init__(
        self,
        path: Path,
        session: Session,
        left_over: Callable[[], list[LeftOver]],
        reload: Callable[[], None] = lambda: None,
        kept_recording: Callable[[str], Path | None] = lambda transcript: None,
    ):
        self._path = path
        self._session = session
        self._left_over = left_over
        self._reload = reload
        self._kept_recording = kept_recording
        self._reload_wanted = False
        self._socket: socket.socket | None = None

    def start(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.unlink(missing_ok=True)  # left behind by a killed app
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(str(self._path))
        self._path.chmod(0o600)
        server.listen()
        self._socket = server
        threading.Thread(target=self._serve, args=(server,), daemon=True).start()

    def close(self) -> None:
        if self._socket:
            self._socket.close()
            self._socket = None
            self._path.unlink(missing_ok=True)

    def _serve(self, server: socket.socket) -> None:
        while True:
            try:
                connection, _ = server.accept()
            except OSError:
                return  # closed
            with connection:
                try:
                    request = json.loads(connection.makefile("r", encoding="utf-8").readline())
                    reply = self.handle(
                        request.get("command", ""),
                        str(request.get("title", "")),
                        str(request.get("transcript", "")),
                    )
                except (ValueError, OSError):
                    reply = {"error": "bad request"}
                try:
                    connection.sendall((json.dumps(reply) + "\n").encode())
                except OSError:
                    pass

    def handle(self, command: str, title: str = "", transcript: str = "") -> dict[str, Any]:
        session = self._session
        if command == "start":
            # The window asked the consent question before it sent this.
            if session.start(lambda: True):
                session.set_title(title)
        elif command == "title":
            session.set_title(title)
        elif command == "stop":
            session.stop()
        elif command == "retry":
            left = self._left_over()
            if left:
                session.process_existing(left[0].folder)
        elif command == "process":
            # Again, from the audio that was kept: the transcript file name says which.
            folder = self._kept_recording(transcript)
            if folder is None:
                return {**self.status(), "error": f"no audio is kept for '{transcript}'"}
            session.process_existing(folder)
        elif command == "reload":
            self._reload_wanted = True
        elif command != "status":
            return {"error": f"unknown command '{command}'"}
        return self.status()

    def status(self) -> dict[str, Any]:
        session = self._session
        state = session.state
        since = session.recording_since
        idle = state.value == "idle"
        if idle and self._reload_wanted:
            # New settings never reach a recording that is under way.
            self._reload_wanted = False
            self._reload()
        return {
            "error": session.last_error,
            "missing_permission": session.missing_permission if session.last_error else None,
            "notice": session.notice,
            "settings_pending": self._reload_wanted,
            "state": state.value,
            "seconds": int((datetime.now() - since).total_seconds()) if since else 0,
            "progress": session.progress,
            "microphone": session.microphone if state.value == "recording" else "",
            "title": session.title,
            "left_over": [left.label for left in self._left_over()] if idle else [],
            "last_transcript": session.last_transcript.name if session.last_transcript else None,
        }


def send(
    path: Path, command: str, fields: dict[str, str] | None = None, timeout: float = 2.0
) -> dict[str, Any] | None:
    """Ask the menu bar app; None when it is not running."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(timeout)
            client.connect(str(path))
            client.sendall((json.dumps({"command": command, **(fields or {})}) + "\n").encode())
            reply: dict[str, Any] = json.loads(client.makefile("r", encoding="utf-8").readline())
            return reply
    except (OSError, ValueError):
        return None
