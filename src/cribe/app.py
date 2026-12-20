"""The menu bar app: a thin layer over Session."""

import subprocess
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import rumps

from cribe.calendar_event import current_event
from cribe.config import ConfigError, load_config
from cribe.control import CONTROL_SOCKET, ControlServer
from cribe.pipeline import process
from cribe.recorder import start_recording
from cribe.recordings import (
    LeftOver,
    kept_recording,
    note_title,
    recent_level,
    unfinished_recordings,
)
from cribe.session import Limits, Session, State
from cribe.setup_check import PRIVACY_PANES
from cribe.speakers import make_speaker_model
from cribe.transcriber import WhisperCpp
from cribe.voices import open_library
from cribe.watcher import CallPrompt, Watcher

CONSENT_QUESTION = "Have all participants agreed to being recorded?"

_IDLE_TITLE = "Cribe"
_START, _STOP = "Start recording", "Stop recording"


def _notify(message: str) -> None:
    script = f'display notification "{message}" with title "Cribe"'
    subprocess.run(["osascript", "-e", script], capture_output=True)


def _ask_consent(title: str = "", call: str = "") -> str | None:
    """None for Cancel; for Yes the meeting's title, "" if none was typed.

    `title` is offered (from the calendar); `call` names the app a call started in.
    """
    window = rumps.Window(
        title=f"A call started in {call}. {CONSENT_QUESTION}" if call else CONSENT_QUESTION,
        message="Meeting title (optional): it names the transcript.",
        default_text=title,
        ok="Yes",
        cancel="Not now" if call else "Cancel",
        dimensions=(300, 24),
    )
    response = window.run()
    return str(response.text) if response.clicked == 1 else None


def own_command() -> list[str]:
    """How to start Cribe again as a new process: as Cribe.app, or as the command."""
    if getattr(sys, "frozen", None) == "macosx_app":  # running inside Cribe.app
        from Foundation import NSBundle

        return [str(NSBundle.mainBundle().executablePath())]
    return [sys.executable, "-m", "cribe.cli"]


def _on_reopen(show: Callable[[], None]) -> None:
    """Call `show` when macOS asks the running app to open again."""
    import objc
    from rumps import rumps as internals

    def applicationShouldHandleReopen_hasVisibleWindows_(  # noqa: N802 (a Cocoa name)
        self: object, application: object, has_visible_windows: bool
    ) -> bool:
        show()
        return True

    objc.classAddMethods(internals.NSApp, [applicationShouldHandleReopen_hasVisibleWindows_])


