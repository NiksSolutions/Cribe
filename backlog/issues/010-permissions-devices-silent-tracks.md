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
