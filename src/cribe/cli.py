"""Command line entry points."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from cribe.config import DEFAULT_CONFIG_PATH, ConfigError, load_config
from cribe.pipeline import RecordingError, process
from cribe.transcriber import TranscriberError, WhisperCpp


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
        transcriber = WhisperCpp(
            model_path=config.model_path, cli=config.whisper_cli, language=config.language
        )
        path = process(args.recording, config, transcriber)
    except (ConfigError, RecordingError, TranscriberError) as error:
        print(f"cribe-process: {error}", file=sys.stderr)
        return 1
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(process_main())
