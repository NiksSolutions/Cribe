---
title: Clear errors for missing permissions, device switches and silent tracks
status: open
type: afk
blockedBy: [004-menu-bar-start-stop]
prd: cribe-v1
---

## What
Start fails at once with a clear message and a button to the right System Settings page when a permission is missing. Switching headphones mid-call keeps recording. A track that was silent throughout is processed anyway and flagged in the transcript.

## Acceptance
- Missing microphone or system-audio permission: no recording starts, the message names the missing permission, and a button opens its System Settings page.
- A change of the default input or output device during recording does not end or corrupt either track.
- A track without speech for the whole recording adds `warnings: [mic track silent]` (or `system track silent`) to the frontmatter; the transcript is still written.
- Unclear passages (low transcriber confidence) are written as `[unverständlich]` instead of a guess.
- The warning and the `[unverständlich]` rule are tested through the pipeline with fakes.

## Notes
Permission prompts and device switching are on the manual checklist; they cannot be automated.

## Done so far
- A start that fails for a missing permission names it, and both the menu bar's message and the window have "Open System Settings" to the right page. Tested through the control channel with a fake capture.
- A track without speech all through adds `mic track silent` or `system track silent` to the frontmatter's warnings; the transcript is written. Tested through the pipeline with fakes.
- Unclear passages: whisper.cpp now writes the probability of each token (`-ojf`); a segment whose geometric mean is below `unclear_below` (0.3, a setting) is written as `[unverständlich]`, one mark per stretch. Tested through the pipeline with fakes. Tried here with real whisper: clear German and English speech scores 0.96 to 0.99, but reversed speech (nonsense) still 0.86. Whisper is often confidently wrong, so this catches only what it doubts itself. The threshold needs the Swiss German reference recordings (012): too high, and correct Swiss German would be hidden.

## Still open
- Switching devices during a recording is not tried: on `docs/manual-checklist.md` under "Permissions and devices". The helper follows the default output through ScreenCaptureKit and the chosen input; whether a switch mid-call leaves a gap or ends a track is unknown.

