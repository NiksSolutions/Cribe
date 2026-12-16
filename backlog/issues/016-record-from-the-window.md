---
title: Start, stop and follow a recording from the window
status: done
type: afk
blockedBy: [013-window-with-meetings]
prd: cribe-window
---

## What
The window shows whether Cribe is idle, recording (with clock) or processing (with the current step), and has a Start/Stop button. Start asks "Have all participants agreed to being recorded?" in the window. Unfinished recordings can be processed from here.

## Acceptance
- The menu bar app answers `status`, `start`, `stop` and `retry` on a local socket only the user can open.
- The window shows state, clock and processing step within about a second of a change.
- Start from the window asks the consent question every time; Cancel starts nothing.
- A finished transcript appears in the meeting list without reopening the window.
- Without the menu bar app running, the record controls are disabled and say why.
- A start or stop in the wrong state is ignored, as in the menu bar.

## Before it was confirmed
Written and tested below the surface: the window API and the control channel have automated tests, the page was opened in a browser with a stand-in for the API (light and dark, no script errors), and the real window process starts without errors. Nobody has looked at the real window yet. A person has to run the "Window" section of `docs/manual-checklist.md`.

## Confirmed
Niklas used it in a real meeting on 2026-12-16, from Cribe.app with Bluetooth headphones: recording from the menu bar and the window, both tracks in the transcript, speakers named in the window. It works.
