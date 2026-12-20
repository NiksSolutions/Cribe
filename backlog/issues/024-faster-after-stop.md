---
title: The transcript sooner after Stop
status: done
type: afk
blockedBy: []
prd: cribe-v1
---

## What
After Stop, the transcript is ready in well under half the time it took before.

## Acceptance
- Speaker separation uses several CPU threads instead of one.
- It runs alongside whisper instead of after it.
- The transcript is the same as before.

## Done
Measured here (M-series Mac, 12 minutes of German speech on the system track):

| | before | after |
|---|---|---|
| whisper alone | 28 s | 28 s |
| speaker separation alone | 147 s | 40 s (8 threads; CoreML was slower, 116 s) |
| whole pipeline | 176 s | 75 s, same 28 paragraphs |

The bottleneck was speaker separation, not whisper, so transcribing during the meeting would not have helped much. If whisper fails, the error now shows only once the speaker separation running alongside has finished.
