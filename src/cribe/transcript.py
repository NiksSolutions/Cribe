"""The transcript file: frontmatter plus one paragraph per speaker turn."""

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta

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

    @property
    def speakers(self) -> list[str]:
        """Everyone who speaks, in order of first appearance."""
        return list(dict.fromkeys(turn.speaker for turn in self.turns))

    @property
    def file_name(self) -> str:
        return f"{self.start:%Y-%m-%d %H%M}.md"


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
        "title:",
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
    for line in front.splitlines():
        key, colon, value = line.partition(":")
        if colon and not line.startswith(" "):
            fields[key.strip()] = value.strip().strip('"')

    start = datetime.fromisoformat(f"{fields['date']}T{fields['start']}")
    end = datetime.fromisoformat(f"{fields['date']}T{fields['end']}")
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
    return Transcript(start, end, listed("languages"), turns, listed("warnings"))
