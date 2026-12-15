---
title: Do not lose a meeting to a crash or a failed transcription
status: open
type: afk
blockedBy: [004-menu-bar-start-stop]
prd: cribe-v1
---

## What
If Cribe or the Mac dies during a recording, the next launch offers to process what was recorded. If processing fails, the audio stays, the error is shown, and the menu offers Retry. Audio is deleted only after a transcript was written.

## Acceptance
- A recording folder without a finished marker is found at launch and offered for processing ("Unfinished recording from 14:00 - process it?").
- Processing a recovered recording yields a transcript of everything up to the last complete chunk.
- When the transcriber fails, no audio is deleted, the menu shows the error and a Retry item, and Retry processes the same recording.
- After a successful transcript the audio is deleted by default; with `keep_audio = true` in the config it is kept.
- `cribe recordings` lists unfinished and failed recordings on the command line; `cribe-process` can be pointed at any of them.

## Notes
Delete-by-default is an open question in the PRD; keep it a single config value.
