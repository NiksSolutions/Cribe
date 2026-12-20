# Manual checklist

What the automated tests cannot check: audio hardware, macOS permissions and the look of the app. Run it after changes to the capture helper or the menu bar app.

## Capture helper

Build it with `make capture`, then run `.venv/bin/cribe record` from the terminal you normally use.

- [ ] First run: macOS asks for the microphone, then for screen and system audio recording. `cribe record` prints what it is waiting for. After granting both (macOS may ask you to restart the terminal), it prints "Recording".
- [ ] Play a video and talk for half a minute with headphones on, then press Ctrl-C. A transcript path is printed. Your words are under your name, the video's under `Speaker 1`.
- [ ] The two files in the recording folder (`~/Library/Application Support/Cribe/recordings/<start>/`) have the same length, and `mic.wav` does not contain the video's sound.
- [ ] Something said 20 seconds in has a timestamp close to `00:00:20` on both tracks.
- [ ] Deny the microphone in System Settings > Privacy & Security: `cribe record` stops at once and names the microphone permission. Same for screen and system audio recording.
- [ ] Kill the helper during a recording (`pkill -9 cribe-capture`): both files still hold the audio up to the last few seconds.

## Menu bar app

Start it with `.venv/bin/cribe`.

- [ ] "Cribe" appears in the menu bar. The menu shows "Start recording", "Ready", a greyed-out "Open last transcript" and "Quit Cribe".
- [ ] Start recording asks "Have all participants agreed to being recorded?" with Yes and Cancel. Cancel: nothing changes, and no new folder appears in the recordings folder.
- [ ] Yes: the title turns into a red dot with a running clock, and the menu offers "Stop recording".
- [ ] Stop recording: the title shows the hourglass, the status line names the step (1 of 3 to 3 of 3), and Start is greyed out until it is done.
- [ ] When it is done a notification names the transcript, and "Open last transcript" opens it.
- [ ] Start a second recording right after: the consent question comes again.
- [ ] With the whisper model path set to a file that does not exist, Stop ends in an error message and Start works again afterwards.
- [ ] Quit Cribe during a recording: no `cribe-capture` process is left (`pgrep cribe-capture`). The same after `kill -9` of the app.
- [ ] Kill the app during a recording (`pkill -9 -f "cribe"`), start it again: it asks "Unfinished recording from ... - process it?". Process writes a transcript of everything up to the last few seconds.
- [ ] Answer Later instead: the menu keeps an item "Process: Unfinished recording from ...", and it works.
- [ ] After a failed transcription (wrong model path) the menu offers "Process: Recording from ... (failed)". Fix the path, restart the app, use the item: the transcript is written and the recording folder is gone.
- [ ] After a normal recording the recording folder is gone; with `keep_audio = true` it stays.

## Window

Open it with "Open Cribe" in the menu bar (or `.venv/bin/cribe window`).

- [ ] The window shows the meetings on the left, newest first, and the selected transcript on the right; it follows the system's light or dark appearance.
- [ ] "Open in editor" and "Show in Finder" work.
- [ ] A meeting with unnamed speakers shows "Who is this?". The play button plays the voice. Typing a name and Save renames the speaker in the transcript below and in the file, and the "unnamed" badge counts down.
- [ ] "Leave unnamed" removes the panel; the folder `voices/pending` holds nothing for that meeting any more.
- [ ] Voices lists the people named so far; Forget removes one.
- [ ] Settings: change your name and Save: the next transcript uses the new name, without a restart. A threshold of 2 is refused with a message. Each setting shows its default; Reset appears once a value differs.
- [ ] Start recording in the window asks the consent question; Cancel does nothing; Yes turns the menu bar red too. Stop in either place stops both.
- [ ] While the transcript is written the window names the step; when it is done the new meeting appears and is selected.
- [ ] With the menu bar app quit, `cribe window` still opens; the record button is greyed out and says the recorder is not running.
- [ ] Closing the window during a recording does not stop the recording.
- [ ] Setup: every program, model and permission has a tick or an exclamation mark that matches reality. The Setup tab carries a dot while something is missing.
- [ ] Setup: Download on a missing model shows a rising percentage and ends with a tick.
- [ ] Setup: "Ask now" makes macOS ask for the missing permission; "Open System Settings" opens the right page.
- [ ] With the whisper model missing, record and stop: the reason appears in red under the record button and stays until the next start.
- [ ] "Rename speaker ..." in a meeting changes the name in the transcript and the file. On the Voices page, Rename changes a stored name.

## Recordings that end without Stop

