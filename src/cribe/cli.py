"""Command line entry points."""

import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from cribe.config import DEFAULT_CONFIG_PATH, Config, ConfigError, load_config
from cribe.pipeline import RecordingError, process
from cribe.recorder import CaptureError, Recording, start_recording
from cribe.transcriber import Transcriber, TranscriberError, WhisperCpp


def _whisper(config: Config) -> WhisperCpp:
    return WhisperCpp(
        model_path=config.model_path, cli=config.whisper_cli, language=config.language
    )


def _wait_for_ctrl_c(recording: Recording) -> None:
    try:
        recording.wait()
    except KeyboardInterrupt:
        pass


def record(
    config: Config,
    transcriber: Transcriber,
    wait_for_stop: Callable[[Recording], None] = _wait_for_ctrl_c,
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
        path = process(folder, config, transcriber)
    except (CaptureError, RecordingError, TranscriberError) as error:
        print(f"cribe: {error}", file=sys.stderr)
        return 1
    print(path)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cribe", description="Local meeting transcription.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH, help="config file")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("record", help="record until Ctrl-C, then write the transcript")
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
    except ConfigError as error:
        print(f"cribe: {error}", file=sys.stderr)
        return 1
    return record(config, _whisper(config))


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
        path = process(args.recording, config, _whisper(config))
    except (ConfigError, RecordingError, TranscriberError) as error:
        print(f"cribe-process: {error}", file=sys.stderr)
        return 1
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(process_main())
