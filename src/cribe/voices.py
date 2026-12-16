"""The voice library: names and voice fingerprints of people the user has named.

Stored as JSON in the voices folder. A fingerprint is an embedding, a list of
numbers; no audio is kept. Next to the library, `pending/` holds the
fingerprints of each transcript's still unnamed speakers, so they can be named
later.
"""

import json
import math
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from cribe.config import Config

_LIBRARY_FILE = "library.json"
_PENDING_DIR = "pending"


@dataclass(frozen=True)
class Match:
    name: str | None  # the closest known person, if any is close enough to ask about
    score: float  # cosine similarity to that person, 0 when the library is empty
    certain: bool  # close enough to use the name without asking


def _unit(vector: list[float]) -> list[float]:
    length = math.sqrt(sum(value * value for value in vector))
    return [value / length for value in vector] if length else list(vector)


def _similarity(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(_unit(a), _unit(b), strict=True))


class VoiceLibrary:
    def __init__(self, folder: Path, match_threshold: float = 0.6, ask_threshold: float = 0.4):
        self._file = folder / _LIBRARY_FILE
        self._match_threshold = match_threshold
        self._ask_threshold = ask_threshold
        self._voices: dict[str, dict[str, object]] = {}
        if self._file.exists():
            self._voices = json.loads(self._file.read_text(encoding="utf-8"))

    def _save(self) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        self._file.write_text(json.dumps(self._voices, ensure_ascii=False), encoding="utf-8")

    def names(self) -> list[str]:
        return sorted(self._voices)

    def scores(self, fingerprint: list[float]) -> dict[str, float]:
        """Similarity of the fingerprint to every known voice."""
        return {
            name: _similarity(fingerprint, voice["fingerprint"])  # type: ignore[arg-type]
            for name, voice in self._voices.items()
        }

    def match(self, fingerprint: list[float]) -> Match:
        scores = self.scores(fingerprint)
        if not scores:
            return Match(None, 0.0, False)
        name = max(scores, key=lambda known: scores[known])
        return self.judge(name, scores[name])

    def judge(self, name: str, score: float) -> Match:
        if score < self._ask_threshold:
            return Match(None, score, False)
        return Match(name, score, score >= self._match_threshold)

    def add(self, name: str, fingerprint: list[float]) -> None:
        """Store a voice; a further sample of a known person is averaged in."""
        sample = _unit(fingerprint)
        known = self._voices.get(name)
        if known:
            count: int = known["samples"]  # type: ignore[assignment]
            old: list[float] = known["fingerprint"]  # type: ignore[assignment]
            mean = [(o * count + s) / (count + 1) for o, s in zip(old, sample, strict=True)]
            self._voices[name] = {"fingerprint": _unit(mean), "samples": count + 1}
        else:
            self._voices[name] = {"fingerprint": sample, "samples": 1}
        self._save()

    def forget(self, name: str) -> bool:
        if name not in self._voices:
            return False
        del self._voices[name]
        self._save()
        return True


def open_library(config: Config) -> VoiceLibrary:
    return VoiceLibrary(config.voices_dir, config.match_threshold, config.ask_threshold)


# --- speakers of a transcript that still need a name


def _pending_file(config: Config, transcript: Path) -> Path:
    return config.voices_dir / _PENDING_DIR / f"{transcript.stem}.json"


def _clip_dir(config: Config, transcript: Path) -> Path:
    return config.voices_dir / _PENDING_DIR / transcript.stem


def clip_file(config: Config, transcript: Path, label: str) -> Path:
    """Where the short voice sample of an unnamed speaker is kept."""
    return _clip_dir(config, transcript) / f"{label}.wav"


def save_pending(
    config: Config,
    transcript: Path,
    fingerprints: dict[str, list[float]],
    uncertain: dict[str, str],
    clips: dict[str, bytes] | None = None,
) -> None:
    """Note the transcript's unnamed speakers; `clips` are WAV files by label.

    Without `clips` the clips already there are kept for the speakers that remain.
    """
    file = _pending_file(config, transcript)
    folder = _clip_dir(config, transcript)
    if clips is not None:
        shutil.rmtree(folder, ignore_errors=True)
    if not fingerprints:
        file.unlink(missing_ok=True)
        shutil.rmtree(folder, ignore_errors=True)
        return
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(
        json.dumps({"fingerprints": fingerprints, "uncertain": uncertain}, ensure_ascii=False),
        encoding="utf-8",
    )
    for label, audio in (clips or {}).items():
        folder.mkdir(parents=True, exist_ok=True)
        clip_file(config, transcript, label).write_bytes(audio)


def dismiss_pending(config: Config, transcript: Path) -> None:
    """Forget the transcript's unnamed speakers: fingerprints and clips."""
    save_pending(config, transcript, {}, {})


def load_pending(config: Config, transcript: Path) -> tuple[dict[str, list[float]], dict[str, str]]:
    """Fingerprints of the transcript's unnamed speakers, and the candidates for them."""
    file = _pending_file(config, transcript)
    if not file.exists():
        return {}, {}
    data = json.loads(file.read_text(encoding="utf-8"))
    return data["fingerprints"], data["uncertain"]


def name_speaker(transcript: Path, label: str, name: str, config: Config) -> None:
    """Rename a numbered speaker in a written transcript and remember the voice."""
    fingerprints, uncertain = load_pending(config, transcript)
    if label not in fingerprints:
        raise ValueError(
            f"{transcript.name} has no unnamed speaker '{label}'"
            + (f" (unnamed: {', '.join(fingerprints)})" if fingerprints else "")
        )
    name = name.strip()
    if not name:
        raise ValueError("the name is empty")

    text = transcript.read_text(encoding="utf-8")
    _, front, body = text.split("---\n", 2)
    listed = json.dumps(name, ensure_ascii=False)
    if f"  - {listed}\n" in front:  # the person is already listed: drop the label's line
        front = front.replace(f"  - {json.dumps(label)}\n", "")
    else:
        front = front.replace(f"  - {json.dumps(label)}\n", f"  - {listed}\n")
    turn = re.compile(rf"^(\*\*\[[\d:]+\] ){re.escape(label)}(:\*\*)", re.MULTILINE)
    body = turn.sub(lambda found: f"{found[1]}{name}{found[2]}", body)
    transcript.write_text(f"---\n{front}---\n{body}", encoding="utf-8")

    open_library(config).add(name, fingerprints.pop(label))
    uncertain.pop(label, None)
    clip_file(config, transcript, label).unlink(missing_ok=True)
    save_pending(config, transcript, fingerprints, uncertain)