- [ ] During a recording, `pkill cribe-capture`: within a few seconds the app leaves the red state, says that the recording ended by itself, and writes the transcript of what was recorded.
- [ ] Set `silence_stop_minutes` to 1 in Settings, start a recording, stay silent with nothing playing: after about a minute Cribe stops, notifies you why, and writes the transcript. With a normal call or a video running it keeps recording.
- [ ] Revoke the microphone permission, press Start: while Cribe waits, the button reads Cancel; Cancel returns to Ready without an error and without a new recording folder.
- [ ] Record twice within the same minute: the second transcript is named `... (2).md` and the first is untouched.
- [ ] With an unfinished recording present, "Delete it instead" under the record button asks for confirmation and then removes it; Cancel keeps it.

## Cribe.app

After `make app`.

- [ ] Cribe is found in Spotlight and Launchpad with its blue wave icon.
- [ ] Opening it puts "Cribe" in the menu bar and shows the window. The recorder has no Dock icon; the window has one, called Cribe.
- [ ] Opening Cribe again while it runs brings the window back; the menu bar shows one Cribe, not two.
- [ ] On Setup, "Ask now" makes macOS ask for the microphone and for screen and system audio recording in the name of Cribe (not Terminal, not Python).
- [ ] A recording started from the app ends in a transcript, with umlauts intact.
- [ ] Quit Cribe in the menu bar closes the window too.

## Bluetooth headphones

- [ ] With Bluetooth headphones as the Mac's input and output, play music and start a recording: the music keeps its full sound, and the window says "MacBook Pro Microphone and system audio".
- [ ] Settings > microphone lists the headset marked "(Bluetooth)". Choosing it and recording again makes the music dull (that is macOS, and shows the setting is obeyed).
- [ ] The transcript of the first recording has your words under your name.
- [ ] On a Mac without whisper.cpp, Setup shows "Transcription program" as missing with "Install with Homebrew" (or, without Homebrew, how to get it). After installing, "Process: Recording from ... (failed)" under the record button transcribes a recording made before.

## Meeting titles

- [ ] Start from the menu bar: the consent question has a title field. Type "Title test", Yes, record a few words, Stop: the transcript is `<date> <time> Title test.md` with `title: "Title test"`.
- [ ] Start from the window: same, with the title field in the question.
- [ ] While recording, the window offers "Add a meeting title …"; a title set there names the transcript.
- [ ] On a meeting, "Add title …" / "Rename meeting …" renames the file; the list shows the title, and unnamed speakers can still be named with their clips.

## Permissions and devices

- [ ] Revoke the microphone permission and let a start fail: the menu bar's message has "Open System Settings", and it opens Privacy & Security > Microphone. The window shows the same button under the error. Same for screen and system audio recording.
- [ ] During a recording, switch the output from the speakers to headphones and back, and the input too (connect and disconnect a headset): the recording goes on, and both tracks have sound before and after the switch.
- [ ] Record a call with your microphone muted in the call app: the transcript says `warnings: [mic track silent]` only if Cribe's own microphone heard nothing (the call app's mute does not mute the Mac's microphone).

## Window extras

- [ ] Settings: "Choose …" next to a folder opens the macOS folder dialog in that folder; picking one fills the field, Cancel changes nothing. Same for a model file.
- [ ] A meeting: "Delete …" asks, then the transcript is in the Finder's Trash and gone from the list. Put back from the Trash, it appears again.
- [ ] With `keep_audio` on, record a short meeting: it offers "Process again", which writes a second transcript next to the first.

## Calls, hotkey and calendar

- [ ] Join a Teams test call (or start a Zoom/FaceTime call) while Cribe is idle: within a few seconds the consent question says "A call started in Microsoft Teams". "Not now": no further question during this call. Next call: asked again.
- [ ] The same in a browser with Google Meet or Teams on the web.
- [ ] While recording or writing a transcript, a call starting asks nothing.
- [ ] `ctrl+option+cmd+R` in any app: the consent question; Yes records. Pressed again: stops. While the transcript is written: nothing happens.
- [ ] Settings: change the hotkey to `ctrl+option+cmd+K`, save: the new one works at once, the old one no longer.
- [ ] Setup: "Calendar (optional)" shows; "Ask now" brings the macOS question naming Cribe.
- [ ] With access and a calendar event under way: the consent question already holds its title. The transcript's frontmatter lists `invited:`, and naming a speaker offers those names.
- [ ] On the work Mac: does the Outlook calendar show in the Calendar app? Without it, the calendar part stays empty there.

