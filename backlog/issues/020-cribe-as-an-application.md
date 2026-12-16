---
title: Cribe.app - start Cribe like any other application
status: done
type: afk
blockedBy: []
prd: cribe-window
---

## What
`make app` puts Cribe.app into /Applications. Opening it starts the menu bar recorder and shows the window; opening it again brings the window back. macOS asks for the permissions in Cribe's name, not Terminal's.

## Acceptance
- Cribe.app has its own name and icon, no Dock icon for the recorder, and a Dock icon while the window is open.
- Opening the app starts the recorder and shows the window; opening it again shows the window again and starts no second recorder.
- Started from the Finder (no shell environment) the app finds whisper.cpp in Homebrew's folders and reads other programs' output as UTF-8.
- `make app-standalone` builds an app that runs from any folder with Python and all libraries inside, including the recording helper.
- `cribe process <folder>` and `cribe setup` exist, because the app has one program and not the separate commands.

## Done
- Built with py2app. `make app` is the alias form: it runs this folder's code and keeps its signature across code changes, so macOS does not ask for the permissions again after every change. The standalone form is signed anew at every build and has to be allowed again each time.
- Tried here: the app opened with `open` starts the recorder and a window process; a second `open` replaces the window; the standalone app, copied to another folder and run without any environment, passed `setup` and transcribed a German test clip with whisper and speaker separation.
- Two bugs this found, both only with an app started outside a shell: whisper.cpp was not found (PATH), and the first umlaut in whisper's output ended the transcription (no locale, so ASCII).

## Before it was confirmed
Nobody has looked at it: the icon in the Dock and in Spotlight, the name in the permission dialogs, the window opening at start. And a real recording from the app still waits for the screen and system audio permission, which has to be given to Cribe.app anew. On `docs/manual-checklist.md`.

## Not done
- The app is signed ad hoc, not with a Developer ID, and not notarised. Another Mac will refuse it at first start until it is allowed by hand; a managed Mac may refuse it altogether.
- whisper.cpp is not inside the standalone app.
- Start at login is left to macOS's Login Items.

## Confirmed
Niklas used it in a real meeting on 2026-12-16, from Cribe.app with Bluetooth headphones: recording from the menu bar and the window, both tracks in the transcript, speakers named in the window. It works.
