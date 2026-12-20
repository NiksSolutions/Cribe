---
title: Global hotkey and a documented config file
status: done
type: afk
blockedBy: [004-menu-bar-start-stop]
prd: cribe-v1
---

## What
A global hotkey toggles Start/Stop (Start still asks for consent). All settings are in one documented config file, and the menu has an item that opens it.

## Acceptance
- The hotkey starts (through the consent question) when idle and stops when recording; it does nothing while processing.
- The hotkey is a config value with a default that does not collide with Teams or macOS shortcuts.
- The config file documents every setting: output folder, user name, model path, language hint, hotkey, keep audio, silence limit, hard cap, match threshold.
- An invalid config produces a message naming the setting, not a crash.
- The README explains installation, permissions, the config file and the transcript format.

## Notes
Which hotkey is an open question in the PRD: pick a default and say so in the README.

## Done
The hotkey came with 025: `ctrl+option+cmd+R` by default (not used by Teams or macOS), a setting, through the consent question, ignored while processing. The settings are documented in the window's Settings page (one line each, with defaults) and in the README, instead of comments in the file; the menu's "Open Cribe" leads there. An invalid value is refused with the setting's name.

