import json
import struct
import wave
from dataclasses import replace
from pathlib import Path

import pytest
from conftest import FakeTranscriber, seg, write_wav

from cribe import cli
from cribe.config import Config
from cribe.pipeline import process
from cribe.recordings import repair_wav, unfinished_recordings
from cribe.transcriber import TrackTranscript, TranscriberError


@pytest.fixture
def config(tmp_path: Path) -> Config:
    return Config(
        output_dir=tmp_path / "out",
        recordings_dir=tmp_path / "recordings",
        voices_dir=tmp_path / "voices",
    )


def make_recording(config: Config, name: str = "2026-12-15 140000", seconds: float = 60) -> Path:
    folder = config.recordings_dir / name
    folder.mkdir(parents=True)
    write_wav(folder / "mic.wav", seconds, rate=100)
    write_wav(folder / "system.wav", seconds, rate=100)
    (folder / "session.json").write_text(json.dumps({"start": "2026-12-15T14:00:00"}))
    return folder


def cut_off(track: Path) -> None:
    """Leave the file as a killed helper does: audio there, lengths in the header still 0."""
    data = bytearray(track.read_bytes())
    data[4:8] = struct.pack("<I", 36)
    data[40:44] = struct.pack("<I", 0)
    track.write_bytes(data)


def working() -> FakeTranscriber:
    return FakeTranscriber(
        {
            "mic.wav": TrackTranscript([seg(1, 2, "Hallo.")], "de"),
            "system.wav": TrackTranscript([], "de"),
        }
    )


class Broken:
    def transcribe(self, audio: Path) -> TrackTranscript:
        raise TranscriberError("whisper-cli failed on mic.wav: out of memory")


def test_repair_restores_the_length_of_a_cut_off_track(tmp_path: Path) -> None:
    track = tmp_path / "mic.wav"
    write_wav(track, 3, rate=16000)
    cut_off(track)
    with wave.open(str(track), "rb") as audio:
        assert audio.getnframes() == 0
    repair_wav(track)
    with wave.open(str(track), "rb") as audio:
        assert audio.getnframes() == 3 * 16000
    intact = track.read_bytes()
    repair_wav(track)  # a complete file is left alone
    assert track.read_bytes() == intact


def test_audio_is_deleted_after_the_transcript_was_written(config: Config) -> None:
    folder = make_recording(config)
    path = process(folder, config, working())
    assert path.exists() and not folder.exists()
    assert unfinished_recordings(config) == []


def test_audio_is_kept_when_configured_and_not_offered_again(config: Config) -> None:
    config = replace(config, keep_audio=True)
    folder = make_recording(config)
    path = process(folder, config, working())
    assert (folder / "mic.wav").exists() and (folder / "system.wav").exists()
    assert json.loads((folder / "session.json").read_text())["transcript"] == str(path)
    assert unfinished_recordings(config) == []


def test_a_folder_outside_the_recordings_folder_is_never_deleted(
    config: Config, recording: Path
) -> None:
    process(recording, config, working())
    assert (recording / "mic.wav").exists() and (recording / "session.json").exists()


def test_failed_processing_keeps_the_audio_and_notes_the_error(config: Config) -> None:
    folder = make_recording(config)
    with pytest.raises(TranscriberError):
        process(folder, config, Broken())
    assert (folder / "mic.wav").exists()
    [left] = unfinished_recordings(config)
    assert left.folder == folder
    assert left.error == "whisper-cli failed on mic.wav: out of memory"
    assert left.label == "Recording from 15.12.2026 14:00 (failed)"

    # Retry: the same recording, now with a working transcriber.
    path = process(folder, config, working())
    assert path.name == "2026-12-15 1400.md" and not folder.exists()


def test_a_recording_cut_off_by_a_crash_is_found_and_transcribed(config: Config) -> None:
    folder = make_recording(config, seconds=120)
    cut_off(folder / "mic.wav")
    cut_off(folder / "system.wav")
    [left] = unfinished_recordings(config)
    assert left.error is None
    assert left.label == "Unfinished recording from 15.12.2026 14:00"

    path = process(folder, config, working())
    text = path.read_text(encoding="utf-8")
    assert "duration_min: 2" in text and "**[00:00:01] Me:** Hallo." in text


def test_empty_leftovers_are_not_offered(config: Config) -> None:
    (config.recordings_dir / "2026-12-15 150000").mkdir(parents=True)
    assert unfinished_recordings(config) == []


def test_recordings_command_lists_what_is_left(
    config: Config, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = make_recording(config)
    file = tmp_path / "config.toml"
    file.write_text(f'recordings_dir = "{config.recordings_dir}"\nkeep_audio = true\n')
    assert cli.main(["--config", str(file), "recordings"]) == 0
    out = capsys.readouterr().out
    assert "Unfinished recording from 15.12.2026 14:00" in out and str(folder) in out


def test_session_processes_a_left_over_recording(tmp_path: Path) -> None:
    from cribe.session import Session, State

    done: list[Path] = []

    def run(folder: Path, on_progress) -> Path:
        done.append(folder)
        return folder / "t.md"

    session = Session(start=lambda on_waiting: None, process=run)  # type: ignore[arg-type,return-value]
    assert session.process_existing(tmp_path) is True
    session.wait()
    assert done == [tmp_path] and session.state is State.IDLE
    assert session.take_finished() == tmp_path / "t.md"
