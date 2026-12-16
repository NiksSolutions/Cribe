---
title: Meeting title in the transcript and its file name
status: done
type: afk
blockedBy: []
prd: cribe-window
---

## What
A meeting can have a title. It is asked for, optionally, with the consent question (menu bar and window), can be set while recording, and can be added or changed on a finished meeting in the window. It goes into the frontmatter's `title:` and the file name: `2026-12-16 1400 Steering Committee.md`.

## Acceptance
- The consent question in the menu bar and in the window has an optional title field; Cancel still records nothing.
- A title given at start or while recording is kept in the recording folder and names the transcript; without one the file name is the date and time as before.
- Characters that break file names or Obsidian links become spaces; a title is at most 80 characters in the file name.
- `title:` is written as a quoted YAML string and read back, also when written by hand (plain or single-quoted).
- Changing the title in the window renames the file, never overwrites another transcript, and moves the unnamed speakers' fingerprints and clips with it.

## Done
Tests cover all of it below the surface. The menu bar's title field (a `rumps.Window`) and the window's fields have not been looked at; on `docs/manual-checklist.md` under "Meeting titles". Renaming a file does not update links to it in Obsidian.
