import json
import sys
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest
from conftest import FakeTranscriber

from cribe import cli
from cribe.config import Config
from cribe.recorder import CaptureError, start_recording
from cribe.transcriber import Segment, TrackTranscript

FAKE = Path(__file__).parent / "fake_capture.py"


@pytest.fixture
def config(tmp_path: Path) -> Config:
    helper = tmp_path / "cribe-capture"
    helper.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{FAKE}" "$@"\n')
    helper.chmod(0o755)
    return Config(
        output_dir=tmp_path / "out",
        recordings_dir=tmp_path / "recordings",
        capture_helper=helper,
    )


def at_two() -> datetime:
    return datetime(2026, 12, 15, 14, 0, 7)


def test_recording_writes_both_tracks_and_the_start_time(config: Config) -> None:
    recording = start_recording(config, now=at_two)
    folder = recording.stop()
    assert folder.parent == config.recordings_dir
    assert (folder / "mic.wav").exists() and (folder / "system.wav").exists()
    assert json.loads((folder / "session.json").read_text())["start"] == "2026-12-15T14:00:07"


def test_stop_ends_the_helper_with_a_signal_so_it_can_close_its_files(config: Config) -> None:
    recording = start_recording(config, now=at_two)
    folder = recording.stop()
    assert (folder / "stopped-by").read_text() == "signal"
    assert not recording.running


def test_two_recordings_in_the_same_second_get_their_own_folders(config: Config) -> None:
    first = start_recording(config, now=at_two)
    second = start_recording(config, now=at_two)
    assert first.stop() != second.stop()


def test_a_permission_question_is_passed_on_while_waiting(config: Config, monkeypatch) -> None:
    monkeypatch.setenv("FAKE_CAPTURE", "asks-first")
    asked: list[str] = []
    start_recording(config, now=at_two, on_waiting=asked.append).stop()
    assert asked == ["microphone permission"]


@pytest.mark.parametrize(
    ("mode", "permission"),
    [("no-microphone", "microphone"), ("no-system-audio", "screen")],
)
def test_missing_permission_fails_the_start(
    config: Config, monkeypatch: pytest.MonkeyPatch, mode: str, permission: str
) -> None:
    monkeypatch.setenv("FAKE_CAPTURE", mode)
    with pytest.raises(CaptureError, match="permission is missing") as raised:
        start_recording(config, now=at_two)
    assert raised.value.missing_permission == permission
    assert list(config.recordings_dir.iterdir()) == []


def test_missing_helper_says_how_to_build_it(config: Config, tmp_path: Path) -> None:
    with pytest.raises(CaptureError, match="capture/build.sh"):
        start_recording(replace(config, capture_helper=tmp_path / "nope"), now=at_two)


def test_a_helper_that_died_is_noticed_on_stop(config: Config, monkeypatch) -> None:
    monkeypatch.setenv("FAKE_CAPTURE", "dies")
    recording = start_recording(config, now=at_two)
    recording.wait(timeout=5)
    assert not recording.running
    assert recording.stop().exists()


def test_record_command_records_then_writes_the_transcript(
    config: Config, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeTranscriber(
        {
            "mic.wav": TrackTranscript([Segment(1, 2, "Hallo.")], "de"),
            "system.wav": TrackTranscript([], "de"),
        }
    )
    waited = []
    code = cli.record(config, fake, wait_for_stop=lambda recording: waited.append(recording))
    assert code == 0 and len(waited) == 1
    path = Path(capsys.readouterr().out.strip().splitlines()[-1])
    assert path.parent == config.output_dir
    assert "**[00:00:01] Me:** Hallo." in path.read_text(encoding="utf-8")


def test_record_command_reports_a_missing_permission(
    config: Config, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_CAPTURE", "no-microphone")
    code = cli.record(config, FakeTranscriber({}), wait_for_stop=lambda recording: None)
    assert code == 1
    assert "microphone permission is missing" in capsys.readouterr().err


def test_a_start_that_waits_for_a_permission_can_be_given_up(
    config: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_CAPTURE", "waits-forever")
    aborts = []

    def waiting(reason: str) -> None:
        aborts[0]()  # the user cancels while Cribe waits

    with pytest.raises(CaptureError):
        start_recording(config, now=at_two, on_waiting=waiting, on_abortable=aborts.append)
    assert list(config.recordings_dir.iterdir()) == []


def test_a_helper_that_died_says_why(config: Config, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_CAPTURE", "dies")
    recording = start_recording(config, now=at_two)
    recording.wait(timeout=5)
    assert not recording.running
    assert recording.failure == "capture stopped: the stream ended"


def test_a_recording_stopped_on_purpose_has_no_failure(config: Config) -> None:
    recording = start_recording(config, now=at_two)
    recording.stop()
    assert recording.failure == ""


def test_the_chosen_microphone_is_passed_on_and_the_used_one_is_noted(config: Config) -> None:
    recording = start_recording(config, now=at_two)
    assert recording.microphone == "MacBook Pro Microphone"  # "auto" is the default
    folder = recording.stop()
    assert json.loads((folder / "session.json").read_text())["microphone"] == (
        "MacBook Pro Microphone"
    )

    named = start_recording(replace(config, microphone="Studio Mic"), now=at_two)
    assert named.microphone == "Studio Mic"
    named.stop()


def test_the_calendars_invitees_are_noted_with_the_recording(
    config: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(
        "FAKE_CALENDAR",
        json.dumps({"event": "calendar", "access": "granted", "title": "Steering Committee",
                    "attendees": ["Anna Meier", "ben@example.com"]}),
    )  # fmt: skip
    recording = start_recording(config, now=at_two)
    folder = recording.stop()
    assert json.loads((folder / "session.json").read_text())["invited"] == [
        "Anna Meier",
        "ben@example.com",
    ]


def test_without_calendar_access_nothing_is_noted(config: Config) -> None:
    folder = start_recording(config, now=at_two).stop()
    assert "invited" not in json.loads((folder / "session.json").read_text())
