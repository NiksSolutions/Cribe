"""The transcript file: frontmatter plus one paragraph per speaker turn."""

import json
from dataclasses import dataclass
from datetime import datetime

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
        "---",
    ]
    for turn in transcript.turns:
        lines += ["", f"**[{_timestamp(turn.start)}] {turn.speaker}:** {turn.text}"]
    return "\n".join(lines) + "\n"
