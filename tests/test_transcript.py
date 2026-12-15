from datetime import datetime

from cribe.transcript import Transcript, Turn, parse, render

TEXT = """---
cribe_version: 1
date: 2026-12-15
start: "23:30"
end: "00:22"
duration_min: 52
languages: [de, en]
speakers:
  - "Kim Muster"
  - "Speaker 1"
title:
---

**[00:00:04] Kim Muster:** Guten Tag zusammen.

**[01:02:05] Speaker 1:** Is that the final version?
"""


def test_parse_reads_what_render_wrote() -> None:
    transcript = parse(TEXT)
    assert transcript == Transcript(
        start=datetime(2026, 12, 15, 23, 30),
        end=datetime(2026, 12, 16, 0, 22),
        languages=["de", "en"],
        turns=[
            Turn(4, "Kim Muster", "Guten Tag zusammen."),
            Turn(3725, "Speaker 1", "Is that the final version?"),
        ],
    )
    assert render(transcript) == TEXT


def test_parse_accepts_hand_edited_files() -> None:
    text = (
        "---\ndate: 2026-01-02\nstart: 09:00\nend: 09:10\nlanguages: [gsw]\n"
        "speakers:\n  - Kim Muster\n---\n\n"
        "**[00:00:01] Kim Muster:** Erste Zeile\nzweite Zeile.\n\nEin Kommentar ohne Sprecher.\n"
    )
    transcript = parse(text)
    assert transcript.languages == ["gsw"]
    assert transcript.turns == [Turn(1, "Kim Muster", "Erste Zeile zweite Zeile.")]
