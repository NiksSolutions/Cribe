"""Turns a recording folder (mic and system track) into a transcript file."""

import json
import re
import wave
from datetime import datetime, timedelta
from pathlib import Path

from cribe.config import Config
from cribe.transcriber import Segment, Transcriber
from cribe.transcript import Transcript, Turn, render

MIC_TRACK = "mic.wav"
SYSTEM_TRACK = "system.wav"
SESSION_FILE = "session.json"

# Whisper writes sounds as "[BLANK_AUDIO]", "(Musik)", "*Applaus*": not speech.
_NON_SPEECH = re.compile(r"^(\[.*\]|\(.*\)|\*.*\*)$")


class RecordingError(Exception):
    pass


def process(recording: Path, config: Config, transcriber: Transcriber) -> Path:
    """Transcribe both tracks and write the transcript; returns its path."""
    transcript = transcribe_recording(recording, config, transcriber)
    config.output_dir.mkdir(parents=True, exist_ok=True)
    path = config.output_dir / transcript.file_name
    path.write_text(render(transcript), encoding="utf-8")
    return path


def transcribe_recording(recording: Path, config: Config, transcriber: Transcriber) -> Transcript:
    mic, system = recording / MIC_TRACK, recording / SYSTEM_TRACK
    for track in (mic, system):
        if not track.exists():
            raise RecordingError(f"{recording}: missing {track.name}")

    mic_result = transcriber.transcribe(mic)
    system_result = transcriber.transcribe(system)

    labelled = [(s, config.user_name) for s in mic_result.segments]
    labelled += [(s, "Speaker 1") for s in system_result.segments]
    turns = _merge_turns(labelled)

    languages = list(dict.fromkeys(
        result.language
        for result in (mic_result, system_result)
        if any(_is_speech(s) for s in result.segments)
    ))  # fmt: skip

    duration = timedelta(seconds=audio_seconds(recording))
    start = _start_time(recording, mic, duration)
    return Transcript(start=start, end=start + duration, languages=languages, turns=turns)


def audio_seconds(recording: Path) -> float:
    return max(_seconds(recording / MIC_TRACK), _seconds(recording / SYSTEM_TRACK))


def _is_speech(segment: Segment) -> bool:
    text = segment.text.strip()
    return bool(text) and not _NON_SPEECH.match(text)


def _merge_turns(labelled: list[tuple[Segment, str]]) -> list[Turn]:
    """Order segments by time; consecutive segments of one speaker become one turn."""
    turns: list[Turn] = []
    for segment, speaker in sorted(labelled, key=lambda pair: pair[0].start):
        if not _is_speech(segment):
            continue
        text = segment.text.strip()
        if turns and turns[-1].speaker == speaker:
            last = turns[-1]
            turns[-1] = Turn(last.start, speaker, f"{last.text} {text}")
        else:
            turns.append(Turn(segment.start, speaker, text))
    return turns


def _seconds(track: Path) -> float:
    with wave.open(str(track), "rb") as audio:
        return audio.getnframes() / audio.getframerate()


def _start_time(recording: Path, mic: Path, duration: timedelta) -> datetime:
    """The start the recorder noted, or else the audio file's age minus its length."""
    session = recording / SESSION_FILE
    if session.exists():
        start = datetime.fromisoformat(json.loads(session.read_text())["start"])
        # Local wall-clock time, as the user saw it on the day.
        return start.astimezone().replace(tzinfo=None) if start.tzinfo else start
    return datetime.fromtimestamp(mic.stat().st_mtime) - duration
