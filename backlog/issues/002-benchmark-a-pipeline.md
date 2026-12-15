---
title: Benchmark the pipeline against reference transcripts
status: open
type: afk
blockedBy: [001-transcribe-a-recording]
prd: cribe-v1
---

## What
`cribe-benchmark <references folder>` runs the pipeline on each reference clip and prints a table: word error rate per clip and per language, the share of words attributed to the wrong speaker, and processing time per minute of audio. It is the tool that decides the models.

## Acceptance
- A reference is a folder with the two tracks and a hand-corrected transcript in Cribe's own format.
- Word error rate is computed on normalised text (case, punctuation) and matches hand-calculated values on a fixture.
- Speaker error is the share of reference words whose speaker differs in the output, after mapping temporary labels (`Speaker 2`) to the best-fitting reference names.
- Processing time per minute of audio is reported per clip.
- `--json` writes the results to a file so two runs can be compared; `cribe-benchmark --compare a.json b.json` shows what got worse.
- Transcription model and settings can be switched from the command line, so candidates can be compared without code changes.
- Tests run on tiny fixtures with the fake transcriber.

## Notes
The references themselves come from issue 012 (human). Voice-library recognition across meetings is added to the report in issue 006.