class Settings:
    """The config as it is now. Saving in the window makes the app read it again."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.config = load_config(path)

    def reload(self) -> None:
        try:
            self.config = load_config(self.path)
        except ConfigError:
            pass  # the window checks before it saves; a hand-edited file may still be broken


def make_session(settings: Settings) -> Session:
    def run_pipeline(folder: Path, on_progress: Callable[[str], None]) -> Path:
        config = settings.config
        transcriber = WhisperCpp(
            model_path=config.model_path,
            cli=config.whisper_cli,
            language=config.language,
            vad_model_path=config.vad_model_path,
        )
        return process(
            folder,
            config,
            transcriber,
            make_speaker_model(config),
            open_library(config),
            on_progress=on_progress,
        )

    def limits() -> Limits:
        config = settings.config
        return Limits(config.silence_stop_minutes * 60, config.max_recording_hours * 3600)

    return Session(
        start=lambda on_waiting, on_abortable: start_recording(
            settings.config, on_waiting=on_waiting, on_abortable=on_abortable
        ),
        process=run_pipeline,
        limits=limits,
        level=recent_level,
        note_title=note_title,
    )


class CribeApp(rumps.App):  # type: ignore[misc]
    def __init__(self, session: Session, settings: Settings) -> None:
        super().__init__(_IDLE_TITLE, quit_button=None)
        self.session = session
        self.settings = settings
        self.window: subprocess.Popen[bytes] | None = None
        # The window controls the recording through this.
        self.control = ControlServer(
            CONTROL_SOCKET,
            session,
            lambda: unfinished_recordings(settings.config),
            reload=settings.reload,
            kept_recording=lambda name: (
                kept_recording(settings.config, settings.config.output_dir / name)
                if name and Path(name).name == name
                else None
            ),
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
        # Opening Cribe shows its window, at the first start and whenever the app is
        # opened again while it runs (Spotlight, Launchpad, a second double click).
        _on_reopen(lambda: self.on_open_window(None))
        self.on_open_window(None)
        # Calls and the hotkey are noticed on the watcher's thread and acted on in refresh.
        self.calls = CallPrompt()
        self.call_to_ask: str | None = None
        self.hotkey_pressed = False
        self.watcher = self._watch()

    def _watch(self) -> Watcher:
        config = self.settings.config
        return Watcher(config.capture_helper, config.hotkey, self._on_microphone, self._on_hotkey)

    def _on_microphone(self, apps: list[str]) -> None:
        call = self.calls.seen(apps)
        if call and self.settings.config.ask_on_calls and self.session.state is State.IDLE:
            self.call_to_ask = call

    def _on_hotkey(self) -> None:
        self.hotkey_pressed = True

    def on_toggle(self, _: object) -> None:
        if self.session.state in (State.RECORDING, State.STARTING):
            self.session.stop()  # while starting, this cancels the start
        else:
            self._start()
        self.refresh(None)

    def _start(self, call: str = "") -> None:
        """Ask for consent, offering the calendar's title, and start recording on Yes."""
        event = current_event(self.settings.config)
        title = ""

        def consent() -> bool:
            nonlocal title
            answer = _ask_consent(event.title if event else "", call)
            title = answer or ""
            return answer is not None

        if self.session.start(consent):
            self.session.set_title(title)

    def on_open_last(self, _: object) -> None:
        if self.session.last_transcript:
            subprocess.run(["open", str(self.session.last_transcript)])

    def on_open_window(self, _: object) -> None:
        """The window is its own process: closing it never touches a recording."""
        # A window that is open already may be buried under others. It holds nothing
        # worth keeping, so it is replaced by a new one, which opens in front.
        if self.window and self.window.poll() is None:
            self.window.terminate()
        self.window = subprocess.Popen(
            [*own_command(), "--config", str(self.settings.path), "window"]
        )

    def on_retry(self, _: object) -> None:
        if self.left_over:
            self.session.process_existing(self.left_over[0].folder)
            self.refresh(None)

    def on_quit(self, _: object) -> None:
        self.watcher.stop()
        self.session.shutdown()
        self.control.close()
        if self.window and self.window.poll() is None:
            self.window.terminate()
        rumps.quit_application()

    def refresh(self, _: object) -> None:
        """Bring title and menu in line with the session; runs every second."""
        session = self.session
        if self.hotkey_pressed:
            self.hotkey_pressed = False
            self.on_toggle(None)
        call, self.call_to_ask = self.call_to_ask, None
        if call and session.state is State.IDLE:
            self._start(call)
        if self.watcher.hotkey != self.settings.config.hotkey:  # changed in Settings
            self.watcher.stop()
            self.watcher = self._watch()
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

        titles = {State.RECORDING: _STOP, State.STARTING: "Cancel"}
        self.toggle.title = titles.get(state, _START)
        can_toggle = state is not State.PROCESSING
        self.toggle.set_callback(self.on_toggle if can_toggle else None)
        self.open_last.set_callback(self.on_open_last if session.last_transcript else None)

        # Recordings a crash or a failed transcription left behind.
        self.left_over = unfinished_recordings(self.settings.config) if state is State.IDLE else []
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

        notice = session.take_notice()
        if notice:
            _notify(notice)
        finished = session.take_finished()
        if finished:
            _notify(f"Transcript written: {finished.name}")
        error = session.take_error()
        if error and session.missing_permission:
            answer = rumps.alert(
                title="Cribe", message=error, ok="Open System Settings", cancel="OK"
            )
            if answer == 1:
                subprocess.run(["open", PRIVACY_PANES[session.missing_permission]], check=False)
        elif error:
            rumps.alert(title="Cribe", message=error, ok="OK")


def run(config_path: Path) -> None:
    settings = Settings(config_path)
    CribeApp(make_session(settings), settings).run()
