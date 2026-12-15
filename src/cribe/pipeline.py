"""Turns a recording folder (mic and system track) into a transcript file."""

import json
import re
import wave
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from cribe.config import Config
from cribe.speakers import Diarization, SpeakerModel
from cribe.transcriber import Segment, Transcriber
from cribe.transcript import Transcript, Turn, render

MIC_TRACK = "mic.wav"
SYSTEM_TRACK = "system.wav"
SESSION_FILE = "session.json"

# Whisper writes sounds as "[BLANK_AUDIO]", "(Musik)", "*Applaus*": not speech.
_NON_SPEECH = re.compile(r"^(\[.*\]|\(.*\)|\*.*\*)$")


class RecordingError(Exception):
    pass


@dataclass(frozen=True)
class PipelineResult:
    transcript: Transcript
    # Voice fingerprint of each numbered speaker, by its label in the transcript.
    fingerprints: dict[str, list[float]]


def process(
    recording: Path,
    config: Config,
    transcriber: Transcriber,
    speakers: SpeakerModel | None = None,
) -> Path:
    """Transcribe both tracks and write the transcript; returns its path."""
    transcript = transcribe_recording(recording, config, transcriber, speakers).transcript
    config.output_dir.mkdir(parents=True, exist_ok=True)
    path = config.output_dir / transcript.file_name
    path.write_text(render(transcript), encoding="utf-8")
    return path


def transcribe_recording(
    recording: Path,
    config: Config,
    transcriber: Transcriber,
    speakers: SpeakerModel | None = None,
) -> PipelineResult:
    """The mic track is the user; the system track is split into numbered speakers.

    Without a speaker model everyone on the system track is `Speaker 1`.
    """
    mic, system = recording / MIC_TRACK, recording / SYSTEM_TRACK
    for track in (mic, system):
        if not track.exists():
            raise RecordingError(f"{recording}: missing {track.name}")

    mic_result = transcriber.transcribe(mic)
    system_result = transcriber.transcribe(system)
    system_segments = [s for s in system_result.segments if _is_speech(s)]

    warnings: list[str] = []
    fingerprints: dict[str, list[float]] = {}
    labelled = [(s, config.user_name) for s in mic_result.segments]
    if speakers is None or not system_segments:
        labelled += [(s, "Speaker 1") for s in system_segments]
        if system_segments:
            warnings.append("speakers not separated")
    else:
        diarization = speakers.diarize(system)
        labels: dict[int, str] = {}
        for segment in sorted(system_segments, key=lambda s: s.start):
            number = _speaker_of(segment, diarization)
            label = labels.setdefault(number, f"Speaker {len(labels) + 1}")
            labelled.append((segment, label))
        fingerprints = {
            label: diarization.fingerprints[number]
            for number, label in labels.items()
            if number in diarization.fingerprints
        }
    turns = _merge_turns(labelled)

    languages = list(dict.fromkeys(
        result.language
        for result in (mic_result, system_result)
        if any(_is_speech(s) for s in result.segments)
    ))  # fmt: skip

    duration = timedelta(seconds=audio_seconds(recording))
    start = _start_time(recording, mic, duration)
    transcript = Transcript(
        start=start, end=start + duration, languages=languages, turns=turns, warnings=warnings
    )
    return PipelineResult(transcript, fingerprints)


def _speaker_of(segment: Segment, diarization: Diarization) -> int:
    """Who talks most during the segment; if nobody does, who talks nearest to it."""
    if not diarization.spans:
        return 0
    overlap: dict[int, float] = {}
    for span in diarization.spans:
        shared = min(segment.end, span.end) - max(segment.start, span.start)
        if shared > 0:
            overlap[span.speaker] = overlap.get(span.speaker, 0.0) + shared
    if overlap:
        return max(overlap, key=lambda speaker: overlap[speaker])
    nearest = min(
        diarization.spans,
        key=lambda span: max(span.start - segment.end, segment.start - span.end),
    )
    return nearest.speaker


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
