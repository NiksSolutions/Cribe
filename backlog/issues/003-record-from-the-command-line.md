---
title: Record a meeting from the command line
status: open
type: afk
blockedBy: [001-transcribe-a-recording]
prd: cribe-v1
---

## What
`cribe record` captures the microphone and the system audio as two separate tracks until Ctrl-C, then processes the recording and prints the path of the transcript. Behind it: the native `cribe-capture` helper and the recorder module that starts and stops it.

## Acceptance
- `cribe-capture --out <folder>` records `mic` and `system` as separate tracks until it receives SIGINT or SIGTERM, then closes the files cleanly.
- Audio is written in chunks of a few seconds, so killing the helper loses at most the current chunk.
- The helper exits with a distinct code and a message on stderr when microphone or system-audio permission is missing.
- `cribe record` writes `session.json` (start time), runs the helper, and on stop runs the pipeline and prints the transcript path.
- The recorder is tested with a fake capture helper; no audio hardware is needed for the tests.
- A build script produces the helper binary; the Python side finds it through the config or next to the package.

## Notes
- The helper is Swift (ScreenCaptureKit or a Core Audio process tap); keep it as small as possible, with no logic beyond capture. Check the current macOS API with the docs before writing it.
- The first run triggers the macOS permission prompts; a person has to grant them. Record the manual check in `docs/manual-checklist.md`.
- The pipeline must accept the chunked layout the helper writes.
