"""The life of a recording as the user sees it: idle, recording, processing.

No user interface here. The menu bar app calls `start` and `stop` and looks at
the state from a timer; slow work runs on a background thread. While a
recording runs, the session watches it: a capture that died, a long silence
and the longest allowed length all end the recording and start processing.
"""

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Protocol

# Loudness (dBFS, RMS over the last seconds) below which a track counts as silent.
# A guess until it is checked against real meetings: speech sits around -35 to -20.
SILENCE_DBFS = -45.0


class State(Enum):
    IDLE = "idle"
    STARTING = "starting"  # consent given, waiting for the capture (or a permission)
    RECORDING = "recording"
    PROCESSING = "processing"


@dataclass(frozen=True)
class Limits:
    silence_seconds: float = 0  # stop after this long without sound; 0: never
    max_seconds: float = 0  # stop after this long whatever happens; 0: never


class _Recording(Protocol):
    def stop(self) -> Path: ...


Progress = Callable[[str], None]
Abort = Callable[[], None]


def _amount(seconds: float, unit_seconds: int, unit: str) -> str:
    amount = seconds / unit_seconds
    return f"{amount:g} {unit}{'' if amount == 1 else 's'}"


class Session:
    def __init__(
        self,
        start: Callable[[Progress, Callable[[Abort], None]], _Recording],
        process: Callable[[Path, Progress], Path],
        limits: Callable[[], Limits] = Limits,
        level: Callable[[Path], float] | None = None,
        clock: Callable[[], float] = time.monotonic,
        watch_every: float = 5.0,
        note_title: Callable[[Path, str], None] = lambda folder, title: None,
    ) -> None:
        """`level` tells how loud the newest audio in a recording folder is (dBFS).

        With `watch_every` 0 nothing watches the recording by itself; `check` has
        to be called.
        """
        self._start = start
        self._process = process
        self._limits = limits
        self._level = level
        self._clock = clock
        self._watch_every = watch_every
        self._note_title = note_title
        self._title = ""
        self._lock = threading.Lock()
        self._worker: threading.Thread | None = None
        self._recording: _Recording | None = None
        self._abort: Abort | None = None
        self._cancelled = False
        self._started_at = 0.0
        self._last_sound = 0.0
        self._error: str | None = None
        self._notice: str | None = None
        self._finished: Path | None = None
        self.state = State.IDLE
        self.progress = ""  # what Cribe is doing or waiting for, for the menu
        self.recording_since: datetime | None = None
        self.microphone = ""  # the one being recorded, by name
        self.last_transcript: Path | None = None
        # Both stay until the next start, for the window.
        self.last_error: str | None = None
        # With last_error: the permission it is about ("microphone", "screen"), if any.
        self.missing_permission: str | None = None
        self.notice: str | None = None  # why Cribe stopped a recording by itself

    # --- start

    def start(self, consent: Callable[[], bool]) -> bool:
        """Ask for consent and start recording. False if nothing was started."""
        with self._lock:
            if self.state is not State.IDLE:
                return False
            self.state = State.STARTING
            self._abort = None
            self._cancelled = False
            self._title = ""
            self.missing_permission = None
        if not consent():
            self.state = State.IDLE
            return False
        self.last_error = self.notice = None
        self._run(self._begin)
        return True

    def _begin(self) -> None:
        try:
            recording = self._start(self._waiting, self._abortable)
        except Exception as error:
            if self._cancelled:
                self.progress = ""
                self.state = State.IDLE
            else:
                self.missing_permission = getattr(error, "missing_permission", None)
                self._fail(str(error))
            return
        if self._cancelled:  # cancelled in the moment the capture came up
            recording.stop()
            self.progress = ""
            self.state = State.IDLE
            return
        self.progress = ""
        self.recording_since = datetime.now()
        self.microphone = str(getattr(recording, "microphone", ""))
        self._started_at = self._last_sound = self._clock()
        self._recording = recording
        self.state = State.RECORDING
        if self._watch_every > 0:
            threading.Thread(target=self._watch, args=(recording,), daemon=True).start()

    def set_title(self, title: str) -> None:
        """The title of the meeting being recorded; it names the transcript."""
        if self.state in (State.STARTING, State.RECORDING):
            self._title = " ".join(title.split())

    @property
    def title(self) -> str:
        return self._title if self.state in (State.STARTING, State.RECORDING) else ""

    def _waiting(self, reason: str) -> None:
        self.progress = f"Waiting for {reason}"

    def _abortable(self, abort: Abort) -> None:
        self._abort = abort

    # --- watching a running recording

    def _watch(self, recording: _Recording) -> None:
        while self._recording is recording:
            self.check()
            time.sleep(self._watch_every)

    def check(self) -> None:
        """End the recording if the capture died, went silent or ran too long."""
        recording = self._recording
        if self.state is not State.RECORDING or recording is None:
            return
        if not getattr(recording, "running", True):
            reason = getattr(recording, "failure", "")
            self._end(
                recording,
                error=f"The recording ended by itself at {datetime.now():%H:%M}"
                + (f": {reason}" if reason else "")
                + ". What was recorded until then is being transcribed.",
            )
            return
        limits, now = self._limits(), self._clock()
        if limits.max_seconds and now - self._started_at >= limits.max_seconds:
            length = _amount(limits.max_seconds, 3600, "hour")
            self._end(recording, notice=f"Cribe stopped the recording after {length}.")
            return
        if self._level is None or not limits.silence_seconds:
            return
        if self._level(getattr(recording, "folder", Path())) > SILENCE_DBFS:
            self._last_sound = now
        elif now - self._last_sound >= limits.silence_seconds:
            quiet = _amount(limits.silence_seconds, 60, "minute")
            self._end(
                recording, notice=f"Cribe stopped the recording: nothing was said for {quiet}."
            )

    # --- stop

    def stop(self) -> None:
        """Stop recording and write the transcript in the background.

        While Cribe is still starting (waiting for a permission, say), this
        cancels the start instead.
        """
        if self.state is State.STARTING:
            abort = self._abort
            if abort:
                self._cancelled = True
                abort()
            return
        recording = self._recording
        if recording is not None:
            self._end(recording)

    def _end(
        self, recording: _Recording, notice: str | None = None, error: str | None = None
    ) -> None:
        with self._lock:
            if self.state is not State.RECORDING or self._recording is not recording:
                return
            self.state = State.PROCESSING
            self._recording = None
            title, self._title = self._title, ""
        self.recording_since = None
        self.progress = "Stopping"
        if notice:
            self._notice = self.notice = notice
        if error:
            self._error = self.last_error = error
        self._run(lambda: self._finish(recording, title))

    def process_existing(self, folder: Path) -> bool:
        """Write the transcript of a recording left over from a crash or a failure."""
        with self._lock:
            if self.state is not State.IDLE:
                return False
            self.state = State.PROCESSING
        self.last_error = self.notice = None

        class Stopped:
            def stop(self) -> Path:
                return folder

        self._run(lambda: self._finish(Stopped()))
        return True

    def _finish(self, recording: _Recording, title: str = "") -> None:
        try:
            folder = recording.stop()
            if title:
                self._note_title(folder, title)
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

    # --- for the menu bar: each thing is reported once

    def take_error(self) -> str | None:
        error, self._error = self._error, None
        return error

    def take_notice(self) -> str | None:
        notice, self._notice = self._notice, None
        return notice

    def take_finished(self) -> Path | None:
        finished, self._finished = self._finished, None
        return finished

    def shutdown(self) -> None:
        """Stop a running capture so its files are closed; nothing is processed."""
        recording, self._recording = self._recording, None
        if recording:
            recording.stop()
