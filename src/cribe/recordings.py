"""Recording folders on disk: which are left to process, and when audio goes away.

A recording is unfinished while its `session.json` names no transcript: the app
was killed, the Mac crashed, or processing failed. Audio is only ever deleted
after its transcript was written, and only inside the recordings folder.
"""

import json
import struct
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from cribe.config import Config

MIC_TRACK = "mic.wav"
SYSTEM_TRACK = "system.wav"
SESSION_FILE = "session.json"

_HEADER_BYTES = 44  # the plain WAV header the capture helper writes


@dataclass(frozen=True)
class LeftOver:
    folder: Path
    start: datetime | None
    error: str | None  # why processing failed, if it was tried

    @property
    def label(self) -> str:
        when = f"{self.start:%d.%m.%Y %H:%M}" if self.start else self.folder.name
        if self.error:
            return f"Recording from {when} (failed)"
        return f"Unfinished recording from {when}"


def read_session(folder: Path) -> dict[str, Any]:
    file = folder / SESSION_FILE
    if not file.exists():
        return {}
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _update_session(folder: Path, **values: str | None) -> None:
    session: dict[str, Any] = dict(read_session(folder))
    session.update(values)
    kept = {key: value for key, value in session.items() if value is not None}
    (folder / SESSION_FILE).write_text(json.dumps(kept, ensure_ascii=False), encoding="utf-8")


def note_title(folder: Path, title: str) -> None:
    """Keep the meeting's title with its audio, for the transcript."""
    _update_session(folder, title=title or None)


def kept_recording(config: Config, transcript: Path) -> Path | None:
    """The recording folder whose audio was kept after it gave this transcript."""
    if not config.recordings_dir.is_dir():
        return None
    for folder in sorted(config.recordings_dir.iterdir()):
        if (
            (folder / MIC_TRACK).exists()
            and (folder / SYSTEM_TRACK).exists()
            and read_session(folder).get("transcript") == str(transcript)
        ):
            return folder
    return None


def note_transcript(folder: Path, transcript: Path) -> None:
    """The transcript of kept audio was renamed: remember the new name."""
    _update_session(folder, transcript=str(transcript))


def unfinished_recordings(config: Config) -> list[LeftOver]:
    """Recordings with audio but no transcript yet, oldest first."""
    if not config.recordings_dir.exists():
        return []
    found = []
    for folder in sorted(config.recordings_dir.iterdir()):
        if not ((folder / MIC_TRACK).exists() and (folder / SYSTEM_TRACK).exists()):
            continue
        session = read_session(folder)
        if "transcript" in session:
            continue
        start = datetime.fromisoformat(session["start"]) if "start" in session else None
        found.append(LeftOver(folder, start, session.get("error")))
    return found


def repair_wav(track: Path) -> None:
    """Set the lengths in the header from the file size.

    The capture helper completes the header on a clean stop only; after a kill or
    a crash the audio is in the file but the header says it is empty.
    """
    size = track.stat().st_size
    with track.open("r+b") as file:
        header = file.read(_HEADER_BYTES)
        if len(header) < _HEADER_BYTES or header[:4] != b"RIFF" or header[36:40] != b"data":
            return  # not the helper's layout: leave it alone
        (frame_bytes,) = struct.unpack("<H", header[32:34])
        data = (size - _HEADER_BYTES) // frame_bytes * frame_bytes
        if struct.unpack("<I", header[40:44])[0] == data:
            return
        file.seek(4)
        file.write(struct.pack("<I", 36 + data))
        file.seek(40)
        file.write(struct.pack("<I", data))


def discard(left: LeftOver, config: Config) -> None:
    """Delete a recording that has no transcript. Only ever on the user's word."""
    if not _owned(left.folder, config):
        raise ValueError(f"{left.folder} is not in the recordings folder")
    for name in (MIC_TRACK, SYSTEM_TRACK, SESSION_FILE):
        (left.folder / name).unlink(missing_ok=True)
    try:
        left.folder.rmdir()
    except OSError:
        pass  # something else is in there; it is not ours to delete


def recent_level(folder: Path, seconds: float = 10.0) -> float:
    """How loud the newest audio of a recording is: dBFS (RMS) of its louder track.

    Reads the end of the files as they grow, whatever their header says. -120
    stands for digital silence and for tracks that cannot be read.
    """
    import numpy as np

    loudest = -120.0
    for name in (MIC_TRACK, SYSTEM_TRACK):
        track = folder / name
        try:
            with track.open("rb") as file:
                header = file.read(_HEADER_BYTES)
                rate = struct.unpack("<I", header[24:28])[0] if len(header) >= 28 else 16000
                size = track.stat().st_size
                wanted = min(int(seconds * rate) * 2, max(size - _HEADER_BYTES, 0) // 2 * 2)
                file.seek(size - wanted)
                samples = np.frombuffer(file.read(wanted), dtype=np.int16)
        except OSError:
            continue
        if len(samples):
            rms = float(np.sqrt(np.mean((samples / 32768.0) ** 2)))
            if rms > 0:
                loudest = max(loudest, 20 * float(np.log10(rms)))
    return loudest


def _owned(folder: Path, config: Config) -> bool:
    return folder.resolve().parent == config.recordings_dir.resolve()


def mark_failed(folder: Path, config: Config, error: str) -> None:
    if _owned(folder, config):
        _update_session(folder, error=error)


def mark_transcribed(folder: Path, config: Config, transcript: Path) -> None:
    """The transcript is written: delete the audio, or note the transcript if audio is kept."""
    if not _owned(folder, config):
        return
    if config.keep_audio:
        _update_session(folder, transcript=str(transcript), error=None)
        return
    for name in (MIC_TRACK, SYSTEM_TRACK, SESSION_FILE):
        (folder / name).unlink(missing_ok=True)
    try:
        folder.rmdir()
    except OSError:
        pass  # something else is in there; it is not ours to delete
