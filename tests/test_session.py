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

    def start(self, on_waiting) -> FakeRecording:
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
    return Session(start=fakes.start, process=fakes.process)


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
