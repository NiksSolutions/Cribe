---
title: Name unnamed speakers in the window, with a clip of each voice
status: done
type: afk
blockedBy: [013-window-with-meetings]
prd: cribe-window
---

## What
A meeting with unnamed speakers shows them above the transcript: a play button, a sample sentence and a name field per speaker. Saving renames the speaker in the transcript and stores the voice. A Voices page lists the people Cribe knows and can forget one. Replaces issue 007.

## Acceptance
- The pipeline keeps a clip of up to 8 seconds for each unnamed speaker, taken from their longest stretch of speech; named speakers get none.
- The window shows per unnamed speaker a sample sentence, the candidate name if the match was uncertain, and plays the clip.
- Saving a name does what `cribe name` does, and removes that speaker's clip.
- "Dismiss" removes the pending fingerprints and clips of the meeting; the labels stay as they are.
- The meeting list marks meetings that still have unnamed speakers.
- The Voices page lists known names and forgets one on request.

## Before it was confirmed
Written and tested below the surface: the window API and the control channel have automated tests, the page was opened in a browser with a stand-in for the API (light and dark, no script errors), and the real window process starts without errors. Nobody has looked at the real window yet. A person has to run the "Window" section of `docs/manual-checklist.md`.

In particular unproven: that the clip plays in the macOS web view (it is handed to the page as a WAV data URL).

## Confirmed
Niklas used it in a real meeting on 2026-12-16, from Cribe.app with Bluetooth headphones: recording from the menu bar and the window, both tracks in the transcript, speakers named in the window. It works.
