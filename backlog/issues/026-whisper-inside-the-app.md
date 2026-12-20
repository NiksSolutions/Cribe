---
title: whisper.cpp inside Cribe.app
status: done
type: afk
blockedBy: []
prd: cribe-v1
---

## What
Cribe.app brings its own whisper.cpp, so a Mac without Homebrew can transcribe.

## Acceptance
- `make whisper` builds a pinned whisper.cpp release (tag and commit checked) into one static program with Metal built in, next to the capture helper; it is skipped when already built.
- `make app-standalone` includes it.
- Cribe uses a whisper-cli from the PATH or Homebrew first, and its own only when there is none.

## Done
Built v1.9.6 (96ec4d98). It uses only macOS's own libraries and the GPU. On 12 minutes of synthetic German speech, M4 Pro: Homebrew's 1.9.1 took 28 s (0.43 % word errors), Cribe's own 35 s (0 %). Hence the order: Homebrew first. The standalone app was built here and its whisper-cli transcribed a German clip. Not tried: the standalone app on a Mac without Homebrew.

Signing with a Developer ID and notarising, so that another Mac opens the app without "Open Anyway", needs an Apple Developer account (99 USD a year) and stays open.
