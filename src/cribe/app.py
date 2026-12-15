"""The menu bar app: a thin layer over Session."""

import subprocess
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import rumps

from cribe.config import Config
from cribe.pipeline import process
from cribe.recorder import start_recording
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
    def __init__(self, session: Session) -> None:
        super().__init__(_IDLE_TITLE, quit_button=None)
        self.session = session
        self.toggle = rumps.MenuItem(_START, callback=self.on_toggle)
        self.status = rumps.MenuItem("Ready")
        self.open_last = rumps.MenuItem("Open last transcript")
        self.menu = [
            self.toggle,
            self.status,
            None,
            self.open_last,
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

    def on_quit(self, _: object) -> None:
        self.session.shutdown()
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

        finished = session.take_finished()
        if finished:
            _notify(f"Transcript written: {finished.name}")
        error = session.take_error()
        if error:
            rumps.alert(title="Cribe", message=error, ok="OK")


def run(config: Config) -> None:
    CribeApp(make_session(config)).run()
