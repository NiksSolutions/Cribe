# Cribe

Local meeting transcription with named speakers for macOS. Audio and transcripts stay on your Mac.

Design: `backlog/prds/cribe-v1.md`. Work in progress: `backlog/issues/`.

## Setup

Needs Python 3.13 and [whisper.cpp](https://github.com/ggml-org/whisper.cpp) (`brew install whisper-cpp`) with a ggml model.

```sh
make setup   # virtual environment in .venv
make check   # linter, type check, tests
```

## Use

```sh
.venv/bin/cribe-process <recording folder>
```

The folder holds `mic.wav` (you) and `system.wav` (everyone else). The transcript is written as `<output_dir>/<YYYY-MM-DD HHMM>.md` and its path is printed.

## Config

`~/.config/cribe/config.toml`; every setting is optional.

```toml
output_dir = "~/Documents/Cribe/transcripts"   # where transcripts go
user_name = "Me"                                # your name in the transcript
model_path = "~/Library/Application Support/Cribe/models/ggml-large-v3-turbo.bin"
language = "auto"                               # or "de", "en"
whisper_cli = "whisper-cli"
```
