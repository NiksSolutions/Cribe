---
title: Cribe v1 - local meeting transcription with named speakers for macOS
status: open
---

## Problem

Niklas spends his working day in Teams meetings, mostly in Standard German and Swiss German, sometimes in English. What was said is lost unless he types notes while talking. His agents (for example the Obsidian `create-meeting` skill) can turn a transcript into notes, decisions and tasks, but there is no transcript to give them: the meetings are confidential client work, so the audio must not leave his Mac, and a transcript without names ("Speaker 2 will send the schema") is not something an agent can act on.

## Solution

Cribe is a menu bar app. Niklas presses Start (or a hotkey), confirms that everyone has agreed to be recorded, and the icon turns red. Cribe records his microphone and the system audio as two separate tracks. When he presses Stop, Cribe transcribes the meeting locally, works out who said what, and writes one Markdown file into a folder he chose. Voices it does not know yet are shown in a small window with a short clip each; he types a name once and Cribe recognises that person in later meetings.

Cribe ends at the transcript file. Summaries, notes and tasks are the job of whatever agent reads it.

## User stories

- As a meeting participant, I want to start and stop recording with one click or a hotkey, so that I do not fiddle with a tool during a call.
- As a meeting participant, I want to be asked on every Start whether all participants have agreed, so that I never record someone by accident.
- As a meeting participant, I want to always see when Cribe is recording, so that I trust it is not listening otherwise.
- As a reader of the transcript, I want every passage labelled with a real name and a timestamp, so that an agent can say who committed to what and I can check it.
- As a participant in recurring meetings, I want to name a voice once and have it recognised from then on, so that naming costs me almost nothing.
- As a Swiss German speaker, I want dialect written as Standard German text, so that the transcript is readable and searchable.
- As someone handling client data, I want audio and transcripts to stay on my Mac, so that I can use Cribe for confidential meetings.
- As a user, I want a crash, a closed lid or a forgotten Stop not to cost me the meeting, so that I can rely on Cribe for important calls.
- As an agent builder, I want a plain, versioned Markdown format in a folder I choose, so that any tool can read it without knowing Cribe.

## Decisions

1. **Personal and local.** Built and tested for one user on one Mac (Apple Silicon). Nothing is sent to a cloud service. Reason: confidential work meetings.
2. **Transcript only.** Cribe writes the transcript and nothing else; no summary, title or action items. Reason: keep it small and not tied to one person's workflow.
3. **Generic by design.** No Obsidian, project or personal names in the code; the output folder is configurable (default `~/Documents/Cribe/transcripts/`); settings live in a config file. Reason: a later rollout to others stays possible at almost no cost now.
4. **macOS only in v1.** No installer, licensing or multi-user features.
5. **Manual Start/Stop** from a menu bar app and a global hotkey. The icon is red while recording; there is no hidden mode. No automatic meeting detection. Reason: detection is fragile, and a deliberate action builds trust.
6. **Two tracks.** The microphone (always the user) and all system audio (everyone else), captured with native macOS APIs. No virtual audio driver. Headphones are the supported setup. Reason: the mic track identifies the user with certainty, so speaker separation only has to split the others.
7. **Record now, process on Stop.** Audio is written to disk in chunks while recording. Transcription and speaker separation run over the whole recording after Stop, with progress in the menu bar and a notification when done. Reason: batch is more accurate than streaming and leaves the laptop free during the call.
8. **Audio is deleted after a transcript was written**, with a config option to keep it. Proposed during grilling and not objected to; see Open questions.
9. **Local voice library.** Unknown speakers get a temporary label (`Speaker 2`). After processing, a window shows a clip and a sample sentence per unknown speaker; the user names or skips them. Cribe stores a voice fingerprint (an embedding, not audio) per named person and matches it in later meetings above a confidence threshold; below it, Cribe asks instead of guessing. Reason: a wrong name is worse than no name.
10. **Languages:** Standard German and Swiss German mostly, sometimes English, detected automatically. Swiss German is written as Standard German. English stays English; nothing is translated.
11. **The model is chosen by a benchmark on the user's own recordings**, built before the app. Reason: Swiss German quality is the largest risk; if no local model is good enough, nothing else matters.
12. **Output format:** one Markdown file per meeting, named by start time (`2026-12-15 1400.md`). Frontmatter: `cribe_version`, `date`, `start`, `end`, `duration_min`, `languages`, `speakers`, `title` (left empty), `warnings` when there are any. Body: one paragraph per speaker turn, `**[HH:MM:SS] Name:** text`, timestamps relative to the start of the recording, consecutive sentences of one speaker merged, unclear passages marked `[unverständlich]`. Naming a speaker later rewrites the file.
13. **Stack:** Python for the app and the pipeline. Transcription with whisper.cpp (`whisper-cli`, already installed; `large-v3-turbo` is the first candidate). Speaker separation and voice fingerprints with a separate Python model, chosen in the benchmark. The user does not work in Swift.
14. **Capture helper.** One small native binary, `cribe-capture`, records both tracks until told to stop; Python starts and stops it like any CLI tool. Reason: system audio needs native macOS APIs; a virtual driver breaks volume keys and silently records nothing when the output device changes.
15. **Never lose a meeting silently.**
    - Crash: audio is in chunks; the next launch offers to process the unfinished recording.
    - Forgotten Stop: automatic stop after 15 minutes of silence on both tracks; hard cap at 4 hours.
    - Sleep: recording pauses, resumes on wake, and the transcript carries a marker such as `[Aufnahme pausiert 14:32-14:40]`.
    - Device switch mid-call: the helper follows the current default devices.
    - Missing permission: Start fails at once with a clear message and a button to the right System Settings page.
    - A track silent throughout: processed anyway, with a warning in the frontmatter.
    - Processing failure: the audio is kept, the error is shown, and Retry is offered.
