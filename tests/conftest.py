import json
import wave
from pathlib import Path

import pytest

from cribe.transcriber import Segment, TrackTranscript


class FakeTranscriber:
    """Returns canned segments per track file name; records what it was asked."""

    def __init__(self, tracks: dict[str, TrackTranscript]) -> None:
        self.tracks = tracks
        self.calls: list[Path] = []

    def transcribe(self, audio: Path) -> TrackTranscript:
        self.calls.append(audio)
        return self.tracks[audio.name]


def write_wav(path: Path, seconds: float, rate: int = 16000) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(seconds * rate))


@pytest.fixture
def recording(tmp_path: Path) -> Path:
    """A 52-minute recording that started on 2026-12-15 at 14:00."""
    folder = tmp_path / "recording"
    folder.mkdir()
    write_wav(folder / "mic.wav", 52 * 60, rate=100)
    write_wav(folder / "system.wav", 52 * 60, rate=100)
    (folder / "session.json").write_text(json.dumps({"start": "2026-12-15T14:00:00+01:00"}))
    return folder


def seg(start: float, end: float, text: str) -> Segment:
    return Segment(start=start, end=end, text=text)
