---
title: Delete a meeting, process it again, choose folders and the language from lists
status: done
type: afk
blockedBy: []
prd: cribe-window
---

## What
On a meeting: "Delete …" moves the transcript (and its kept audio) to the Trash, and "Process again" writes a new transcript from kept audio. In Settings, folders and model files have a "Choose …" button, the language is a list, and only the 0-to-1 settings are capped at 1.

## Acceptance
- Delete asks first, moves the transcript and any kept audio to the Trash (not gone for good), and forgets the meeting's unnamed speakers.
- "Process again" shows only when the audio was kept; the new transcript is written next to the old one, which stays.
- Renaming a meeting keeps its kept audio linked.
- Folder and file settings open the macOS chooser; Cancel changes nothing.
- The language is chosen from a list (auto, de, en, fr, it); another code in the file is kept and shown.

## Done
Tested below the surface with a fake Trash, a fake chooser and the control channel. The real Trash call was tried here. Looked at in a browser preview: the meeting's buttons moved to a row under the title, because seven of them squeezed the title. The real chooser dialogs are on `docs/manual-checklist.md`.
