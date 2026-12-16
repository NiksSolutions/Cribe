---
title: Pinned versions, checks on GitHub, verified downloads, clip expiry, less memory
status: done
type: afk
blockedBy: []
prd: cribe-v1
---

## What
Housekeeping from the review that needs no recording: nothing a user sees changes except three things in the window (a checked download, clips that expire, a way to delete a recording that has no transcript).

## Acceptance
- `make setup` installs the exact versions in `constraints.txt`; `make lock` renews the file.
- Every push to `main` runs lint, type check, tests and the helper build on GitHub.
- A downloaded model is installed only if its SHA-256 matches; the Hugging Face files are pinned to a revision.
- Voice clips of unnamed speakers are deleted after `clip_days` (30); the speaker can still be named.
- A recording without a transcript can be deleted from the window, after a confirmation, and never by itself.
- Reading a track for speaker separation holds 4 bytes per sample and nothing larger (about 230 MB per hour instead of roughly 700).

## Done
- Downloads now run through `curl`. Python's own HTTPS failed on this Mac (no certificate store), which the first real download showed; curl trusts what macOS trusts, also behind a company proxy.
- The three small models were downloaded for real through the new code and matched their checksums. The whisper model's checksum comes from Hugging Face's file listing.
- The memory figure is from the code, not measured on a long recording.
