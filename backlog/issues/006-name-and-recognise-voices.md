---
title: Name a speaker once, recognise them next time
status: open
type: afk
blockedBy: [005-separate-the-other-speakers]
prd: cribe-v1
---

## What
`cribe name <transcript> "Speaker 2" "Anna Meier"` renames the speaker in the written transcript and stores their voice fingerprint. In the next meeting the pipeline labels that voice with the name on its own.

## Acceptance
- Naming rewrites the frontmatter `speakers` list and every turn of that speaker in the file, and nothing else.
- The voice library stores name and fingerprint locally; it stores no audio.
- A later recording with the same voice is labelled with the stored name when the match is above the configured threshold.
- A match below the threshold keeps the temporary label and is listed as uncertain, with the candidate name, in the pipeline's result.
- Naming a second recording of a known person improves, not replaces, their stored fingerprint.
- `cribe voices` lists the stored names; `cribe voices --forget <name>` deletes one.
- The benchmark reports whether people named in one reference are recognised in another.

## Notes
The pipeline has to keep, per transcript, the fingerprints of its temporary speakers (a sidecar file next to the recording data, not in the output folder) so naming can happen later.
