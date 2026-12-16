---
title: Do not muffle Bluetooth headphones - choose the microphone
status: done
type: afk
blockedBy: []
prd: cribe-v1
---

## What
Reported from the work Mac: with Bluetooth headphones, starting a recording made everything sound muffled. Cribe opened the system's input, the headset's microphone, and macOS switched the headphones to their call mode. Cribe now avoids a Bluetooth microphone by itself and lets the user choose.

## Acceptance
- With `microphone = "auto"` (the default) and a Bluetooth headset as the system's input, the built-in microphone is recorded instead; with any other input, the system's.
- `"default"` records the system's input whatever it is; a microphone's name records that one, and a name that is not connected falls back to the system's with a warning.
- Settings offers the choice as a list of the microphones there are, Bluetooth ones marked.
- While recording, the window names the microphone in use.

## Before it was confirmed
Written, and tested with a stand-in for the helper. On this Mac the helper lists the real microphones and the transport codes it uses for "built-in" and "Bluetooth" match Apple's headers. Not tried: the switch itself, which needs a Bluetooth headset connected and a recording, so the report from the work Mac is not yet confirmed fixed. On `docs/manual-checklist.md`.

## Confirmed
Niklas used it in a real meeting on 2026-12-16, from Cribe.app with Bluetooth headphones: recording from the menu bar and the window, both tracks in the transcript, speakers named in the window. It works.
