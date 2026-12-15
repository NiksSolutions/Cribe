---
title: Separate the other speakers on the system track
status: open
type: afk
blockedBy: [002-benchmark-a-pipeline]
prd: cribe-v1
---

## What
The transcript distinguishes the remote participants: `Speaker 1`, `Speaker 2`, ... instead of one label for the whole system track.

## Acceptance
- A system track with two alternating voices yields two labels, assigned consistently through the transcript.
- Labels are numbered in order of first appearance; the user (mic track) is never one of them.
- Each speaker gets a voice fingerprint (embedding) that the pipeline returns alongside the transcript, for the voice library.
- The speaker model sits behind an interface with a fake for the tests.
- The benchmark's speaker error is reported with the real model on a fixture or sample clip.
- A system track with no speech produces no speakers and no error.

## Notes
Choose the speaker model after checking current docs and which Python version it supports; it must run locally on Apple Silicon. If the model needs a licence acceptance or a token to download, stop and note it in the issue: that part is for a person.
