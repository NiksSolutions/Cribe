import threading
from pathlib import Path

import pytest

from cribe.recorder import CaptureError
from cribe.session import Session, State


class FakeRecording:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.stopped = False

    def stop(self) -> Path:
        self.stopped = True
        return self.folder


class Fakes:
    """A capture that starts at once and a pipeline that waits until released."""

    def __init__(self, tmp_path: Path) -> None:
        self.folder = tmp_path / "recording"
        self.recordings: list[FakeRecording] = []
        self.start_error: CaptureError | None = None
        self.process_error: Exception | None = None
        self.release = threading.Event()
        self.release.set()
        self.processed: list[Path] = []

    def start(self, on_waiting, on_abortable) -> FakeRecording:
        if self.start_error:
            raise self.start_error
        self.recordings.append(FakeRecording(self.folder))
        return self.recordings[-1]

    def process(self, folder: Path, on_progress) -> Path:
        on_progress("Transcribing your track")
        self.release.wait(5)
        if self.process_error:
            raise self.process_error
        self.processed.append(folder)
        return folder / "transcript.md"


@pytest.fixture
def fakes(tmp_path: Path) -> Fakes:
    return Fakes(tmp_path)


@pytest.fixture
def session(fakes: Fakes) -> Session:
    return Session(start=fakes.start, process=fakes.process, watch_every=0)


def yes() -> bool:
    return True


def no() -> bool:
    return False


def test_start_asks_for_consent_every_time(session: Session, fakes: Fakes) -> None:
    asked = []

    def consent() -> bool:
        asked.append(session.state)
        return True

    for _ in range(2):
        session.start(consent)
        session.wait()
        session.stop()
        session.wait()
    assert len(asked) == 2 and len(fakes.recordings) == 2


def test_cancel_records_nothing(session: Session, fakes: Fakes) -> None:
    assert session.start(no) is False
    session.wait()
    assert session.state is State.IDLE and fakes.recordings == []


def test_yes_starts_recording(session: Session, fakes: Fakes) -> None:
    assert session.start(yes) is True
    session.wait()
    assert session.state is State.RECORDING
    assert session.recording_since is not None


def test_stop_processes_and_returns_to_idle_with_the_transcript(
    session: Session, fakes: Fakes
) -> None:
    session.start(yes)
    session.wait()
    fakes.release.clear()
    session.stop()
    assert session.state is State.PROCESSING
    assert fakes.recordings[0].stopped
    fakes.release.set()
    session.wait()
    assert session.state is State.IDLE
    assert session.last_transcript == fakes.folder / "transcript.md"
    assert session.take_finished() == fakes.folder / "transcript.md"
    assert session.take_finished() is None  # reported once


def test_progress_is_visible_while_processing(session: Session, fakes: Fakes) -> None:
    session.start(yes)
    session.wait()
    fakes.release.clear()
    session.stop()
    for _ in range(100):
        if session.progress:
            break
        threading.Event().wait(0.01)
    assert session.progress == "Transcribing your track"
    fakes.release.set()
    session.wait()
    assert session.progress == ""


def test_start_and_stop_are_ignored_in_the_wrong_state(session: Session, fakes: Fakes) -> None:
    session.stop()  # nothing to stop
    assert session.state is State.IDLE
    session.start(yes)
    session.wait()
    assert session.start(yes) is False  # already recording
    fakes.release.clear()
    session.stop()
    assert session.start(yes) is False  # still processing
    fakes.release.set()
    session.wait()
    assert len(fakes.recordings) == 1


def test_failed_start_goes_back_to_idle_with_the_error(session: Session, fakes: Fakes) -> None:
    fakes.start_error = CaptureError("microphone permission is missing", "microphone")
    session.start(yes)
    session.wait()
    assert session.state is State.IDLE
    error = session.take_error()
    assert error is not None and "microphone permission" in error
    assert session.take_error() is None


def test_failed_processing_goes_back_to_idle_with_the_error(session: Session, fakes: Fakes) -> None:
    fakes.process_error = RuntimeError("whisper model not found")
    session.start(yes)
    session.wait()
    session.stop()
    session.wait()
    assert session.state is State.IDLE
    assert "whisper model not found" in (session.take_error() or "")
    assert session.take_finished() is None
    assert session.start(yes) is True  # Start is available again


def test_shutdown_stops_a_running_capture(session: Session, fakes: Fakes) -> None:
    session.start(yes)
    session.wait()
    session.shutdown()
    assert fakes.recordings[0].stopped
    assert fakes.processed == []


