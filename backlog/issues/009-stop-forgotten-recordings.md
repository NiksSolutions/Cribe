---
title: Stop forgotten recordings and mark sleep pauses
status: open
type: afk
blockedBy: [004-menu-bar-start-stop]
prd: cribe-v1
---

## What
A recording stops by itself after 15 minutes of silence on both tracks, and at the latest after 4 hours. If the Mac sleeps, recording pauses and resumes on wake, and the transcript shows the gap.

## Acceptance
- 15 minutes of silence on both tracks stops the recording and starts processing; the trailing silence is not transcribed.
- A recording is stopped after 4 hours regardless of content.
- Both limits are config values.
- A sleep during recording leaves a marker in the transcript at the right place, in the form `[Aufnahme pausiert 14:32-14:40]`.
- Timestamps after a pause stay relative to the recording start in recorded time, and the frontmatter `end` is the real clock end.
- A notification tells the user when Cribe stopped by itself, and why.
- The limits are tested with a fake clock and a fake level meter, not with real waiting.

## Notes
The helper has to report audio levels (or the recorder reads them from the chunks) and sleep/wake times.
