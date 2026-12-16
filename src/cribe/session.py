"""The life of a recording as the user sees it: idle, recording, processing.

No user interface here. The menu bar app calls `start` and `stop` and looks at
the state from a timer; slow work runs on a background thread.
"""

import threading
from collections.abc import Callable
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Protocol


class State(Enum):
    IDLE = "idle"
    STARTING = "starting"  # consent given, waiting for the capture (or a permission)
    RECORDING = "recording"
    PROCESSING = "processing"


class _Recording(Protocol):
    def stop(self) -> Path: ...


Progress = Callable[[str], None]


class Session:
    def __init__(
        self,
        start: Callable[[Progress], _Recording],
        process: Callable[[Path, Progress], Path],
    ) -> None:
        self._start = start
        self._process = process
        self._lock = threading.Lock()
        self._worker: threading.Thread | None = None
        self._recording: _Recording | None = None
        self._error: str | None = None
        self._finished: Path | None = None
        self.state = State.IDLE
        self.progress = ""  # what Cribe is doing or waiting for, for the menu
        self.recording_since: datetime | None = None
        self.last_transcript: Path | None = None
        self.last_error: str | None = None  # stays until the next start, for the window

    def start(self, consent: Callable[[], bool]) -> bool:
        """Ask for consent and start recording. False if nothing was started."""
        with self._lock:
            if self.state is not State.IDLE:
                return False
            self.state = State.STARTING
        if not consent():
            self.state = State.IDLE
            return False
        self.last_error = None
        self._run(self._begin)
        return True

    def _begin(self) -> None:
        try:
            self._recording = self._start(self._waiting)
        except Exception as error:
            self._fail(str(error))
            return
        self.progress = ""
        self.recording_since = datetime.now()
        self.state = State.RECORDING

    def _waiting(self, reason: str) -> None:
        self.progress = f"Waiting for {reason}"

    def stop(self) -> None:
        """Stop recording and write the transcript in the background."""
        with self._lock:
            if self.state is not State.RECORDING or self._recording is None:
                return
            self.state = State.PROCESSING
        recording, self._recording = self._recording, None
        self.recording_since = None
        self.progress = "Stopping"
        self._run(lambda: self._finish(recording))

    def process_existing(self, folder: Path) -> bool:
        """Write the transcript of a recording left over from a crash or a failure."""
        with self._lock:
            if self.state is not State.IDLE:
                return False
            self.state = State.PROCESSING
        self.last_error = None

        class Stopped:
            def stop(self) -> Path:
                return folder

        self._run(lambda: self._finish(Stopped()))
        return True

    def _finish(self, recording: _Recording) -> None:
        try:
            folder = recording.stop()
            path = self._process(folder, self._progress)
        except Exception as error:
            self._fail(str(error))
            return
        self.progress = ""
        self.last_transcript = self._finished = path
        self.state = State.IDLE

    def _progress(self, step: str) -> None:
        self.progress = step

    def _fail(self, message: str) -> None:
        self._error = self.last_error = message
        self.progress = ""
        self.state = State.IDLE

    def _run(self, work: Callable[[], None]) -> None:
        self._worker = threading.Thread(target=work, daemon=True)
        self._worker.start()

    def wait(self) -> None:
        """Block until the background work is done."""
        if self._worker:
            self._worker.join()

    def take_error(self) -> str | None:
        """The last failure, once."""
        error, self._error = self._error, None
        return error

    def take_finished(self) -> Path | None:
        """The transcript that was just written, once."""
        finished, self._finished = self._finished, None
        return finished

    def shutdown(self) -> None:
        """Stop a running capture so its files are closed; nothing is processed."""
        recording, self._recording = self._recording, None
        if recording:
            recording.stop()
