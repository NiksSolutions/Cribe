---
title: Start and stop from the menu bar, with the consent question
status: done
type: afk
blockedBy: [003-record-from-the-command-line]
prd: cribe-v1
---

## What
A menu bar app with Start and Stop. Start asks "Have all participants agreed to being recorded?" with Yes and Cancel; only Yes starts recording. The icon is red while recording. After Stop the menu shows that Cribe is processing, and a notification appears with the transcript when it is done.

## Acceptance
- Start always shows the consent question; Cancel leaves Cribe idle and records nothing.
- While recording, the icon differs visibly (red) and the menu offers Stop instead of Start.
- After Stop, the menu shows a processing state with progress, and Start is available again when processing is finished or has failed.
- A notification names the transcript file when it is written; clicking the menu item "Open last transcript" opens it.
- The state logic (idle, awaiting consent, recording, processing) lives in the recorder and is tested without a user interface.
- `cribe` (no arguments) or `cribe app` launches the menu bar app.

## Notes
Keep the menu bar layer thin. Check the current state of the menu bar library with the docs before choosing it. The look of the running app is on the manual checklist.

## Before it was confirmed
The state logic is written and tested without a user interface, and the app starts without errors (run for a few seconds, nothing logged). Nobody has looked at it yet, and it cannot record until 003's permissions are granted. A person has to run the "Menu bar app" section of `docs/manual-checklist.md`; until then the consent popup, the red title, the progress line and the notification are unproven.

What differs from the issue text:
- Progress is the current step ("Transcribing your track (1 of 3)"), not a percentage.
- The notification is sent with `osascript`; clicking it does not open the transcript. "Open last transcript" in the menu does.
- The capture helper now also stops when the process that started it ends, so quitting or killing the app can never leave a recording running.

## Confirmed
Niklas used it in a real meeting on 2026-12-16, from Cribe.app with Bluetooth headphones: recording from the menu bar and the window, both tracks in the transcript, speakers named in the window. It works.
