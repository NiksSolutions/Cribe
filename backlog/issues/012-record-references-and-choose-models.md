---
title: Record reference meetings and choose the models
status: open
type: human
blockedBy: [002-benchmark-a-pipeline, 003-record-from-the-command-line]
prd: cribe-v1
---

## What
Three or four real meetings are recorded with consent (Swiss German, Standard German, some English; three or more speakers). For a 10-minute excerpt of each, the transcript is corrected by hand. The benchmark then compares whisper `large-v3-turbo` with at least one Swiss German fine-tune, and the speaker model's settings; the winners become the defaults.

## Acceptance
- The references are stored outside the repository (they are confidential) in the layout the benchmark expects.
- A benchmark run per candidate is saved as JSON, and the comparison is summarised in `docs/model-choice.md` without meeting content.
- The default model and settings in the config are the ones that won.
- The PRD's open question "Which models?" is closed.

## Notes
Needs a person: consent of the participants, the recordings, and about 40 minutes of hand-correction. Keep audio (`keep_audio = true`) for these meetings. Also the moment to settle the other open questions: keep or delete audio by default, and whether any client forbids recording.

## Prepared
Everything but the recordings and the corrections: "Make benchmark reference" in the window (about the first 10 minutes of a meeting with kept audio, ending at a paragraph, into `~/Library/Application Support/Cribe/references/`), `make model-swissgerman` (a pinned, checked Swiss German fine-tune that may be used at work), and the steps in `docs/benchmark.md`. A first, artificial check found the Swiss German model dropping sentences of Standard German speech; see there.

