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

## Blocked
The logic is written and tested: a cut-off recording is repaired and transcribed, a failed one keeps its audio and its error, audio is deleted only after the transcript exists (or kept with `keep_audio`), `cribe recordings` lists what is left. The two places the app shows this, the question at launch and the "Process: ..." menu item, have not been looked at by a person; they are on `docs/manual-checklist.md`. It also inherits 003: that a killed helper really leaves usable audio on disk is only tested with files cut off by hand.

Worth knowing:
- Audio is deleted only for folders directly inside `recordings_dir`. `cribe-process` on any other folder never deletes anything.
- A recording that `cribe record` is making in a terminal looks unfinished to the app while it runs. Do not use both at once.
