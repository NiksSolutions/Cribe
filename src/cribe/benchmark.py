"""Measures the pipeline against hand-corrected reference transcripts.

A reference is a folder with `mic.wav`, `system.wav` and `reference.md`, the
corrected transcript in Cribe's own format. The `languages` in its frontmatter
group the results, so a Swiss German clip can be marked `[gsw]`.
"""

import argparse
import json
import re
import sys
import tempfile
import time
import wave
from collections import Counter
from collections.abc import Sequence
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any

from cribe.config import DEFAULT_CONFIG_PATH, Config, ConfigError, load_config
from cribe.pipeline import RecordingError, audio_seconds, transcribe_recording
from cribe.recordings import MIC_TRACK, SYSTEM_TRACK
from cribe.speakers import SpeakerError, SpeakerModel, make_speaker_model
from cribe.transcriber import Transcriber, TranscriberError, WhisperCpp
from cribe.transcript import Turn, parse, render
from cribe.voices import VoiceLibrary

REFERENCE_FILE = "reference.md"
EXCERPT_MINUTES = 10  # long enough to judge, short enough to correct by hand

# What counts as worse in a comparison: any rise in an error rate beyond rounding,
# and a slowdown of more than a fifth (timing varies from run to run).
ERROR_TOLERANCE = 0.0005
SPEED_TOLERANCE = 1.2

_MARKER = re.compile(r"\[[^\]]*\]")
_WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*")

Word = tuple[str, str]  # (normalised word, speaker)


def _words(turns: list[Turn]) -> list[Word]:
    return [
        (word, turn.speaker)
        for turn in turns
        for word in _WORD.findall(_MARKER.sub(" ", turn.text).lower())
    ]


def _align(reference: list[Word], hypothesis: list[Word]) -> tuple[int, list[tuple[int, int]]]:
    """Word-level edit distance, and the (reference, hypothesis) index pairs it lines up."""
    rows, cols = len(reference) + 1, len(hypothesis) + 1
    cost = [[0] * cols for _ in range(rows)]
    for i in range(rows):
        cost[i][0] = i
    for j in range(cols):
        cost[0][j] = j
    for i in range(1, rows):
        for j in range(1, cols):
            same = reference[i - 1][0] == hypothesis[j - 1][0]
            cost[i][j] = min(
                cost[i - 1][j - 1] + (0 if same else 1),
                cost[i - 1][j] + 1,
                cost[i][j - 1] + 1,
            )
    pairs: list[tuple[int, int]] = []
    i, j = rows - 1, cols - 1
    while i > 0 and j > 0:
        same = reference[i - 1][0] == hypothesis[j - 1][0]
        if cost[i][j] == cost[i - 1][j - 1] + (0 if same else 1):
            pairs.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif cost[i][j] == cost[i - 1][j] + 1:
            i -= 1
        else:
            j -= 1
    return cost[-1][-1], pairs[::-1]


def word_error_rate(reference: list[Turn], hypothesis: list[Turn]) -> float:
    ref = _words(reference)
    errors, _ = _align(ref, _words(hypothesis))
    return errors / len(ref) if ref else 0.0


def speaker_mapping(reference: list[Turn], hypothesis: list[Turn]) -> dict[str, str]:
    """Which reference speaker each output label stands for.

    A label stands for the reference speaker it overlaps most, one label per
    person, so `Speaker 2` can be right without being named.
    """
    ref, hyp = _words(reference), _words(hypothesis)
    _, pairs = _align(ref, hyp)
    together = Counter((hyp[j][1], ref[i][1]) for i, j in pairs)
    mapping: dict[str, str] = {}
    for (label, name), _count in together.most_common():
        if label not in mapping and name not in mapping.values():
            mapping[label] = name
    return mapping


def speaker_error(reference: list[Turn], hypothesis: list[Turn]) -> float:
    """Share of lined-up words given to the wrong speaker."""
    ref, hyp = _words(reference), _words(hypothesis)
    _, pairs = _align(ref, hyp)
    if not pairs:
        return 0.0
    mapping = speaker_mapping(reference, hypothesis)
    wrong = sum(1 for i, j in pairs if mapping.get(hyp[j][1]) != ref[i][1])
    return wrong / len(pairs)


