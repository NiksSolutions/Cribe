---
title: Cribe window - meetings, speaker naming, settings and record controls in one window
status: open
---

## Problem

Cribe so far is a menu bar item and a set of commands. To read a transcript the user opens a file, to name a speaker he types a command with the exact label, and to change a setting he edits a TOML file. Naming speakers is the step that makes transcripts useful to agents, and it is the least convenient one.

## Solution

"Open Cribe" in the menu bar opens a window with four things:

- **Meetings.** Past transcripts, newest first, with date, duration and speakers. Selecting one shows it, with buttons to open it in the editor or show it in Finder.
- **Speaker naming.** For a meeting with unnamed speakers: per speaker a play button for a short clip, a sample sentence, and a name field, prefilled when Cribe has a candidate. Saving renames the speaker in the transcript and remembers the voice.
- **Settings.** A form for the config file, each setting with a one-line explanation.
- **Recording.** Start and Stop, the recording clock, the processing step, and recordings left unfinished, the same as the menu bar.

## User stories

- As a user, I want to see my past meetings in one list, so that I find a transcript without knowing its file name.
- As a user, I want to hear a voice and type its name, so that naming takes seconds per person.
- As a user, I want to change settings in a form, so that I do not have to know the config file's syntax.
- As a user, I want to start and stop from the window I already have open, and still be asked for consent every time.

## Decisions

1. **pywebview.** A native macOS window showing one local HTML page, driven from Python. Chosen by the user over Qt and Tkinter. The page is loaded from a string: no web server, no port.
2. **The window is its own process**, started by the menu bar app (`cribe window`). The menu bar app keeps owning the recording. Reason: both libraries want the main thread, and a recording must not end because a window was closed.
3. **Files are the interface for everything but recording.** The window reads transcripts, the voice library and the config file through the same Python modules as the commands.
4. **Recording is controlled over a local socket** (a Unix socket in Cribe's support folder, readable by the user only) that the menu bar app listens on. Without the menu bar app the window still works, with the record controls disabled.
5. **Consent stays on every Start.** Started from the window, the window asks the question; started from the menu bar, the menu bar asks.
6. **Clips.** For each unnamed speaker the pipeline keeps up to 8 seconds of their voice next to the pending fingerprints. A clip is deleted when the speaker is named or the unnamed speakers of that meeting are dismissed. This replaces issue 007, which wanted clips deleted with the recording audio: with audio deleted right after transcription there would be nothing to play.
7. **Settings take effect from the next recording**, without a restart: after saving, the window tells the menu bar app to read the config again. A recording that is under way finishes with the settings it started with. (First built as "after a restart"; changed with issue 017.)
8. **Setup is part of the window.** A Setup page shows each program, model and permission Cribe needs, what is lost without it, and a button where Cribe can get it itself (model downloads, building the helper, asking for permissions).
9. **Any speaker can be renamed in a transcript.** Only naming a still numbered speaker teaches Cribe a voice; correcting a name changes the transcript alone. A stored voice is renamed on the Voices page.

## Modules

- **Window API**: one Python class with a method per thing the page can ask for; returns plain data. No user interface inside. Tested directly.
- **Control channel**: server in the menu bar app, client in the window; commands `status`, `start`, `stop`, `retry`.
- **Page**: one HTML file with its styles and script; talks only to the window API.
- **Window shell**: `cribe window`, a few lines of pywebview.

## How it is tested

- Window API: listing and reading transcripts, naming through it, clips present and removed, settings read and saved (and rejected when invalid), file names that try to leave the output folder refused.
- Control channel: status, start, stop and retry against a session with fakes; no server running gives a clear "not running".
- Pipeline: a clip per unnamed speaker, none for named ones.
- Page: opened in a browser with a stand-in for the window API, looked at in light and dark.
- Manual checklist: the real window opened from the menu bar.

## Out of scope

- Editing transcript text in the window.
- Search across transcripts.
- Showing the window without the Python process (a packaged app).
- Live transcript while recording.

## Open questions

- Clips are short recordings of other people kept until someone names or dismisses them. Is a time limit wanted (delete after N days)?
