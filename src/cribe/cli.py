"""Command line entry points."""

import argparse
import json
import subprocess
import sys
import traceback
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

from cribe.config import DEFAULT_CONFIG_PATH, Config, ConfigError, load_config
from cribe.pipeline import RecordingError, process
from cribe.recorder import CaptureError, Recording, start_recording
from cribe.recordings import unfinished_recordings
from cribe.speakers import SpeakerError, SpeakerModel, make_speaker_model
from cribe.transcriber import Transcriber, TranscriberError, WhisperCpp
from cribe.voices import name_speaker, open_library


def _whisper(config: Config) -> WhisperCpp:
    return WhisperCpp(
        model_path=config.model_path,
        cli=config.whisper_cli,
        language=config.language,
        vad_model_path=config.vad_model_path,
    )


def _speakers(config: Config) -> SpeakerModel | None:
    model = make_speaker_model(config)
    if model is None:
        print(
            "cribe: speaker models not found, speakers will not be separated (run: make models)",
            file=sys.stderr,
        )
    return model


def _wait_for_ctrl_c(recording: Recording) -> None:
    try:
        recording.wait()
    except KeyboardInterrupt:
        pass


def record(
    config: Config,
    transcriber: Transcriber,
    wait_for_stop: Callable[[Recording], None] = _wait_for_ctrl_c,
    speakers: SpeakerModel | None = None,
) -> int:
    """Record until told to stop, then write the transcript and print its path."""
    try:
        recording = start_recording(
            config, on_waiting=lambda reason: print(f"Waiting for {reason} ...", file=sys.stderr)
        )
        print("Recording. Press Ctrl-C to stop.", file=sys.stderr)
        wait_for_stop(recording)
        folder = recording.stop()
        print("Transcribing ...", file=sys.stderr)
        path = process(folder, config, transcriber, speakers, open_library(config))
    except (CaptureError, RecordingError, TranscriberError, SpeakerError) as error:
        print(f"cribe: {error}", file=sys.stderr)
        return 1
    print(path)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cribe", description="Local meeting transcription.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH, help="config file")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("app", help="run the menu bar app (the default)")
    commands.add_parser("window", help="open the window: meetings, voices, settings")
    commands.add_parser("record", help="record until Ctrl-C, then write the transcript")
    name = commands.add_parser("name", help="give a numbered speaker in a transcript a name")
    name.add_argument("transcript", type=Path)
    name.add_argument("label", help='the speaker as written in the transcript, e.g. "Speaker 2"')
    name.add_argument("name", help="the person's name")
    again = commands.add_parser("process", help="transcribe a recording folder")
    again.add_argument("recording", type=Path, help="folder with mic.wav and system.wav")
    commands.add_parser("recordings", help="list recordings that have no transcript yet")
    commands.add_parser("setup", help="show what Cribe needs and what is missing")
    voices = commands.add_parser("voices", help="list the people whose voice Cribe knows")
    voices.add_argument("--forget", metavar="NAME", help="delete this person's voice")
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
    except ConfigError as error:
        print(f"cribe: {error}", file=sys.stderr)
        return 1
    if args.command in (None, "app"):
        from cribe.app import run  # imported late: the commands work without the app's libraries

        run(args.config)
        return 0
    if args.command == "window":
        from cribe.window import run as run_window

        run_window(config, args.config)
        return 0
    if args.command == "name":
        try:
            name_speaker(args.transcript, args.label, args.name, config)
        except (ValueError, OSError) as error:
            print(f"cribe: {error}", file=sys.stderr)
            return 1
        return 0
    if args.command == "process":
        return process_main([str(args.recording), "--config", str(args.config)])
    if args.command == "setup":
        from cribe.setup_check import Setup

        setup = Setup(config)
        rows = setup.components()
        for row in rows:
            print(f"{'ok     ' if row['ok'] else 'MISSING'}  {row['title']}: {row['detail']}")
        permissions = setup.permissions()
        for which, state in permissions.items():
            print(f"{'ok     ' if state == 'granted' else 'MISSING'}  {which} permission: {state}")
        complete = all(row["ok"] for row in rows) and set(permissions.values()) == {"granted"}
        return 0 if complete else 1
    if args.command == "recordings":
        for left in unfinished_recordings(config):
            print(f"{left.label}: {left.folder}")
            if left.error:
                print(f"  {left.error}")
        return 0
    if args.command == "voices":
        library = open_library(config)
        if args.forget:
            if not library.forget(args.forget):
                print(f"cribe: no voice stored for '{args.forget}'", file=sys.stderr)
                return 1
            return 0
        print("\n".join(library.names()))
        return 0
    return record(config, _whisper(config), speakers=_speakers(config))


def process_main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="cribe-process",
        description="Transcribe a recording folder (mic.wav and system.wav) into a transcript.",
    )
    parser.add_argument("recording", type=Path, help="folder with mic.wav and system.wav")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH, help="config file")
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
        path = process(
            args.recording, config, _whisper(config), _speakers(config), open_library(config)
        )
    except (ConfigError, RecordingError, TranscriberError, SpeakerError) as error:
        print(f"cribe-process: {error}", file=sys.stderr)
        return 1
    print(path)
    return 0


CRASH_LOG = Path.home() / "Library" / "Logs" / "Cribe" / "crash.log"


def _show_crash(message: str) -> None:
    script = f'display alert "Cribe ran into a problem" message {json.dumps(message)} as critical'
    subprocess.run(["osascript", "-e", script], capture_output=True)


def app_main(
    argv: Sequence[str] | None = None,
    run: Callable[[Sequence[str] | None], int] = main,
    show: Callable[[str], None] = _show_crash,
    log: Path = CRASH_LOG,
) -> int:
    """What Cribe.app runs: `main`, but an unexpected error is written down and explained.

    Without this the app's launcher shows "Launch error" and nothing else.
    """
    try:
        return run(argv)
    except Exception as error:
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("a", encoding="utf-8") as file:
            file.write(f"\n--- {datetime.now():%Y-%m-%d %H:%M:%S}  {' '.join(sys.argv[1:])}\n")
            traceback.print_exc(file=file)
        show(f"{type(error).__name__}: {error}\n\nThe details are in {log}.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
