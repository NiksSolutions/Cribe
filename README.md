# Cribe

Local meeting transcription with named speakers for macOS. Audio and transcripts stay on your Mac.

Design: `backlog/prds/cribe-v1.md`. Work in progress: `backlog/issues/`.

## Setup

Needs Python 3.13, the Swift compiler (`xcode-select --install`) and [whisper.cpp](https://github.com/ggml-org/whisper.cpp): either `brew install whisper-cpp`, or `make whisper` (needs `cmake`), which builds it into Cribe. A whisper.cpp from Homebrew is used first when there is one: on an M4 Pro it was a fifth faster than Cribe's own (28 s against 35 s for 12 minutes), with the same accuracy.

```sh
make setup     # virtual environment in .venv, with the exact versions in constraints.txt
make app       # build Cribe.app and put it in /Applications
```

Then open **Cribe** like any other app: Spotlight, Launchpad, or the Applications folder. Its window opens on the Setup page, which downloads the models and asks for the two permissions. Cribe lives in the menu bar; opening it again brings the window back. To start it at login, add it under System Settings > General > Login Items.

The app from `make app` runs the code in this folder, so the folder has to stay where it is, and changes to the code apply at the next start. `make app-standalone` builds `dist/Cribe.app` with Python and all libraries inside (about 150 MB), for copying to another Mac. whisper.cpp is inside, so that Mac needs nothing from Homebrew. Because the app is not signed by a registered developer, its first start needs a right click > Open (or System Settings > Privacy & Security > Open Anyway).

For development:

```sh
make models    # the models, without the window
make capture   # build the recording helper alone
make check     # linter, type check, tests
```

## Use

Everything is in the app. The same from a terminal:

```sh
.venv/bin/cribe                             # the menu bar app: Start, Stop, Open Cribe (the window)
.venv/bin/cribe window                      # the window alone: meetings, voices, settings
.venv/bin/cribe record                      # record until Ctrl-C, then transcribe
.venv/bin/cribe process <recording folder>  # transcribe a recording again
.venv/bin/cribe setup                       # what Cribe needs, and what is missing
```

Every Start in the menu bar app asks whether all participants have agreed to being recorded; only Yes starts it. The menu bar shows a red dot and a clock for as long as Cribe records.

Cribe captures your microphone and the system audio as two tracks. Wear headphones: on speakers the others end up on your track too. The first run asks for two permissions, microphone and "Screen & System Audio Recording" (macOS has no narrower permission for system audio; Cribe does not keep any picture).

The others on the call appear as `Speaker 1`, `Speaker 2`, ... in order of first appearance. Without the speaker models they are all `Speaker 1` and the transcript carries `warnings: [speakers not separated]`.

### The window

"Open Cribe" in the menu bar opens a window with your past meetings, the speakers still to be named (play a short clip of the voice, type the name), the people Cribe knows, the settings, and the same Start and Stop as the menu bar. Its Setup page shows what Cribe still needs (programs, models, permissions) and fetches the models for you. Settings saved in the window apply from the next recording. It is a local page in a native web view: no web server, nothing leaves the Mac. Closing it never stops a recording.

For naming, Cribe keeps up to 8 seconds of each unnamed speaker's voice in `voices_dir/pending` until you name the speaker or choose "Leave unnamed".

### What stays on disk

Transcripts, the voice library (fingerprints, no audio) and, until you name or dismiss them, short voice clips of unnamed speakers. Clips are deleted after 30 days (`clip_days`). A recording without a transcript is kept until you process it or delete it in the window; Cribe never deletes one by itself. Models downloaded from the Setup page are checked against a known checksum before they are installed.

### Bluetooth headphones

Bluetooth headphones cannot play in full quality while their own microphone is in use: macOS switches them to a call mode, and everything you hear turns dull. So that starting a recording does not do this, Cribe records you through the Mac's built-in microphone whenever the system's input is a Bluetooth headset (`microphone = "auto"`). Settings has the choice of microphone. In a call, the call app usually uses the headset's microphone anyway, and then the headphones are in that mode with or without Cribe.

### When something goes wrong

A recording stops by itself after 15 minutes without sound and after 4 hours at the latest (both are settings; 0 switches one off), and Cribe tells you why. If the recording helper dies during a meeting, Cribe notices, says so, and transcribes what it has. A transcript is never overwritten.

The audio of a recording is deleted once its transcript is written (set `keep_audio = true` to keep it) and never before. If Cribe or the Mac crashes, or transcription fails, the recording stays in `recordings_dir`: the app offers to process it at the next launch and in its menu, and `cribe recordings` lists what is left. `cribe-process <folder>` processes any of them by hand.

Each paragraph of the transcript is one speaker, with the time it starts. A speaker who talks for long gets a new paragraph after a pause of 3 seconds or about 500 characters, each with its own time.

A passage whisper is very unsure of is written as `[unverständlich]` instead of a guess (`unclear_below`, 0.3; 0 switches it off). This catches only what whisper itself doubts: it is often confidently wrong, so a wrong sentence can still look like a sure one. A track without any speech all through, most often a muted microphone, is noted in the frontmatter as `warnings: [mic track silent]` or `system track silent`; the transcript is written anyway.

### Naming speakers

```sh
.venv/bin/cribe name "<transcript>.md" "Speaker 2" "Anna Meier"   # rename in the file, remember the voice
.venv/bin/cribe voices                                            # people Cribe knows
.venv/bin/cribe voices --forget "Anna Meier"
```

A named voice is recognised in later meetings. Cribe stores a fingerprint of the voice (a list of numbers), never audio, in `voices_dir`. A voice that only resembles a known one keeps its number; Cribe does not guess. Name speakers before renaming or moving the transcript file: the voices of its unnamed speakers are filed under its file name.

A recording folder holds `mic.wav` (you) and `system.wav` (everyone else). The transcript is written as `<output_dir>/<YYYY-MM-DD HHMM> <title>.md` and its path is printed.

### Calls, the hotkey and the calendar

When Teams, Zoom, Webex, FaceTime, Slack or a browser (for Google Meet or Teams on the web) starts using the microphone while Cribe is idle, Cribe asks: "A call started in Microsoft Teams. Have all participants agreed to being recorded?" It never records without that Yes. It asks once per call; "Not now" leaves the call alone. Switch it off with `ask_on_calls = false`. A browser counts as soon as any page uses the microphone.

`ctrl+option+cmd+R` starts a recording (through the consent question) and stops it, from any app. Change it with `hotkey` (a letter or digit after any of ctrl, option, cmd, shift), or leave it empty for none. If another app holds the same combination, Cribe's does not work.

With calendar access (Setup page, optional), the consent question offers the title of the calendar event under way, and the event's invitees go into the frontmatter as `invited:` and are offered as names when you name speakers. This works with every calendar the Mac's Calendar app shows; an Outlook calendar only if it is added there (System Settings > Internet Accounts > Microsoft Exchange). Switch it off with `use_calendar = false`.

### Meeting titles

The consent question has a field for the meeting's title; while recording, the window can add or change it, and afterwards "Add title …" on a meeting does. The title goes into the frontmatter (`title:`) and the file name, `2026-12-16 1400 Steering Committee.md`; characters that break file names or Obsidian links (`/ : # [ ] |` and the like) become spaces. Without a title the file is named by date and time alone. Renaming a meeting in the window renames its file and keeps its unnamed speakers; links to the old name in Obsidian are not updated.

## Benchmark

```sh
.venv/bin/cribe-benchmark <references folder> --json run.json
.venv/bin/cribe-benchmark <references folder> --model other.bin --json other.json
.venv/bin/cribe-benchmark --compare run.json other.json   # exit 1 if anything got worse
```

Each reference is a folder with `mic.wav`, `system.wav` and `reference.md`: the transcript in Cribe's format, corrected by hand. The `languages` in its frontmatter label the clip (use `[gsw]` for Swiss German). Reported per clip: word error rate, share of words given to the wrong speaker, and seconds of processing per minute of audio. Keep references outside this repository; they are confidential.

## Config

`~/.config/cribe/config.toml`; every setting is optional.

```toml
output_dir = "~/Documents/Cribe/transcripts"   # where transcripts go
user_name = "Me"                                # your name in the transcript
model_path = "~/Library/Application Support/Cribe/models/ggml-large-v3-turbo.bin"
speaker_threshold = 0.5                         # higher: fewer speakers are told apart
match_threshold = 0.6                           # voice similarity (0 to 1) needed to use a known name
ask_threshold = 0.4                             # below this a voice counts as unknown
voices_dir = "~/Library/Application Support/Cribe/voices"
microphone = "auto"                              # "auto": never a Bluetooth headset's; "default"; or a microphone's name
language = "auto"                               # or "de", "en"
whisper_cli = "whisper-cli"
silence_stop_minutes = 15                       # stop a recording after this much silence; 0: never
max_recording_hours = 4                         # stop a recording after this long; 0: never
clip_days = 30                                  # delete voice clips of unnamed speakers after this; 0: never
keep_audio = false                              # true: keep the audio after transcription
recordings_dir = "~/Library/Application Support/Cribe/recordings"   # audio while it is needed
```
