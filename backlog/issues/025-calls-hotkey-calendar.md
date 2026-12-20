---
title: Ask when a call starts, a global hotkey, the calendar's title and invitees
status: done
type: afk
blockedBy: []
prd: cribe-v1
---

## What
Cribe asks whether to record when a call app starts using the microphone. A system-wide hotkey starts and stops. With calendar access, the consent question offers the event's title, and its invitees go into the transcript and are offered as names.

## Acceptance
- The helper's watch mode reports which apps use a microphone and presses of the hotkey; it ends with its parent.
- A call in Teams, Zoom, Webex, FaceTime, Slack or a browser starts the consent question once per call, only while idle; `ask_on_calls` switches it off.
- The hotkey (`ctrl+option+cmd+R`, a setting, empty for none) toggles Start (with consent) and Stop, and a changed hotkey applies without a restart.
- Calendar access is optional and asked only on the Setup page; a start never waits for a question.
- The title of the event under way is offered in both consent questions; the invitees are noted with the recording, written as `invited:` and offered when naming speakers.

## Done
Tested below the surface: the call rule, the watcher with a stand-in helper, the calendar lookup, the invitees through recorder, pipeline and transcript. Tried here: the helper builds, `--check` reports the calendar, `--calendar-now` asks nothing without access, and the audio process list reads bundle IDs and running state (a playing `say` showed as running). Not tried: a real call, the hotkey, and a real calendar event; nothing here could open the microphone or press keys without a person's permission. All on `docs/manual-checklist.md` under "Calls, hotkey and calendar".
