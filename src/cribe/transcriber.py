"""Speech to text for one audio track."""

import json
import math
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from cribe.config import find_program


@dataclass(frozen=True)
class Segment:
    start: float  # seconds from the start of the track
    end: float
    text: str
    confidence: float = 1.0  # how sure the transcriber is of the text, 0 to 1


@dataclass(frozen=True)
class TrackTranscript:
    segments: list[Segment]
    language: str


class TranscriberError(Exception):
    pass


class Transcriber(Protocol):
    def transcribe(self, audio: Path) -> TrackTranscript: ...


@dataclass(frozen=True)
class WhisperCpp:
    """Runs whisper.cpp's `whisper-cli` and reads its JSON output."""

    model_path: Path
    cli: str = "whisper-cli"
    language: str = "auto"
    # With a voice activity model, silence is cut out before transcription. Without
    # it whisper starts a turn at the end of the previous one, however long the pause.
    vad_model_path: Path | None = None

    def transcribe(self, audio: Path) -> TrackTranscript:
        if not self.model_path.exists():
            raise TranscriberError(
                f"whisper model not found at {self.model_path}; "
                "download it on the window's Setup page, or set model_path in Settings"
            )
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            command = [
                find_program(self.cli) or self.cli,
                "-m", str(self.model_path),
                "-f", str(audio),
                "-l", self.language,
                "-ojf",  # with the probability of each token
                "-of", str(out),
                "-np",
            ]  # fmt: skip
            if self.vad_model_path and self.vad_model_path.exists():
                command += ["--vad", "-vm", str(self.vad_model_path)]
            try:
                done = subprocess.run(
                    command, capture_output=True, text=True, encoding="utf-8", errors="replace"
                )
            except FileNotFoundError as error:
                raise TranscriberError(
                    f"The whisper program ('{self.cli}') is not installed. Install it on the "
                    "Setup page, then process the recording again: it has been kept."
                ) from error
            result = out.with_suffix(".json")
            if done.returncode != 0 or not result.exists():
                detail = done.stderr.strip() or f"exit code {done.returncode}"
                raise TranscriberError(f"{self.cli} failed on {audio.name}: {detail}")
            data = json.loads(result.read_text(encoding="utf-8"))

        segments = [
            Segment(
                start=item["offsets"]["from"] / 1000,
                end=item["offsets"]["to"] / 1000,
                text=item["text"],
                confidence=_confidence(item.get("tokens", [])),
            )
            for item in data["transcription"]
        ]
        return TrackTranscript(segments=segments, language=data["result"]["language"])


def _confidence(tokens: list[dict[str, object]]) -> float:
    """The geometric mean of the probabilities of a segment's text tokens.

    Whisper's own markers (`[_BEG_]`, `[_TT_161]`) do not count. As a log
    probability this is whisper's "avg_logprob": below about 0.37 (-1) whisper
    itself counts a decoding as failed.
    """
    probabilities = [
        float(str(token.get("p", 1.0)))
        for token in tokens
        if not str(token.get("text", "")).startswith("[_")
    ]
    if not probabilities:
        return 1.0
    return math.exp(sum(math.log(max(p, 1e-6)) for p in probabilities) / len(probabilities))
