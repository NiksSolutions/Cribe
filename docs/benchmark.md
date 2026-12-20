# Measuring transcription quality (Swiss German)

Which whisper model and which speaker settings work best can only be told on your own meetings. This takes about an hour, most of it correcting text.

## 1. Record three or four meetings

- In Settings, switch on **Keep the audio** (`keep_audio`) for these meetings. Ask the participants as usual; the audio stays on this Mac.
- Pick meetings that differ: Swiss German, Standard German, some English, three or more speakers.

## 2. Make a reference of each

- In the window, open the meeting and press **Make benchmark reference**. Cribe copies about the first 10 minutes (audio and transcript) to `~/Library/Application Support/Cribe/references/<meeting>/` and opens `reference.md`.
- Correct `reference.md` by hand: every word as it was said, written as Standard German, each paragraph with the right speaker's name. Set `languages:` to `[gsw]` for Swiss German, `[de]` or `[en]`. Leave the times as they are.
- The references hold meeting content: they stay out of the repository and off shared drives.

## 3. Compare

```sh
make model-swissgerman   # once: a Swiss German fine-tune, 574 MB
R="$HOME/Library/Application Support/Cribe/references"
M="$HOME/Library/Application Support/Cribe/models"
.venv/bin/cribe-benchmark "$R" --json /tmp/default.json
.venv/bin/cribe-benchmark "$R" --model "$M/ggml-large-v3-turbo-swissgerman-q5_0.bin" --json /tmp/swiss.json
.venv/bin/cribe-benchmark --compare /tmp/default.json /tmp/swiss.json
```

The table shows word errors and speaker errors per clip and per language, and the time per audio minute. Also worth a run: `--language de` instead of `auto`, and `--speaker-threshold 0.4` / `0.6`.

## Candidate models

| Model | License | Note |
|---|---|---|
| `ggml-large-v3-turbo.bin` (default) | MIT | |
| [Momolio/whisper-large-v3-turbo-swissgerman-ggml](https://huggingface.co/Momolio/whisper-large-v3-turbo-swissgerman-ggml) (`make model-swissgerman`) | MIT, data CC BY 4.0 | Trained on Swiss parliament speech; its author reports 22.1 % → 12.6 % word errors on parliament clips. |
| [Flurin17/whisper-large-v3-turbo-swiss-german](https://huggingface.co/Flurin17/whisper-large-v3-turbo-swiss-german) | CC BY-NC 4.0 | Not for work use: non-commercial. |

A first look, on 12 minutes of synthetic **Standard** German (three sentences read 40 times by macOS's voice): the default made 0.4 % word errors, the Swiss German model 7.9 %, because it dropped whole sentences. That test is artificial and says nothing about Swiss German, but in meetings that mix Swiss and Standard German the comparison has to cover both before the Swiss German model becomes the default.