def recognition(config: Config, clips: list[dict[str, list[float]]]) -> dict[str, int]:
    """Plays the clips in order through an empty voice library.

    Each clip maps the reference names of its speakers to their fingerprints.
    Everyone is named after their first clip. Counted: how often a person heard
    before is recognised, and how often a voice gets somebody else's name.
    """
    counts = {"recognised": 0, "heard_again": 0, "wrong_name": 0}
    with tempfile.TemporaryDirectory() as folder:
        voices = VoiceLibrary(Path(folder), config.match_threshold, config.ask_threshold)
        for clip in clips:
            for name, fingerprint in clip.items():
                match = voices.match(fingerprint)
                if name in voices.names():
                    counts["heard_again"] += 1
                    counts["recognised"] += match.certain and match.name == name
                if match.certain and match.name != name:
                    counts["wrong_name"] += 1
            for name, fingerprint in clip.items():
                voices.add(name, fingerprint)
    return counts


def make_reference(
    transcript: Path, recording: Path, references: Path, minutes: float = EXCERPT_MINUTES
) -> Path:
    """A reference folder from a meeting whose audio was kept: about its first minutes.

    The excerpt ends where the first paragraph at or after `minutes` begins, so that
    no paragraph is cut. `reference.md` is Cribe's transcript of it, to be corrected
    by hand (and its `languages` set, `[gsw]` for Swiss German) before it counts.
    """
    meeting = parse(transcript.read_text(encoding="utf-8"))
    later = [turn.start for turn in meeting.turns if turn.start >= minutes * 60]
    cut = later[0] if later else audio_seconds(recording)
    folder = references / transcript.stem
    if folder.exists():
        raise FileExistsError(f"{folder} exists already; a correction there is not overwritten")
    folder.mkdir(parents=True)
    for track in (MIC_TRACK, SYSTEM_TRACK):
        with wave.open(str(recording / track), "rb") as source:
            frames = source.readframes(int(cut * source.getframerate()))
            with wave.open(str(folder / track), "wb") as target:
                target.setparams(source.getparams())
                target.writeframes(frames)
    excerpt = replace(
        meeting,
        end=meeting.start + timedelta(seconds=cut),
        turns=[turn for turn in meeting.turns if turn.start < cut],
        warnings=[],
    )
    (folder / REFERENCE_FILE).write_text(render(excerpt), encoding="utf-8")
    return folder


def run_benchmark(
    references: Path,
    config: Config,
    transcriber: Transcriber,
    speakers: SpeakerModel | None = None,
) -> dict[str, Any]:
    folders = sorted(f for f in references.iterdir() if (f / REFERENCE_FILE).exists())
    if not folders:
        raise RecordingError(f"{references}: no folder with a {REFERENCE_FILE}")

    clips: list[dict[str, Any]] = []
    heard: list[dict[str, list[float]]] = []
    for folder in folders:
        reference = parse((folder / REFERENCE_FILE).read_text(encoding="utf-8"))
        began = time.perf_counter()
        result = transcribe_recording(folder, config, transcriber, speakers)
        output = result.transcript
        took = time.perf_counter() - began
        minutes = audio_seconds(folder) / 60
        names = speaker_mapping(reference.turns, output.turns)
        heard.append(
            {names[label]: fp for label, fp in result.fingerprints.items() if label in names}
        )
        clips.append(
            {
                "name": folder.name,
                "languages": reference.languages,
                "words": len(_words(reference.turns)),
                "wer": word_error_rate(reference.turns, output.turns),
                "speaker_error": speaker_error(reference.turns, output.turns),
                "audio_minutes": minutes,
                "seconds_per_audio_minute": took / minutes if minutes else 0.0,
            }
        )

    def weighted(metric: str, weight: str, chosen: list[dict[str, Any]]) -> float:
        total = sum(clip[weight] for clip in chosen)
        return sum(clip[metric] * clip[weight] for clip in chosen) / total if total else 0.0

    labels = sorted({"+".join(clip["languages"]) for clip in clips})
    return {
        "settings": {
            "model_path": str(config.model_path),
            "language": config.language,
            "whisper_cli": config.whisper_cli,
            "vad_model_path": str(config.vad_model_path),
            "embedding_model_path": str(config.embedding_model_path),
            "speaker_threshold": config.speaker_threshold,
            "match_threshold": config.match_threshold,
            "ask_threshold": config.ask_threshold,
            "speakers_separated": speakers is not None,
        },
        "clips": clips,
        "by_language": {
            label: weighted("wer", "words", [c for c in clips if "+".join(c["languages"]) == label])
            for label in labels
        },
        "total": {
            "wer": weighted("wer", "words", clips),
            "speaker_error": weighted("speaker_error", "words", clips),
            "seconds_per_audio_minute": weighted(
                "seconds_per_audio_minute", "audio_minutes", clips
            ),
        },
        "voices": recognition(config, heard),
    }


