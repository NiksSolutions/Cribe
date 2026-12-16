---
title: Setup, errors, renaming and live settings in the window
status: open
type: afk
blockedBy: [013-window-with-meetings, 015-settings-in-the-window, 016-record-from-the-window]
prd: cribe-window
---

## What
The window covers what a user otherwise needs Terminal, the config file or the menu bar's alerts for: a Setup page, failures shown next to the record button, renaming any speaker, and settings that apply without a restart and show their defaults.

## Acceptance
- Setup lists the whisper program, the four models and the recording helper, each as present or missing with what is lost without it.
- A missing model at its default path can be downloaded from the page, with progress; a failed download is reported and leaves no file.
- A model path the user set himself is never downloaded to; the page points to Settings.
- Setup shows the state of the microphone and the screen and system audio permission, can make macOS ask, and opens the right System Settings page.
- The Setup tab is marked while something is missing, and a first start with nothing recorded opens on it.
- A failed start or a failed transcription is shown in the window until the next start.
- Any speaker of a transcript can be renamed; renaming a numbered speaker also stores the voice; a stored voice can be renamed on the Voices page.
- Saving settings applies them from the next recording without a restart; during a recording they wait until it has finished.
- Each setting shows its default and can be reset to it.

## Notes
Left for later: starting Cribe without Terminal (needs a packaged app), file choosers for path settings, a choice instead of a text field for the language, meeting titles, deleting a meeting.

## Blocked
The logic has automated tests and the page was checked in a browser against this Mac's real setup state (whisper model missing, microphone allowed, screen recording not yet). Not looked at in the real window, and two things cannot be tried without a person: "Ask now" (macOS shows its question) and a real 1.6 GB download. They are on `docs/manual-checklist.md`.
