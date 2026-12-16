---
title: Four ways to lose or damage a meeting, closed
status: open
type: afk
blockedBy: []
prd: cribe-v1
---

## What
Found in a review of the application:
1. A capture that died went unnoticed: the app kept showing a running recording.
2. A forgotten recording never stopped.
3. A start that waited for a permission could not be cancelled.
4. Writing a transcript replaced an existing file of the same name.

## Acceptance
- A capture that ends by itself is noticed within seconds: what was recorded is transcribed, and the app says when and why the recording ended.
- A recording stops by itself after the configured minutes of silence and after the configured hours, with a notification; 0 switches a limit off.
- While Cribe is starting, the button reads Cancel, in the menu bar and in the window; cancelling leaves no recording folder and shows no error.
- A transcript is never overwritten: a second one for the same minute is written as `... (2).md`.

## Blocked
All four are written and covered by automated tests with fakes. None could be tried with the real capture helper, which cannot record on this Mac until the screen and system audio permission is granted. On `docs/manual-checklist.md`.
