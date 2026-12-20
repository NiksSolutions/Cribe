"""The transcript file: frontmatter plus one paragraph per speaker turn."""

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

FORMAT_VERSION = 1


@dataclass(frozen=True)
class Turn:
    start: float  # seconds from the start of the recording
    speaker: str
    text: str


@dataclass(frozen=True)
class Transcript:
    start: datetime
    end: datetime
    languages: list[str]
    turns: list[Turn]
    warnings: list[str] = field(default_factory=list)
    title: str = ""
    invited: list[str] = field(default_factory=list)  # from the calendar, if known

    @property
    def speakers(self) -> list[str]:
        """Everyone who speaks, in order of first appearance."""
        return list(dict.fromkeys(turn.speaker for turn in self.turns))

    @property
    def file_name(self) -> str:
        return file_name(self.start, self.title)


def file_name(start: datetime, title: str = "") -> str:
    """`2026-12-16 1400 Steering Committee.md`: sorts by date, names the meeting.

    Characters that file systems or Obsidian links do not take become spaces.
    """
    safe = " ".join(re.sub(r'[\\/:*?"<>|#^\[\]\x00-\x1f]', " ", title).split()).lstrip(".")
    return f"{start:%Y-%m-%d %H%M}{' ' + safe[:80].rstrip() if safe else ''}.md"


def free_path(path: Path) -> Path:
    """The path itself, or with " (2)", " (3)" ... if a transcript is already there.

    A transcript is never overwritten: it may carry names and corrections.
    """
    number = 1
    free = path
    while free.exists():
        number += 1
        free = path.with_name(f"{path.stem} ({number}){path.suffix}")
    return free


def _title_line(title: str) -> str:
    # A JSON string is a valid YAML double-quoted string.
    return f"title: {json.dumps(title, ensure_ascii=False)}" if title else "title:"


def with_title(text: str, title: str) -> str:
    """The transcript file's text with another title; nothing else changes."""
    _, front, body = text.split("---\n", 2)
    line = _title_line(" ".join(title.split()))
    front, found = re.subn(r"^title:.*$", lambda _: line, front, count=1, flags=re.MULTILINE)
    if not found:
        front += line + "\n"
    return f"---\n{front}---\n{body}"


def _unquote(value: str) -> str:
    """A YAML scalar as people and Cribe write it: plain, 'single' or "double" quoted."""
    if value.startswith('"'):
        try:
            return str(json.loads(value))
        except ValueError:
            return value.strip('"')
    if value.startswith("'") and value.endswith("'") and len(value) > 1:
        return value[1:-1].replace("''", "'")
    return value


def _timestamp(seconds: float) -> str:
    total = int(seconds)
    return f"{total // 3600:02d}:{total % 3600 // 60:02d}:{total % 60:02d}"


def render(transcript: Transcript) -> str:
    duration_min = round((transcript.end - transcript.start).total_seconds() / 60)
    lines = [
        "---",
        f"cribe_version: {FORMAT_VERSION}",
        f"date: {transcript.start:%Y-%m-%d}",
        f'start: "{transcript.start:%H:%M}"',
        f'end: "{transcript.end:%H:%M}"',
        f"duration_min: {duration_min}",
        f"languages: [{', '.join(transcript.languages)}]",
        "speakers:",
        # A JSON string is a valid YAML double-quoted string.
        *(f"  - {json.dumps(name, ensure_ascii=False)}" for name in transcript.speakers),
        *(["invited:"] if transcript.invited else []),
        *(f"  - {json.dumps(name, ensure_ascii=False)}" for name in transcript.invited),
        _title_line(transcript.title),
        *([f"warnings: [{', '.join(transcript.warnings)}]"] if transcript.warnings else []),
        "---",
    ]
    for turn in transcript.turns:
        lines += ["", f"**[{_timestamp(turn.start)}] {turn.speaker}:** {turn.text}"]
    return "\n".join(lines) + "\n"


_TURN = re.compile(r"^\*\*\[(\d+):(\d\d):(\d\d)\] (.+?):\*\* ?(.*)$")


def parse(text: str) -> Transcript:
    """Read a transcript file, as Cribe wrote it or as a person corrected it."""
    _, front, body = text.split("---\n", 2)
    fields: dict[str, str] = {}
    items: dict[str, list[str]] = {}  # "  - item" lines, by the key above them
    key = ""
    for line in front.splitlines():
        if line.startswith("  - ") and key:
            items.setdefault(key, []).append(_unquote(line[4:].strip()))
            continue
        key, colon, value = line.partition(":")
        if colon and not line.startswith(" "):
            key = key.strip()
            fields[key] = value.strip()

    def time(key: str) -> datetime:
        return datetime.fromisoformat(f"{fields['date']}T{_unquote(fields[key])}")

    start, end = time("start"), time("end")
    if end < start:  # the meeting ran past midnight
        end += timedelta(days=1)

    def listed(key: str) -> list[str]:
        items = (item.strip() for item in fields.get(key, "").strip("[]").split(","))
        return [item for item in items if item]

    turns: list[Turn] = []
    for paragraph in re.split(r"\n\s*\n", body.strip()):
        first, *rest = paragraph.strip().splitlines()
        match = _TURN.match(first)
        if not match:
            continue
        hours, minutes, seconds, speaker, said = match.groups()
        at = int(hours) * 3600 + int(minutes) * 60 + int(seconds)
        turns.append(Turn(at, speaker, " ".join([said, *(line.strip() for line in rest)]).strip()))
    return Transcript(
        start,
        end,
        listed("languages"),
        turns,
        listed("warnings"),
        _unquote(fields.get("title", "")),
        items.get("invited", []),
    )
