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
import time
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

    def rename(self, old: str, new: str) -> None:
        new = new.strip()
        if old not in self._voices:
            raise ValueError(f"no voice stored for '{old}'")
        if not new:
            raise ValueError("the name is empty")
        if new != old and new in self._voices:
            raise ValueError(f"there is already a voice for '{new}'")
        self._voices[new] = self._voices.pop(old)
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


def expire_clips(config: Config, now: float | None = None) -> int:
    """Delete voice clips older than `clip_days`; returns how many went.

    The fingerprints stay: they are numbers, not audio, and the speaker can
    still be named, just without hearing the voice first.
    """
    folder = config.voices_dir / _PENDING_DIR
    if not config.clip_days or not folder.is_dir():
        return 0
    oldest = (time.time() if now is None else now) - config.clip_days * 86400
    gone = 0
    for clip in folder.glob("*/*.wav"):
        if clip.stat().st_mtime < oldest:
            clip.unlink()
            gone += 1
    for clips in folder.iterdir():
        if clips.is_dir() and not any(clips.iterdir()):
            clips.rmdir()
    return gone


def move_pending(config: Config, old: Path, new: Path) -> None:
    """The transcript was renamed: its unnamed speakers and clips go with it."""
    for source, target in (
        (_pending_file(config, old), _pending_file(config, new)),
        (_clip_dir(config, old), _clip_dir(config, new)),
    ):
        if source.exists():
            source.rename(target)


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

    _rewrite_speaker(transcript, label, name)

    open_library(config).add(name, fingerprints.pop(label))
    uncertain.pop(label, None)
    clip_file(config, transcript, label).unlink(missing_ok=True)
    save_pending(config, transcript, fingerprints, uncertain)


def _rewrite_speaker(transcript: Path, old: str, new: str) -> None:
    """Replace a speaker in the frontmatter and at the head of their turns, nothing else."""
    text = transcript.read_text(encoding="utf-8")
    _, front, body = text.split("---\n", 2)
    old_line = f"  - {json.dumps(old, ensure_ascii=False)}\n"
    new_line = f"  - {json.dumps(new, ensure_ascii=False)}\n"
    # If the person is already listed, the old entry is dropped instead of doubled.
    front = front.replace(old_line, "" if new_line in front else new_line)
    turn = re.compile(rf"^(\*\*\[[\d:]+\] ){re.escape(old)}(:\*\*)", re.MULTILINE)
    body = turn.sub(lambda found: f"{found[1]}{new}{found[2]}", body)
    transcript.write_text(f"---\n{front}---\n{body}", encoding="utf-8")


def rename_speaker(transcript: Path, old: str, new: str, config: Config) -> None:
    """Give any speaker of a transcript another name.

    A numbered speaker whose voice is still on file is named as with
    `name_speaker`, so the voice is remembered. For anyone else only the
    transcript changes: correcting a name does not touch the voice library.
    """
    fingerprints, _ = load_pending(config, transcript)
    if old in fingerprints:
        name_speaker(transcript, old, new, config)
        return
    new = new.strip()
    if not new:
        raise ValueError("the name is empty")
    text = transcript.read_text(encoding="utf-8")
    if not re.search(rf"^\*\*\[[\d:]+\] {re.escape(old)}:\*\*", text, re.MULTILINE):
        raise ValueError(f"{transcript.name} has no speaker '{old}'")
    _rewrite_speaker(transcript, old, new)
