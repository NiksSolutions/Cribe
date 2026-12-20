"""Stands in for cribe-capture in the tests. FAKE_CAPTURE picks the behaviour."""

import json
import os
import signal
import sys
import wave
from pathlib import Path

mode = os.environ.get("FAKE_CAPTURE", "ok")
if "--calendar-now" in sys.argv:
    # FAKE_CALENDAR is what the calendar says, as the helper prints it.
    print(os.environ.get("FAKE_CALENDAR", '{"event": "calendar", "access": "not granted"}'))
    sys.exit(0)
out = Path(sys.argv[sys.argv.index("--out") + 1])

if mode == "no-microphone":
    print("cribe-capture: microphone permission is missing", file=sys.stderr)
    sys.exit(4)
if mode == "no-system-audio":
    print("cribe-capture: screen and system audio recording permission is missing", file=sys.stderr)
    sys.exit(3)

for name in ("mic.wav", "system.wav"):
    with wave.open(str(out / name), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(100)
        w.writeframes(b"\x00\x00" * 300)


def stop(*_: object) -> None:
    (out / "stopped-by").write_text("signal")
    print(json.dumps({"event": "stopped"}), flush=True)
    sys.exit(0)


signal.signal(signal.SIGINT, stop)
signal.signal(signal.SIGTERM, stop)
if mode == "waits-forever":
    print(json.dumps({"event": "waiting", "for": "microphone permission"}), flush=True)
    signal.pause()
if mode == "asks-first":
    print(json.dumps({"event": "waiting", "for": "microphone permission"}), flush=True)
asked = sys.argv[sys.argv.index("--microphone") + 1] if "--microphone" in sys.argv else ""
used = "MacBook Pro Microphone" if asked in ("auto", "default") else asked
started = {"event": "started", "time": "2026-12-15T13:00:00Z", "microphone": used}
print(json.dumps(started), flush=True)
if mode == "dies":
    print("cribe-capture: capture stopped: the stream ended", file=sys.stderr)
    sys.exit(1)
signal.pause()
