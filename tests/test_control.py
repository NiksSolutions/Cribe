import shutil
import stat
import tempfile
import threading
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

import pytest

from cribe.config import Config
from cribe.control import ControlServer, send
from cribe.recorder import CaptureError
from cribe.recordings import LeftOver
from cribe.session import Session
from cribe.window_api import WindowApi


class FakeRecording:
    def stop(self) -> Path:
        return Path("/recordings/now")


class World:
    def __init__(self) -> None:
        self.release = threading.Event()
        self.release.set()
        self.processed: list[Path] = []
        self.left: list[LeftOver] = []
        self.reloads: list[int] = []
        self.fail = False
        self.titles: list[tuple[Path, str]] = []
        self.session = Session(
            start=lambda on_waiting, on_abortable: FakeRecording(),
            process=self.process,
            note_title=lambda folder, title: self.titles.append((folder, title)),
        )

    def process(self, folder: Path, on_progress) -> Path:
        on_progress("Transcribing your track (1 of 3)")
        self.release.wait(5)
        if self.fail:
            raise RuntimeError("whisper model not found at /models/x.bin")
        self.processed.append(folder)
        return Path("/out/2026-12-15 1400.md")


@pytest.fixture
def world() -> World:
    return World()


@pytest.fixture
def api(world: World) -> Iterator[WindowApi]:
    # Unix socket paths are short: pytest's temporary folders are too deep.
    root = Path(tempfile.mkdtemp(prefix="cribe", dir="/tmp"))
    config = Config(recordings_dir=root, user_name="Kim")
    world.reloads = []
    server = ControlServer(
        root / "c.sock", world.session, lambda: world.left, reload=lambda: world.reloads.append(1)
    )
    server.start()
    yield WindowApi(config, root / "config.toml", control_socket=root / "c.sock")
    server.close()
    shutil.rmtree(root)


def test_status_start_stop_from_the_window(api: WindowApi, world: World) -> None:
    assert api.status() == {
        "app_running": True,
        "error": None,
        "missing_permission": None,
        "notice": None,
        "settings_pending": False,
        "state": "idle",
        "seconds": 0,
        "progress": "",
        "microphone": "",
        "title": "",
        "left_over": [],
        "last_transcript": None,
    }
    api.start_recording()
    world.session.wait()
    assert api.status()["state"] == "recording"

    world.release.clear()
    assert api.stop_recording()["state"] == "processing"
    for _ in range(100):
        if api.status()["progress"]:
            break
        threading.Event().wait(0.01)
    assert api.status()["progress"] == "Transcribing your track (1 of 3)"
    world.release.set()
    world.session.wait()
    assert api.status()["last_transcript"] == "2026-12-15 1400.md"


def test_commands_in_the_wrong_state_are_ignored(api: WindowApi, world: World) -> None:
    assert api.stop_recording()["state"] == "idle"
    api.start_recording()
    world.session.wait()
    api.start_recording()
    world.session.wait()
    assert api.status()["state"] == "recording"


def test_left_over_recordings_are_listed_and_processed(api: WindowApi, world: World) -> None:
    world.left = [LeftOver(Path("/recordings/old"), datetime(2026, 12, 15, 14, 0), None)]
    assert api.status()["left_over"] == ["Unfinished recording from 15.12.2026 14:00"]
    api.process_left_over()
    world.session.wait()
    assert world.processed == [Path("/recordings/old")]


def test_the_socket_is_for_the_user_only_and_gone_after_close(world: World) -> None:
    root = Path(tempfile.mkdtemp(prefix="cribe", dir="/tmp"))
    path = root / ".control.sock"
    server = ControlServer(path, world.session, lambda: [])
    server.start()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert send(path, "nonsense") == {"error": "unknown command 'nonsense'"}
    server.close()
    assert not path.exists() and send(path, "status") is None
    shutil.rmtree(root)


def test_a_failure_is_shown_in_the_window_until_the_next_start(
    api: WindowApi, world: World
) -> None:
    world.fail = True
    api.start_recording()
    world.session.wait()
    api.stop_recording()
    world.session.wait()
    assert api.status()["state"] == "idle"
    assert api.status()["error"] == "whisper model not found at /models/x.bin"
    assert api.status()["error"] is not None  # still there: the menu bar's alert took nothing away
    api.start_recording()
    world.session.wait()
    assert api.status()["error"] is None


def test_saved_settings_reach_the_app_at_once_when_idle(api: WindowApi, world: World) -> None:
    result = api.save_settings({"user_name": "Kim Muster"})
    assert result == {"ok": True, "app_running": True, "applied": True}
    assert world.reloads == [1]


def test_saved_settings_wait_for_a_running_recording_to_end(api: WindowApi, world: World) -> None:
    api.start_recording()
    world.session.wait()
    result = api.save_settings({"user_name": "Kim Muster"})
    assert result == {"ok": True, "app_running": True, "applied": False}
    assert world.reloads == [] and api.status()["settings_pending"] is True
    api.stop_recording()
    world.session.wait()
    assert api.status()["settings_pending"] is False and world.reloads == [1]


def test_the_title_given_at_start_or_while_recording_goes_with_the_recording(
    api: WindowApi, world: World
) -> None:
    api.start_recording("Steering  Committee")
    world.session.wait()
    assert api.status()["title"] == "Steering Committee"
    assert api.set_recording_title("Weekly sync")["title"] == "Weekly sync"
    api.stop_recording()
    world.session.wait()
    assert world.titles == [(Path("/recordings/now"), "Weekly sync")]
    assert api.status()["title"] == ""


def test_a_recording_without_a_title_notes_none(api: WindowApi, world: World) -> None:
    assert api.set_recording_title("too early")["title"] == ""  # nothing is being recorded
    api.start_recording()
    world.session.wait()
    api.stop_recording()
    world.session.wait()
    assert world.titles == []


def test_a_missing_permission_is_named_so_the_window_can_open_its_settings(
    api: WindowApi, world: World
) -> None:
    def refuse(on_waiting, on_abortable):
        raise CaptureError("microphone permission is missing", "microphone")

    world.session._start = refuse
    api.start_recording()
    world.session.wait()
    status = api.status()
    assert status["error"] == "microphone permission is missing"
    assert status["missing_permission"] == "microphone"

    world.session._start = lambda on_waiting, on_abortable: FakeRecording()
    api.start_recording()
    world.session.wait()
    assert api.status()["missing_permission"] is None


def test_a_meeting_with_kept_audio_can_be_processed_again(world: World) -> None:
    root = Path(tempfile.mkdtemp(prefix="cribe", dir="/tmp"))
    audio = {"2026-12-15 1400.md": Path("/recordings/kept")}
    server = ControlServer(
        root / "c.sock", world.session, lambda: [], kept_recording=lambda name: audio.get(name)
    )
    server.start()
    api = WindowApi(Config(), root / "config.toml", control_socket=root / "c.sock")
    (root / "out").mkdir()
    api._config = Config(output_dir=root / "out")
    (root / "out" / "2026-12-15 1400.md").write_text("x")
    (root / "out" / "2026-12-14 1400.md").write_text("x")
    api.process_again("2026-12-15 1400.md")
    world.session.wait()
    assert world.processed == [Path("/recordings/kept")]
    assert "no audio is kept" in api.process_again("2026-12-14 1400.md")["error"]
    server.close()
    shutil.rmtree(root)