# --- a recording that ends without Stop


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class Watched:
    """A session with a clock and a level meter under the test's control."""

    def __init__(self, fakes: Fakes, silence: float = 900, longest: float = 4 * 3600) -> None:
        from cribe.session import Limits

        self.clock = Clock()
        self.level = -30.0  # somebody is talking
        self.limits = Limits(silence, longest)
        self.session = Session(
            start=fakes.start,
            process=fakes.process,
            limits=lambda: self.limits,
            level=lambda folder: self.level,
            clock=self.clock,
            watch_every=0,
        )
        self.session.start(yes)
        self.session.wait()

    def after(self, seconds: float) -> None:
        self.clock.now += seconds
        self.session.check()
        self.session.wait()


def test_a_capture_that_died_is_noticed_and_what_was_recorded_is_transcribed(
    session: Session, fakes: Fakes
) -> None:
    session.start(yes)
    session.wait()
    session.check()
    assert session.state is State.RECORDING  # alive: nothing happens

    fakes.recordings[0].running = False  # type: ignore[attr-defined]
    fakes.recordings[0].failure = "capture stopped: the display went away"  # type: ignore[attr-defined]
    session.check()
    session.wait()
    assert session.state is State.IDLE
    assert fakes.processed == [fakes.folder]
    assert session.take_finished() == fakes.folder / "transcript.md"
    error = session.take_error() or ""
    assert "ended by itself" in error and "the display went away" in error
    assert session.last_error == error  # stays for the window


def test_fifteen_minutes_of_silence_stop_the_recording(fakes: Fakes) -> None:
    watched = Watched(fakes)
    watched.after(600)
    watched.level = -80.0  # everyone has left
    watched.after(1)
    watched.after(890)
    assert watched.session.state is State.RECORDING  # 14:51 of silence so far
    watched.after(10)
    assert watched.session.state is State.IDLE and fakes.processed == [fakes.folder]
    assert watched.session.take_notice() == (
        "Cribe stopped the recording: nothing was said for 15 minutes."
    )
    assert watched.session.notice is not None and watched.session.take_notice() is None


def test_a_pause_shorter_than_the_limit_does_not_stop_it(fakes: Fakes) -> None:
    watched = Watched(fakes)
    watched.level = -80.0
    watched.after(800)
    watched.level = -25.0  # talking again
    watched.after(5)
    watched.level = -80.0
    watched.after(800)
    assert watched.session.state is State.RECORDING


def test_the_longest_length_stops_a_recording_whatever_is_said(fakes: Fakes) -> None:
    watched = Watched(fakes)
    watched.after(4 * 3600 - 1)
    assert watched.session.state is State.RECORDING
    watched.after(1)
    assert watched.session.state is State.IDLE
    assert watched.session.take_notice() == "Cribe stopped the recording after 4 hours."


def test_limits_of_zero_switch_the_automatic_stop_off(fakes: Fakes) -> None:
    watched = Watched(fakes, silence=0, longest=0)
    watched.level = -80.0
    watched.after(10 * 3600)
    assert watched.session.state is State.RECORDING


def test_changed_limits_count_for_a_running_recording(fakes: Fakes) -> None:
    from cribe.session import Limits

    watched = Watched(fakes)
    watched.limits = Limits(900, 60)
    watched.after(61)
    assert watched.session.take_notice() == "Cribe stopped the recording after 0.0166667 hours."


def test_the_watcher_thread_notices_a_dead_capture_by_itself(fakes: Fakes) -> None:
    session = Session(start=fakes.start, process=fakes.process, watch_every=0.01)
    session.start(yes)
    session.wait()
    fakes.recordings[0].running = False  # type: ignore[attr-defined]
    for _ in range(200):
        if fakes.processed:
            break
        threading.Event().wait(0.01)
    assert fakes.processed == [fakes.folder]


# --- a start that hangs


def test_a_hanging_start_can_be_cancelled(fakes: Fakes) -> None:
    gave_up = threading.Event()

    def hangs(on_waiting, on_abortable) -> FakeRecording:
        on_waiting("microphone permission")
        on_abortable(gave_up.set)
        gave_up.wait(5)
        raise CaptureError("capture helper exited with code -9")

    session = Session(start=hangs, process=fakes.process, watch_every=0)
    session.start(yes)
    for _ in range(100):
        if session.progress:
            break
        threading.Event().wait(0.01)
    assert session.state is State.STARTING
    assert session.progress == "Waiting for microphone permission"

    session.stop()  # Cancel
    session.wait()
    assert session.state is State.IDLE and session.progress == ""
    assert session.take_error() is None  # cancelling is not a failure
    assert fakes.processed == []
    assert session.start(yes) is True
