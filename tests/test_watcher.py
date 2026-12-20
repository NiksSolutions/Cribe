import json
import stat
import sys
import threading
from pathlib import Path

import pytest

from cribe.calendar_event import CalendarEvent, current_event
from cribe.config import Config
from cribe.watcher import CallPrompt, Watcher, call_app


def test_call_apps_are_known_by_their_bundle_id_and_its_helpers() -> None:
    assert call_app("com.microsoft.teams2") is None  # not a helper of "com.microsoft.teams"
    assert call_app("com.microsoft.teams") == "Microsoft Teams"
    assert call_app("com.microsoft.teams.helper") == "Microsoft Teams"
    assert call_app("us.zoom.xos") == "Zoom"
    assert call_app("com.brave.Browser.helper") == "Brave"
    assert call_app("com.apple.Music") is None


def test_a_call_is_asked_about_once_and_again_after_it_ended() -> None:
    prompt = CallPrompt()
    assert prompt.seen(["com.apple.Music"]) is None
    assert prompt.seen(["us.zoom.xos"]) == "Zoom"
    assert prompt.seen(["us.zoom.xos", "cribe.capture"]) is None  # same call, Cribe recording
    assert prompt.seen([]) is None
    assert prompt.seen(["us.zoom.xos"]) == "Zoom"


def helper(tmp_path: Path, script: str) -> Path:
    path = tmp_path / "cribe-capture"
    path.write_text(f"#!{sys.executable}\n{script}")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


def test_the_watcher_hands_on_microphone_users_and_hotkey_presses(tmp_path: Path) -> None:
    lines = [{"event": "microphone", "apps": ["us.zoom.xos"]}, {"event": "hotkey"}]
    script = (
        "import sys, json\n"
        + "".join(f"print(json.dumps({line!r}), flush=True)\n" for line in lines)
        + "open(sys.argv[0] + '.args', 'w').write(' '.join(sys.argv[1:]))\n"
    )
    done = threading.Event()
    seen: list[object] = []

    def on_hotkey() -> None:
        seen.append("hotkey")
        done.set()

    watcher = Watcher(helper(tmp_path, script), "ctrl+option+cmd+R", seen.append, on_hotkey)
    assert done.wait(5)
    watcher.stop()
    assert seen == [["us.zoom.xos"], "hotkey"]
    args = (tmp_path / "cribe-capture.args").read_text()
    assert args == "--watch --hotkey ctrl+option+cmd+R"


def test_without_the_helper_nothing_is_watched(tmp_path: Path) -> None:
    Watcher(tmp_path / "missing", "", lambda apps: None, lambda: None).stop()


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        (
            {"event": "calendar", "access": "granted", "title": "Sync", "attendees": ["Anna"]},
            CalendarEvent("Sync", ["Anna"]),
        ),
        ({"event": "calendar", "access": "granted"}, None),  # nothing under way
        ({"event": "calendar", "access": "not granted"}, None),
    ],
)
def test_the_calendar_event_under_way(tmp_path: Path, reply: dict, expected: object) -> None:
    script = f"print({json.dumps(json.dumps(reply))})\n"
    config = Config(capture_helper=helper(tmp_path, script))
    assert current_event(config) == expected


def test_the_calendar_can_be_switched_off(tmp_path: Path) -> None:
    script = 'print(\'{"event": "calendar", "access": "granted", "title": "Sync"}\')\n'
    config = Config(capture_helper=helper(tmp_path, script), use_calendar=False)
    assert current_event(config) is None
