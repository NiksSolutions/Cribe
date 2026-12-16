---
title: Change settings in the window
status: open
type: afk
blockedBy: [013-window-with-meetings]
prd: cribe-window
---

## What
A Settings page shows every setting with its value and a one-line explanation, and saves changes to the config file.

## Acceptance
- Every setting of the config file appears with its current value, its default and an explanation.
- Saving writes a config file that Cribe reads back with the same values; settings equal to their default are not written.
- An invalid value (text where a number belongs, a threshold outside 0 to 1) is refused with a message naming the setting, and nothing is written.
- The page says that changes apply after restarting Cribe.

## Blocked
Written and tested below the surface: the window API and the control channel have automated tests, the page was opened in a browser with a stand-in for the API (light and dark, no script errors), and the real window process starts without errors. Nobody has looked at the real window yet. A person has to run the "Window" section of `docs/manual-checklist.md`.
