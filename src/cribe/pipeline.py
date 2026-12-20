"""Turns a recording folder (mic and system track) into a transcript file."""

import io
import json
import re
import wave
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from cribe.config import Config
from cribe.recordings import (
    MIC_TRACK,
    SESSION_FILE,
    SYSTEM_TRACK,
    mark_failed,
    mark_transcribed,
    read_session,
    repair_wav,
)
from cribe.speakers import Diarization, SpeakerModel
from cribe.transcriber import Segment, Transcriber
from cribe.transcript import Transcript, Turn, free_path, render
from cribe.voices import VoiceLibrary, expire_clips, save_pending

# Written instead of a passage the transcriber was unsure of.
UNCLEAR = "[unverständlich]"

# Whisper writes sounds as "[BLANK_AUDIO]", "(Musik)", "*Applaus*": not speech.
_NON_SPEECH = re.compile(r"^(\[.*\]|\(.*\)|\*.*\*)$")


# Length of the voice sample kept for naming an unknown speaker.
CLIP_SECONDS = 8.0


class RecordingError(Exception):
    pass


@dataclass(frozen=True)
class PipelineResult:
    transcript: Transcript
    # Voice fingerprint of each still numbered speaker, by its label in the transcript.
    fingerprints: dict[str, list[float]]
    # Numbered speakers who may be a known person: label -> that person's name.
    uncertain: dict[str, str]
    # Where on the system track each still numbered speaker is best heard: (start, end).
    clip_spans: dict[str, tuple[float, float]]


def process(
    recording: Path,
    config: Config,
    transcriber: Transcriber,
    speakers: SpeakerModel | None = None,
    voices: VoiceLibrary | None = None,
    on_progress: Callable[[str], None] = lambda step: None,
) -> Path:
    """Transcribe both tracks and write the transcript; returns its path.

    For a recording in the recordings folder: afterwards its audio is deleted
    (unless `keep_audio` is set); if anything fails, the audio stays and the
    error is noted with it.
    """
    try:
        result = transcribe_recording(recording, config, transcriber, speakers, voices, on_progress)
        config.output_dir.mkdir(parents=True, exist_ok=True)
        path = free_path(config.output_dir / result.transcript.file_name)
        path.write_text(render(result.transcript), encoding="utf-8")
        clips = {
            label: _cut(recording / SYSTEM_TRACK, start, end)
            for label, (start, end) in result.clip_spans.items()
        }
        save_pending(config, path, result.fingerprints, result.uncertain, clips)
    except Exception as error:
        if recording.is_dir():
            mark_failed(recording, config, str(error))
        raise
    mark_transcribed(recording, config, path)
    expire_clips(config)
    return path


def transcribe_recording(
    recording: Path,
    config: Config,
    transcriber: Transcriber,
    speakers: SpeakerModel | None = None,
    voices: VoiceLibrary | None = None,
    on_progress: Callable[[str], None] = lambda step: None,
) -> PipelineResult:
    """The mic track is the user; the system track is split into speakers.

    A speaker whose voice the library knows gets that name, the others are
    numbered. Without a speaker model everyone on the system track is `Speaker 1`.
    """
    mic, system = recording / MIC_TRACK, recording / SYSTEM_TRACK
    for track in (mic, system):
        if not track.exists():
            raise RecordingError(f"{recording}: missing {track.name}")
        repair_wav(track)

    # Whisper runs on the graphics chip, speaker separation on the CPU: side by side,
    # a meeting is done in about the time of the slower one, not of both.
    with ThreadPoolExecutor(max_workers=1) as background:
        diarize = background.submit(speakers.diarize, system).result if speakers else None
        return _transcribe(recording, config, transcriber, diarize, voices, on_progress)


def _transcribe(
    recording: Path,
    config: Config,
    transcriber: Transcriber,
    diarize: Callable[[], Diarization] | None,
    voices: VoiceLibrary | None,
    on_progress: Callable[[str], None],
) -> PipelineResult:
    """`diarize` waits for the speaker separation started alongside; None: no model."""
    mic, system = recording / MIC_TRACK, recording / SYSTEM_TRACK
    on_progress("Transcribing your track (1 of 3)")
    mic_result = transcriber.transcribe(mic)
    on_progress("Transcribing the other participants (2 of 3)")
    system_result = transcriber.transcribe(system)
    mic_segments = [_clarify(s, config) for s in mic_result.segments if _is_speech(s)]
    system_segments = [_clarify(s, config) for s in system_result.segments if _is_speech(s)]

    # Silent all through: most likely a muted microphone or a call without sound.
    warnings: list[str] = [
        f"{name} track silent"
        for name, segments in (("mic", mic_segments), ("system", system_segments))
        if not segments
    ]
    fingerprints: dict[str, list[float]] = {}
    uncertain: dict[str, str] = {}
    clip_spans: dict[str, tuple[float, float]] = {}
    labelled = [(s, config.user_name) for s in mic_segments]
    if diarize is None or not system_segments:
        labelled += [(s, "Speaker 1") for s in system_segments]
        if system_segments:
            warnings.append("speakers not separated")
    else:
        on_progress("Telling the speakers apart (3 of 3)")
        diarization = diarize()
        order = list(
            dict.fromkeys(
                _speaker_of(segment, diarization)
                for segment in sorted(system_segments, key=lambda s: s.start)
            )
        )
        names, candidates = _recognise(order, diarization, voices)
        labels: dict[int, str] = {}
        for number in order:
            if number in names:
                labels[number] = names[number]
                continue
            labels[number] = f"Speaker {len(labels) - len(names.keys() & labels.keys()) + 1}"
            if number in diarization.fingerprints:
                fingerprints[labels[number]] = diarization.fingerprints[number]
                own = [span for span in diarization.spans if span.speaker == number]
                if own:
                    longest = max(own, key=lambda span: span.end - span.start)
                    end = min(longest.end, longest.start + CLIP_SECONDS)
                    clip_spans[labels[number]] = (longest.start, end)
            if number in candidates:
                uncertain[labels[number]] = candidates[number]
        labelled += [(s, labels[_speaker_of(s, diarization)]) for s in system_segments]
    turns = _merge_turns(labelled)

    languages = list(dict.fromkeys(
        result.language
        for result in (mic_result, system_result)
        if any(_is_speech(s) for s in result.segments)
    ))  # fmt: skip

    session = read_session(recording)
    duration = timedelta(seconds=audio_seconds(recording))
    start = _start_time(recording, mic, duration)
    transcript = Transcript(
        start=start,
        end=start + duration,
        languages=languages,
        turns=turns,
        warnings=warnings,
        title=str(session.get("title", "")),
        invited=[str(name) for name in session.get("invited", [])],
    )
    return PipelineResult(transcript, fingerprints, uncertain, clip_spans)


