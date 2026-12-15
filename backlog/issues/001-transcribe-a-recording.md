---
title: Transcribe a two-track recording into a transcript file
status: open
type: afk
blockedBy: []
prd: cribe-v1
---

## What
`cribe-process <recording folder>` takes a folder with a mic track and a system track and writes one Markdown transcript into the configured output folder. Everything on the mic track is the user (name from the config); everything on the system track is `Speaker 1` for now. This is the thinnest end-to-end path: audio in, PRD-format file out.

## Acceptance
- A recording folder with `mic.wav` and `system.wav` produces `<output folder>/<YYYY-MM-DD HHMM>.md`, named by the recording's start time.
- The frontmatter has `cribe_version: 1`, `date`, `start`, `end`, `duration_min`, `languages`, `speakers` and an empty `title`.
- The body has one paragraph per speaker turn as `**[HH:MM:SS] Name:** text`, ordered by time across both tracks, with consecutive segments of one speaker merged.
- Timestamps are relative to the start of the recording.
- The output folder and the user's name come from a config file; without one, the defaults are `~/Documents/Cribe/transcripts/` and `Me`.
- The tests run without whisper installed, through a fake transcriber behind the transcriber interface.
- With `whisper-cli` and a model present, running the command on a real clip writes a transcript.

## Notes
- Python package managed with `uv`; pin a Python version the later speaker models are likely to support (3.12 or 3.13, not 3.14).
- `whisper-cli` (whisper.cpp, Homebrew) is installed. A `ggml-large-v3-turbo-q8_0.bin` model is at `~/Library/Caches/Freeloop/voice/`; make the model path a config value and do not depend on that cache location by default.
- Recording metadata (start time) lives in a small `session.json` in the recording folder; the recorder writes it from issue 003 on.
- No personal names or paths in code or fixtures.
