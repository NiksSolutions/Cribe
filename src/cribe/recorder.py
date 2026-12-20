"""Starts and stops the capture helper; one folder per recording."""

import json
import shutil
import signal
import subprocess
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from cribe.calendar_event import current_event
from cribe.config import Config
from cribe.recordings import SESSION_FILE

# Exit codes of cribe-capture that mean a permission is missing.
# The names are those of the System Settings pages (`setup_check.PRIVACY_PANES`).
_PERMISSIONS = {3: "screen", 4: "microphone"}
_STOP_TIMEOUT = 10.0  # seconds the helper gets to close its files


class CaptureError(Exception):
    def __init__(self, message: str, missing_permission: str | None = None) -> None:
        super().__init__(message)
        self.missing_permission = missing_permission


class Recording:
    """A capture in progress."""

    def __init__(self, folder: Path, helper: subprocess.Popen[str], microphone: str = "") -> None:
        self.folder = folder
        self.microphone = microphone  # the name of the one that is recorded
        self._helper = helper
        self._stopped = False

    @property
    def failure(self) -> str:
        """Why the helper ended, if it ended without being told to."""
        if self.running or self._stopped or not self._helper.stderr:
            return ""
        said = self._helper.stderr.read().strip().removeprefix("cribe-capture: ")
        return said or f"the capture helper exited with code {self._helper.returncode}"

    @property
    def running(self) -> bool:
        return self._helper.poll() is None

    def wait(self, timeout: float | None = None) -> None:
        """Block until the helper ends by itself (or the timeout passes)."""
        try:
            self._helper.wait(timeout)
        except subprocess.TimeoutExpired:
            pass

    def stop(self) -> Path:
        """End the capture and return the recording folder."""
        if self.running:
            self._stopped = True
            self._helper.send_signal(signal.SIGINT)
            try:
                self._helper.wait(_STOP_TIMEOUT)
            except subprocess.TimeoutExpired:
                self._helper.kill()
                self._helper.wait()
        return self.folder


def start_recording(
    config: Config,
    now: Callable[[], datetime] = datetime.now,
    on_waiting: Callable[[str], None] = lambda reason: None,
    on_abortable: Callable[[Callable[[], None]], None] = lambda abort: None,
) -> Recording:
    """Start capturing; returns once audio is being recorded.

    `on_waiting` is told what the helper waits for, such as a permission the
    user is being asked for. `on_abortable` is handed a function that gives up
    the start; the call then ends with a CaptureError.
    """
    helper = config.capture_helper
    if not helper.exists():
        raise CaptureError(f"capture helper not found at {helper}; build it with capture/build.sh")

    folder = _new_folder(config.recordings_dir, now())
    process = subprocess.Popen(
        [str(helper), "--out", str(folder), "--microphone", config.microphone],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert process.stdout and process.stderr
    on_abortable(process.kill)
    microphone = ""
    for line in process.stdout:
        event = json.loads(line)
        if event["event"] == "waiting":
            on_waiting(event["for"])
        elif event["event"] == "started":
            microphone = event.get("microphone", "")
            break
    else:
        # The helper ended without ever recording.
        code = process.wait()
        message = process.stderr.read().strip().removeprefix("cribe-capture: ")
        shutil.rmtree(folder)
        raise CaptureError(
            message or f"capture helper exited with code {code}", _PERMISSIONS.get(code)
        )

    # The start is noted now, not before: a permission question can take minutes.
    start = now().isoformat(timespec="seconds")
    session: dict[str, object] = {"start": start, "microphone": microphone}
    event = current_event(config)
    if event and event.invited:
        session["invited"] = event.invited  # for the transcript, and names to choose from
    (folder / SESSION_FILE).write_text(json.dumps(session, ensure_ascii=False), encoding="utf-8")
    return Recording(folder, process, microphone)


def _new_folder(root: Path, started: datetime) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    name = f"{started:%Y-%m-%d %H%M%S}"
    folder, number = root / name, 1
    while True:
        try:
            folder.mkdir()
            return folder
        except FileExistsError:
            number += 1
            folder = root / f"{name} ({number})"