def _recognise(
    order: list[int], diarization: Diarization, voices: VoiceLibrary | None
) -> tuple[dict[int, str], dict[int, str]]:
    """Known people among the speakers: (certain names, candidates to ask about).

    A person is given to one speaker only, the one who sounds most like them.
    """
    names: dict[int, str] = {}
    candidates: dict[int, str] = {}
    if voices is None:
        return names, candidates
    scored = sorted(
        (
            (score, number, name)
            for number in order
            if number in diarization.fingerprints
            for name, score in voices.scores(diarization.fingerprints[number]).items()
        ),
        reverse=True,
    )
    for score, number, name in scored:
        if number in names or number in candidates:
            continue
        match = voices.judge(name, score)
        if match.name is None:
            break
        if match.certain and name not in names.values():
            names[number] = name
        else:
            candidates[number] = name
    return names, candidates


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


def _cut(track: Path, start: float, end: float) -> bytes:
    """The stretch of the track between two times, as a WAV file."""
    out = io.BytesIO()
    with wave.open(str(track), "rb") as audio, wave.open(out, "wb") as clip:
        rate = audio.getframerate()
        clip.setparams(audio.getparams())
        audio.setpos(min(int(start * rate), audio.getnframes()))
        clip.writeframes(audio.readframes(int((end - start) * rate)))
    return out.getvalue()


def _clarify(segment: Segment, config: Config) -> Segment:
    """The segment, or "[unverständlich]" in its place if whisper was unsure of it."""
    if segment.confidence >= config.unclear_below:
        return segment
    return Segment(segment.start, segment.end, UNCLEAR, segment.confidence)


def _is_speech(segment: Segment) -> bool:
    text = segment.text.strip()
    return text == UNCLEAR or (bool(text) and not _NON_SPEECH.match(text))


# A speaker's paragraph ends at a pause this long, or once it is about this long,
# so that a monologue does not become one line of several minutes.
PARAGRAPH_PAUSE_SECONDS = 3.0
PARAGRAPH_CHARACTERS = 500


def _merge_turns(labelled: list[tuple[Segment, str]]) -> list[Turn]:
    """Order segments by time and join them into paragraphs.

    Consecutive segments of one speaker are joined, up to a pause or a length;
    then the same speaker starts a new paragraph with its own timestamp.
    """
    turns: list[Turn] = []
    last_end = 0.0
    for segment, speaker in sorted(labelled, key=lambda pair: pair[0].start):
        if not _is_speech(segment):
            continue
        text = segment.text.strip()
        last = turns[-1] if turns else None
        if (
            last is not None
            and last.speaker == speaker
            and segment.start - last_end < PARAGRAPH_PAUSE_SECONDS
            and len(last.text) + 1 + len(text) <= PARAGRAPH_CHARACTERS
        ):
            # One mark for a stretch of unclear speech, not one per segment.
            repeated = text == UNCLEAR and last.text.endswith(UNCLEAR)
            turns[-1] = Turn(last.start, speaker, last.text if repeated else f"{last.text} {text}")
        else:
            turns.append(Turn(segment.start, speaker, text))
        last_end = max(last_end, segment.end) if last and last.speaker == speaker else segment.end
    return turns


def _seconds(track: Path) -> float:
    with wave.open(str(track), "rb") as audio:
        return audio.getnframes() / audio.getframerate()


def _start_time(recording: Path, mic: Path, duration: timedelta) -> datetime:
    """The start the recorder noted, or else the audio file's age minus its length."""
    session = recording / SESSION_FILE
    if session.exists():
        start = datetime.fromisoformat(json.loads(session.read_text(encoding="utf-8"))["start"])
        # Local wall-clock time, as the user saw it on the day.
        return start.astimezone().replace(tzinfo=None) if start.tzinfo else start
    return datetime.fromtimestamp(mic.stat().st_mtime) - duration
