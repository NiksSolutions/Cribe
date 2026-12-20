from datetime import datetime

from cribe.transcript import Transcript, Turn, file_name, parse, render, with_title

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


def test_a_title_is_written_and_read_back_even_with_quotes() -> None:
    transcript = parse(TEXT)
    titled = Transcript(
        transcript.start, transcript.end, transcript.languages, transcript.turns,
        title='Review "Q4" – Müller',
    )  # fmt: skip
    text = render(titled)
    assert 'title: "Review \\"Q4\\" – Müller"' in text
    assert parse(text) == titled


def test_hand_written_titles_are_read() -> None:
    assert parse(TEXT.replace("title:", "title: Weekly sync")).title == "Weekly sync"
    assert parse(TEXT.replace("title:", "title: 'Kim''s 1:1'")).title == "Kim's 1:1"


def test_the_title_names_the_file_without_characters_that_break_files_or_links() -> None:
    start = datetime(2026, 12, 16, 14, 0)
    assert file_name(start) == "2026-12-16 1400.md"
    assert file_name(start, "Steering Committee") == "2026-12-16 1400 Steering Committee.md"
    assert (
        file_name(start, "Q4: Plan/Budget [draft] #1")
        == "2026-12-16 1400 Q4 Plan Budget draft 1.md"
    )
    assert file_name(start, " ../ ") == "2026-12-16 1400.md"
    assert len(file_name(start, "x" * 300)) == len("2026-12-16 1400 .md") + 80


def test_with_title_changes_only_the_title_line() -> None:
    text = with_title(TEXT, "Weekly  sync")
    assert text == TEXT.replace("title:\n", 'title: "Weekly sync"\n')
    assert with_title(text, "") == TEXT
    assert parse(with_title(TEXT.replace("title:\n", ""), "Added")).title == "Added"


def test_the_invited_are_written_and_read_back() -> None:
    transcript = parse(TEXT)
    invited = Transcript(
        transcript.start, transcript.end, transcript.languages, transcript.turns,
        invited=["Anna Meier", "ben@example.com"],
    )  # fmt: skip
    text = render(invited)
    assert 'invited:\n  - "Anna Meier"\n  - "ben@example.com"\n' in text
    assert parse(text) == invited
    assert parse(TEXT).invited == []
