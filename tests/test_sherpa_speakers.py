"""Runs the real speaker model on two synthetic voices. Skipped where the models
or the macOS voices are missing."""

import shutil
import subprocess
import wave
from pathlib import Path

import pytest

from cribe.config import Config
from cribe.speakers import make_speaker_model

LINES = [
    (
        "Anna",
        "Guten Morgen zusammen. Ich habe das Schema mitgebracht und gehe gern die Punkte durch.",
    ),
    ("Daniel", "Thank you. Before we start, one question: is this already the final version?"),
    (
        "Anna",
        "Die Tabellen sind stabil. Nur die Spalte für das Lieferdatum bekommt einen neuen Namen.",
    ),
    (
        "Daniel",
        "All right. Then I will send you the test data by Friday and we check it next week.",
    ),
]


@pytest.fixture(scope="module")
def two_voices(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, list[float]]:
    """A 16 kHz track with two voices taking turns, and the time each turn starts."""
    if not (shutil.which("say") and shutil.which("ffmpeg")):
        pytest.skip("needs macOS `say` and ffmpeg")
    folder = tmp_path_factory.mktemp("voices")
    frames, starts = b"", []
    for number, (voice, text) in enumerate(LINES):
        aiff, wav = folder / f"{number}.aiff", folder / f"{number}.wav"
        spoken = subprocess.run(["say", "-v", voice, "-o", str(aiff), text], capture_output=True)
        if spoken.returncode != 0:
            pytest.skip(f"voice {voice} is not installed")
        subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-i", str(aiff), "-ar", "16000", "-ac", "1", str(wav)],
            check=True,
        )
        starts.append(len(frames) / 2 / 16000)
        with wave.open(str(wav), "rb") as part:
            frames += part.readframes(part.getnframes()) + b"\x00\x00" * 9600
    track = folder / "system.wav"
    with wave.open(str(track), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(16000)
        out.writeframes(frames)
    return track, starts


def test_real_model_tells_two_voices_apart(two_voices: tuple[Path, list[float]]) -> None:
    model = make_speaker_model(Config())
    if model is None:
        pytest.skip("speaker models are not downloaded (make models)")
    track, starts = two_voices
    result = model.diarize(track)

    def speaker_at(time: float) -> int:
        return next(span.speaker for span in result.spans if span.start <= time < span.end)

    first, second, third, fourth = (speaker_at(start + 2.0) for start in starts)
    assert first == third and second == fourth and first != second
    assert set(result.fingerprints) == {first, second}
    assert len(result.fingerprints[first]) > 100