16. **Consent popup on every Start:** "Have all participants agreed to being recorded?" with Yes and Cancel. Recording starts only on Yes. No snooze.

## Modules

- **Capture helper** (`cribe-capture`): native; in: two output paths and a stop signal; out: chunked audio for mic and system.
- **Pipeline** (`cribe-process`): a Python CLI; in: a recording folder, the voice library, the config; out: the transcript file and a list of unknown speakers. Contains transcription, speaker separation, voice matching and the merge of both tracks.
- **Transcript format**: reads and writes the Markdown file; renames a speaker in an existing file.
- **Voice library**: stores names and fingerprints; matches a fingerprint to a name or to nobody.
- **Recorder**: session state (idle, recording, processing), chunk recovery, automatic stop, sleep markers. No user interface.
- **Menu bar app**: Start/Stop, hotkey, consent popup, progress, notifications, naming window. A thin layer over the recorder and the pipeline.
- **Benchmark**: runs the pipeline on reference clips and reports the numbers below.

## How it is tested

1. **Benchmark (built first).** Three or four real meetings recorded with consent, covering Swiss German, Standard German and some English with three or more speakers. For a 10-minute excerpt of each, the user corrects the transcript by hand once. The benchmark reports word error rate per language, the share of speech attributed to the wrong speaker, whether people named in one meeting are recognised in the next, and processing time per minute of audio. A change to a model or the pipeline is accepted only if these do not get worse.
2. **Automated tests** from the public interface of each module, on short fixture clips and with the models replaced by fakes where needed:
   - Transcript format: frontmatter fields, turn merging, timestamps, the `[unverständlich]` and pause markers, renaming a speaker in a written file.
   - Voice library: a known voice is matched, an unknown one is not, a match below the threshold is reported as uncertain.
   - Pipeline: two tracks in, one correctly ordered transcript out; the mic track is always the user; a silent track produces a warning; a failing transcriber keeps the audio.
   - Recorder: recovery from leftover chunks, stop after 15 minutes of silence, the 4-hour cap, sleep markers, no recording without consent.
3. **Manual checklist** for the capture helper and the menu bar app: permission prompts, switching headphones mid-recording, lid close and wake, the consent popup, the hotkey, automatic stop, the naming window.

## Out of scope

- Live transcription or captions during the meeting.
- Automatic meeting detection.
- Summaries, action items, titles or any LLM step.
- Calendar integration (meeting title, participant list).
- Filtering system audio per app.
- Use without headphones, and echo cancellation.
- Windows and Linux.
- Installer, automatic updates, licensing, accounts.
- Consent handling for the voice fingerprints of other people's users (biometric data under GDPR and the Swiss nDSG); needed before any rollout.
- Cloud or API transcription.
- Editing the transcript inside Cribe, other than naming speakers.
- Translation.

## Open questions

- **Keep or delete audio by default?** Delete after a successful transcript was proposed and not objected to, but never explicitly confirmed.
- **Which models?** The transcription model (whisper `large-v3-turbo` against a Swiss German fine-tune) and the speaker model are decided by the benchmark, which needs the user's recordings and hand-corrected references.
- **Which hotkey?** Not discussed; it will be configurable with a default.
- **Recording policy.** Whether the employer or individual clients forbid recording or transcribing meetings was asked and not answered.
- **Python version.** The Mac has Python 3.14 and 3.13; speaker models may need an older one. To be checked when the pipeline is set up.
