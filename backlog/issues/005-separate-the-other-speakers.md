---
title: Separate the other speakers on the system track
status: done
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

## Done
- Speaker model: sherpa-onnx (pyannote segmentation 3.0, MIT, plus a 3D-Speaker ERes2Net voice embedding trained on VoxCeleb). No token or licence step, no PyTorch, wheels for Python 3.13. `make models` downloads the files.
- Timestamps: whisper now runs with voice activity detection (silero, also from `make models`), which fixes the wrong turn order found in 001 and 002.
- Measured on a synthetic clip only (two macOS voices, German, 45 seconds): word error rate 0%, speaker error 0%. Real voices, crosstalk and Swiss German are for the references in 012; the embedding model and `speaker_threshold` can be switched from the benchmark's command line for that.
- A whisper segment goes to one speaker as a whole. If one segment spans a quick change of speaker, the second voice's words land with the first. Splitting inside segments (word timestamps) is not done; decide on it when the references show how often it happens.
- Speed: about a minute of speaker separation per hour of audio, on top of whisper.
