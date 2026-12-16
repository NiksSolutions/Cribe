"""The menu bar app: a thin layer over Session."""

import subprocess
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import rumps

from cribe.config import Config
from cribe.control import ControlServer, socket_path
from cribe.pipeline import process
from cribe.recorder import start_recording
from cribe.recordings import LeftOver, unfinished_recordings
from cribe.session import Session, State
from cribe.speakers import make_speaker_model
from cribe.transcriber import WhisperCpp
from cribe.voices import open_library

CONSENT_QUESTION = "Have all participants agreed to being recorded?"

_IDLE_TITLE = "Cribe"
_START, _STOP = "Start recording", "Stop recording"


def _notify(message: str) -> None:
    script = f'display notification "{message}" with title "Cribe"'
    subprocess.run(["osascript", "-e", script], capture_output=True)


def _ask_consent() -> bool:
    return bool(
        rumps.alert(title="Cribe", message=CONSENT_QUESTION, ok="Yes", cancel="Cancel") == 1
    )


def make_session(config: Config) -> Session:
    transcriber = WhisperCpp(
        model_path=config.model_path,
        cli=config.whisper_cli,
        language=config.language,
        vad_model_path=config.vad_model_path,
    )

    def run_pipeline(folder: Path, on_progress: Callable[[str], None]) -> Path:
        return process(
            folder,
            config,
            transcriber,
            make_speaker_model(config),
            open_library(config),
            on_progress=on_progress,
        )

    return Session(
        start=lambda on_waiting: start_recording(config, on_waiting=on_waiting),
        process=run_pipeline,
    )


class CribeApp(rumps.App):  # type: ignore[misc]
    def __init__(self, session: Session, config: Config, config_path: Path) -> None:
        super().__init__(_IDLE_TITLE, quit_button=None)
        self.session = session
        self.config = config
        self.config_path = config_path
        self.window: subprocess.Popen[bytes] | None = None
        # The window controls the recording through this.
        self.control = ControlServer(
            socket_path(config), session, lambda: unfinished_recordings(config)
        )
        self.control.start()
        self.left_over: list[LeftOver] = []
        self.asked_about_left_over = False
        self.retry = rumps.MenuItem("No unfinished recordings")
        self.toggle = rumps.MenuItem(_START, callback=self.on_toggle)
        self.status = rumps.MenuItem("Ready")
        self.open_last = rumps.MenuItem("Open last transcript")
        self.menu = [
            self.toggle,
            self.status,
            None,
            rumps.MenuItem("Open Cribe", callback=self.on_open_window),
            self.open_last,
            self.retry,
            None,
            rumps.MenuItem("Quit Cribe", callback=self.on_quit),
        ]
        self.timer = rumps.Timer(self.refresh, 1)
        self.timer.start()

    def on_toggle(self, _: object) -> None:
        if self.session.state is State.RECORDING:
            self.session.stop()
        else:
            self.session.start(_ask_consent)
        self.refresh(None)

    def on_open_last(self, _: object) -> None:
        if self.session.last_transcript:
            subprocess.run(["open", str(self.session.last_transcript)])

    def on_open_window(self, _: object) -> None:
        """The window is its own process: closing it never touches a recording."""
        # A window that is open already may be buried under others. It holds nothing
        # worth keeping, so it is replaced by a new one, which opens in front.
        if self.window and self.window.poll() is None:
            self.window.terminate()
        command = [sys.executable, "-m", "cribe.cli", "--config", str(self.config_path), "window"]
        self.window = subprocess.Popen(command)

    def on_retry(self, _: object) -> None:
        if self.left_over:
            self.session.process_existing(self.left_over[0].folder)
            self.refresh(None)

    def on_quit(self, _: object) -> None:
        self.session.shutdown()
        self.control.close()
        if self.window and self.window.poll() is None:
            self.window.terminate()
        rumps.quit_application()

    def refresh(self, _: object) -> None:
        """Bring title and menu in line with the session; runs every second."""
        session = self.session
        state = session.state
        if state is State.RECORDING and session.recording_since:
            seconds = int((datetime.now() - session.recording_since).total_seconds())
            self.title = f"🔴 {seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"
            self.status.title = "Recording"
        elif state is State.PROCESSING:
            self.title = "Cribe ⏳"
            self.status.title = (
                f"Processing: {session.progress}" if session.progress else "Processing"
            )
        elif state is State.STARTING:
            self.title = "Cribe …"
            self.status.title = session.progress or "Starting"
        else:
            self.title = _IDLE_TITLE
            self.status.title = "Ready"

        self.toggle.title = _STOP if state is State.RECORDING else _START
        can_toggle = state in (State.IDLE, State.RECORDING)
        self.toggle.set_callback(self.on_toggle if can_toggle else None)
        self.open_last.set_callback(self.on_open_last if session.last_transcript else None)

        # Recordings a crash or a failed transcription left behind.
        self.left_over = unfinished_recordings(self.config) if state is State.IDLE else []
        if self.left_over:
            self.retry.title = f"Process: {self.left_over[0].label}"
            self.retry.set_callback(self.on_retry)
        else:
            self.retry.title = "No unfinished recordings"
            self.retry.set_callback(None)
        if not self.asked_about_left_over:
            self.asked_about_left_over = True  # asked at launch only; the menu item stays
            if self.left_over:
                question = f"{self.left_over[0].label} - process it?"
                if rumps.alert(title="Cribe", message=question, ok="Process", cancel="Later") == 1:
                    self.on_retry(None)

        finished = session.take_finished()
        if finished:
            _notify(f"Transcript written: {finished.name}")
        error = session.take_error()
        if error:
            rumps.alert(title="Cribe", message=error, ok="OK")


def run(config: Config, config_path: Path) -> None:
    CribeApp(make_session(config), config, config_path).run()
