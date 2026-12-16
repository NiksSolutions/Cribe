---
title: A window that lists and shows past meetings
status: done
type: afk
blockedBy: []
prd: cribe-window
---

## What
`cribe window`, and "Open Cribe" in the menu bar, open a window. It lists the transcripts in the output folder, newest first, and shows the selected one with its speakers and turns.

## Acceptance
- The list shows date, start time, duration and speakers of every Cribe transcript in the output folder, newest first; other Markdown files are ignored.
- Selecting a meeting shows its turns with time and speaker.
- "Open in editor" and "Show in Finder" act on the transcript file.
- A file name that points outside the output folder is refused.
- An empty output folder shows a hint instead of an empty list.
- The menu bar has "Open Cribe"; it starts the window as its own process.

## Before it was confirmed
Written and tested below the surface: the window API and the control channel have automated tests, the page was opened in a browser with a stand-in for the API (light and dark, no script errors), and the real window process starts without errors. Nobody has looked at the real window yet. A person has to run the "Window" section of `docs/manual-checklist.md`.

"Open Cribe" replaces a window that is already open with a new one, so that it always comes to the front.

## Confirmed
Niklas used it in a real meeting on 2026-12-16, from Cribe.app with Bluetooth headphones: recording from the menu bar and the window, both tracks in the transcript, speakers named in the window. It works.
