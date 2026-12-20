"""The calendar event under way, through the helper (EventKit needs a signed binary)."""

import json
import subprocess
from dataclasses import dataclass, field

from cribe.config import Config


@dataclass(frozen=True)
class CalendarEvent:
    title: str
    invited: list[str] = field(default_factory=list)


def current_event(config: Config) -> CalendarEvent | None:
    """The meeting in the calendar now; None without one, without access or when switched off.

    Never asks for access: that happens on the Setup page, not while a recording starts.
    """
    if not config.use_calendar or not config.capture_helper.exists():
        return None
    try:
        done = subprocess.run(
            [str(config.capture_helper), "--calendar-now"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        )
        event = json.loads(done.stdout.strip().splitlines()[-1])
    except (OSError, subprocess.TimeoutExpired, ValueError, IndexError):
        return None
    if event.get("access") != "granted" or "title" not in event:
        return None
    return CalendarEvent(str(event["title"]), [str(name) for name in event.get("attendees", [])])