def compare(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    """One line per number that got worse from `before` to `after`."""
    rows = [(clip["name"], clip) for clip in before["clips"]] + [("total", before["total"])]
    new = {clip["name"]: clip for clip in after["clips"]} | {"total": after["total"]}
    worse: list[str] = []
    for name, old in rows:
        if name not in new:
            worse.append(f"{name}: missing in the second run")
            continue
        for metric in ("wer", "speaker_error"):
            if new[name][metric] > old[metric] + ERROR_TOLERANCE:
                worse.append(f"{name}: {metric} {old[metric]:.1%} -> {new[name][metric]:.1%}")
        speed = "seconds_per_audio_minute"
        if new[name][speed] > old[speed] * SPEED_TOLERANCE:
            worse.append(f"{name}: {speed} {old[speed]:.1f} -> {new[name][speed]:.1f}")
    was, now = before.get("voices"), after.get("voices")
    if was and now:
        if now["recognised"] * was["heard_again"] < was["recognised"] * now["heard_again"]:
            worse.append(
                f"voices: recognised {was['recognised']} of {was['heard_again']}"
                f" -> {now['recognised']} of {now['heard_again']}"
            )
        if now["wrong_name"] > was["wrong_name"]:
            worse.append(f"voices: wrong name {was['wrong_name']} -> {now['wrong_name']}")
    return worse


def format_table(result: dict[str, Any]) -> str:
    width = max(len(clip["name"]) for clip in result["clips"]) + 2
    width = max(width, 10)
    lines = [f"{'clip':<{width}}{'lang':<8}{'WER':>8}{'speaker':>10}{'s/min':>8}"]
    for clip in result["clips"]:
        lines.append(
            f"{clip['name']:<{width}}{'+'.join(clip['languages']):<8}{clip['wer']:>8.1%}"
            f"{clip['speaker_error']:>10.1%}{clip['seconds_per_audio_minute']:>8.1f}"
        )
    lines.append("")
    for label, wer in result["by_language"].items():
        lines.append(f"{label:<{width}}{'':<8}{wer:>8.1%}")
    total = result["total"]
    lines.append(
        f"{'total':<{width}}{'':<8}{total['wer']:>8.1%}"
        f"{total['speaker_error']:>10.1%}{total['seconds_per_audio_minute']:>8.1f}"
    )
    voices = result["voices"]
    if voices["heard_again"] or voices["wrong_name"]:
        lines.append(
            f"voices heard again: {voices['recognised']} of {voices['heard_again']} recognised,"
            f" {voices['wrong_name']} given a wrong name"
        )
    return "\n".join(lines)


def make_transcriber(config: Config) -> Transcriber:
    return WhisperCpp(
        model_path=config.model_path,
        cli=config.whisper_cli,
        language=config.language,
        vad_model_path=config.vad_model_path,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="cribe-benchmark",
        description="Run the pipeline on reference clips and report error rates and speed.",
    )
    parser.add_argument("references", type=Path, nargs="?", help="folder of reference folders")
    parser.add_argument("--compare", type=Path, nargs=2, metavar=("BEFORE", "AFTER"),
                        help="compare two saved runs; exit 1 if anything got worse")  # fmt: skip
    parser.add_argument("--json", type=Path, help="save the results to this file")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH, help="config file")
    parser.add_argument("--model", type=Path, help="whisper model to use instead of the config's")
    parser.add_argument("--language", help="language setting to use instead of the config's")
    parser.add_argument("--whisper-cli", help="whisper-cli to use instead of the config's")
    parser.add_argument("--embedding-model", type=Path, help="speaker embedding model to use")
    parser.add_argument("--speaker-threshold", type=float, help="speaker clustering threshold")
    parser.add_argument("--match-threshold", type=float, help="voice match threshold")
    parser.add_argument("--user-name", help="name of the mic track's speaker in the references")
    args = parser.parse_args(argv)

    if args.compare:
        before, after = (json.loads(path.read_text(encoding="utf-8")) for path in args.compare)
        worse = compare(before, after)
        print("\n".join(worse) if worse else "nothing got worse")
        return 1 if worse else 0
    if args.references is None:
        parser.error("give a references folder, or --compare BEFORE AFTER")

    try:
        config = load_config(args.config)
        overrides = {
            "model_path": args.model,
            "language": args.language,
            "whisper_cli": args.whisper_cli,
            "embedding_model_path": args.embedding_model,
            "speaker_threshold": args.speaker_threshold,
            "match_threshold": args.match_threshold,
            "user_name": args.user_name,
        }
        config = replace(config, **{k: v for k, v in overrides.items() if v is not None})
        result = run_benchmark(
            args.references, config, make_transcriber(config), make_speaker_model(config)
        )
    except (ConfigError, RecordingError, TranscriberError, SpeakerError) as error:
        print(f"cribe-benchmark: {error}", file=sys.stderr)
        return 1

    print(format_table(result))
    if args.json:
        args.json.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
