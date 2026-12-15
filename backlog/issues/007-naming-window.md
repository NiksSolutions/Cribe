---
title: Name unknown speakers in a window after the meeting
status: open
type: afk
blockedBy: [004-menu-bar-start-stop, 006-name-and-recognise-voices]
prd: cribe-v1
---

## What
When a transcript has unknown or uncertain speakers, the notification says so ("3 unknown speakers - name them?"). It opens a window with one row per speaker: a play button for a short clip, a sample sentence, and a name field (prefilled with the candidate when the match was uncertain). Saving names them; an empty field leaves the temporary label.

## Acceptance
- The pipeline saves a short clip and a sample sentence per unknown speaker.
- Saving applies the same naming as `cribe name` for each filled row.
- Skipped speakers stay `Speaker N`; the window can be reopened from the menu for the last transcript.
- Clips are deleted together with the recording audio.
- The choice of clip (a long, clean turn of that speaker) is tested without the user interface.

## Notes
The look and feel is on the manual checklist.
