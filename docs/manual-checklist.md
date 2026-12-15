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
