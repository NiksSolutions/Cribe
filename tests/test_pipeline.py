from pathlib import Path

import pytest
from conftest import FakeTranscriber, seg

from cribe.config import Config
from cribe.pipeline import process
from cribe.transcriber import Segment, TrackTranscript


def run(recording: Path, tmp_path: Path, mic: list, system: list, **kw: str) -> str:
    fake = FakeTranscriber(
        {
            "mic.wav": TrackTranscript(segments=mic, language=kw.get("mic_lang", "de")),
            "system.wav": TrackTranscript(segments=system, language=kw.get("sys_lang", "de")),
        }
    )
    config = Config(output_dir=tmp_path / "out", user_name="Kim Muster")
    path = process(recording, config, fake)
    return path.read_text(encoding="utf-8")


def test_writes_file_named_by_start_time(recording: Path, tmp_path: Path) -> None:
    fake = FakeTranscriber(
        {
            "mic.wav": TrackTranscript(segments=[seg(1, 2, "Hallo.")], language="de"),
            "system.wav": TrackTranscript(segments=[], language="de"),
        }
    )
    path = process(recording, Config(output_dir=tmp_path / "out"), fake)
    assert path == tmp_path / "out" / "2026-12-15 1400.md"
    assert path.exists()


def test_frontmatter(recording: Path, tmp_path: Path) -> None:
    text = run(
        recording,
        tmp_path,
        mic=[seg(4, 8, "Guten Tag zusammen.")],
        system=[seg(9, 12, "Is that the final version?")],
        sys_lang="en",
    )
    front = text.split("---\n")[1]
    assert front == (
        "cribe_version: 1\n"
        "date: 2026-12-15\n"
        'start: "14:00"\n'
        'end: "14:52"\n'
        "duration_min: 52\n"
        "languages: [de, en]\n"
        "speakers:\n"
        '  - "Kim Muster"\n'
        '  - "Speaker 1"\n'
        "title:\n"
        "warnings: [speakers not separated]\n"
    )


def test_turns_are_ordered_across_tracks_and_merged(recording: Path, tmp_path: Path) -> None:
    text = run(
        recording,
        tmp_path,
        mic=[
            seg(4, 6, " Guten Tag zusammen,"),
            seg(6, 8, "danke für die Zeit."),
            seg(75, 77, "Ja."),
        ],
        system=[seg(9, 12, "Hallo, ja gern."), seg(12, 15, "Ich hab das Schema dabei.")],
    )
    body = text.split("---\n", 2)[2]
    assert body == (
        "\n"
        "**[00:00:04] Kim Muster:** Guten Tag zusammen, danke für die Zeit.\n"
        "\n"
        "**[00:00:09] Speaker 1:** Hallo, ja gern. Ich hab das Schema dabei.\n"
        "\n"
        "**[00:01:15] Kim Muster:** Ja.\n"
    )


def test_timestamps_past_one_hour(recording: Path, tmp_path: Path) -> None:
    text = run(recording, tmp_path, mic=[seg(3725, 3727, "Noch da?")], system=[])
    assert "**[01:02:05] Kim Muster:** Noch da?" in text


def test_non_speech_segments_are_dropped(recording: Path, tmp_path: Path) -> None:
    text = run(
        recording,
        tmp_path,
        mic=[seg(1, 2, "[BLANK_AUDIO]"), seg(3, 4, "  "), seg(5, 6, "Los.")],
        system=[seg(2, 3, "(Musik)")],
    )
    assert "BLANK" not in text and "Musik" not in text
    assert "Speaker 1" not in text
    assert "**[00:00:05] Kim Muster:** Los." in text


def test_both_tracks_are_transcribed(recording: Path, tmp_path: Path) -> None:
    fake = FakeTranscriber(
        {
            "mic.wav": TrackTranscript(segments=[], language="de"),
            "system.wav": TrackTranscript(segments=[], language="de"),
        }
    )
    process(recording, Config(output_dir=tmp_path / "out"), fake)
    assert sorted(p.name for p in fake.calls) == ["mic.wav", "system.wav"]


def test_start_time_falls_back_to_the_audio_file_when_session_is_missing(
    recording: Path, tmp_path: Path
) -> None:
    import os
    from datetime import datetime

    (recording / "session.json").unlink()
    ended = datetime(2026, 3, 2, 10, 52).timestamp()
    os.utime(recording / "mic.wav", (ended, ended))
    fake = FakeTranscriber(
        {
            "mic.wav": TrackTranscript(segments=[], language="de"),
            "system.wav": TrackTranscript(segments=[], language="de"),
        }
    )
    path = process(recording, Config(output_dir=tmp_path / "out"), fake)
    assert path.name == "2026-03-02 1000.md"


def test_progress_names_each_step(recording: Path, tmp_path: Path) -> None:
    fake = FakeTranscriber(
        {
            "mic.wav": TrackTranscript(segments=[], language="de"),
            "system.wav": TrackTranscript(segments=[], language="de"),
        }
    )
    steps: list[str] = []
    process(recording, Config(output_dir=tmp_path / "out"), fake, on_progress=steps.append)
    assert steps == [
        "Transcribing your track (1 of 3)",
        "Transcribing the other participants (2 of 3)",
    ]


def test_a_start_with_a_time_zone_is_shown_in_this_computers_time(
    recording: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import time

    (recording / "session.json").write_text('{"start": "2026-12-15T14:00:00+01:00"}')
    fake = FakeTranscriber(
        {
            "mic.wav": TrackTranscript(segments=[], language="de"),
            "system.wav": TrackTranscript(segments=[], language="de"),
        }
    )
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    try:
        path = process(recording, Config(output_dir=tmp_path / "out"), fake)
    finally:
        monkeypatch.undo()
        time.tzset()
    assert path.name == "2026-12-15 0800.md"


def test_a_long_monologue_is_split_into_paragraphs(recording: Path, tmp_path: Path) -> None:
    sentence = "Das ist ein Satz mit ungefähr sechzig Zeichen, damit es zählt."
    mic = [seg(i * 4, i * 4 + 4, sentence) for i in range(20)]  # no pause, ~1300 characters
    text = run(recording, tmp_path, mic=mic, system=[])
    body = text.split("---\n", 2)[2].strip()
    paragraphs = body.split("\n\n")
    assert len(paragraphs) == 3
    assert all(p.startswith("**[") and "] Kim Muster:** " in p for p in paragraphs)
    assert all(len(p.split(":** ", 1)[1]) <= 500 for p in paragraphs)
    assert paragraphs[1].startswith("**[00:00:28] Kim Muster:**")  # its own timestamp
    assert body.count(sentence) == 20  # nothing lost


def test_a_pause_starts_a_new_paragraph(recording: Path, tmp_path: Path) -> None:
    text = run(
        recording,
        tmp_path,
        mic=[seg(1, 3, "Erster Gedanke."), seg(3.5, 5, "Gleich weiter."), seg(9, 11, "Neuer.")],
        system=[],
    )
    assert "**[00:00:01] Kim Muster:** Erster Gedanke. Gleich weiter." in text
    assert "**[00:00:09] Kim Muster:** Neuer." in text


def test_one_very_long_segment_stays_whole(recording: Path, tmp_path: Path) -> None:
    long = "Wort " * 200
    text = run(recording, tmp_path, mic=[seg(0, 30, long), seg(30, 31, "Ende.")], system=[])
    assert f"**[00:00:00] Kim Muster:** {long.strip()}\n" in text
    assert "**[00:00:30] Kim Muster:** Ende." in text


def test_the_meetings_title_names_the_transcript(recording: Path, tmp_path: Path) -> None:
    (recording / "session.json").write_text(
        '{"start": "2026-12-15T14:00:00", "title": "Steering Committee"}', encoding="utf-8"
    )
    fake = FakeTranscriber(
        {
            "mic.wav": TrackTranscript(segments=[seg(1, 2, "Hallo.")], language="de"),
            "system.wav": TrackTranscript(segments=[], language="de"),
        }
    )
    path = process(recording, Config(output_dir=tmp_path / "out"), fake)
    assert path.name == "2026-12-15 1400 Steering Committee.md"
    assert 'title: "Steering Committee"' in path.read_text(encoding="utf-8")


def unsure(start: float, end: float, text: str, confidence: float) -> Segment:
    return Segment(start, end, text, confidence)


def test_a_passage_whisper_is_unsure_of_is_marked_not_guessed(
    recording: Path, tmp_path: Path
) -> None:
    text = run(
        recording,
        tmp_path,
        mic=[
            seg(1, 2, "Das ist klar."),
            unsure(2.5, 3, "Gschmöis bla", 0.2),
            unsure(3, 4, "wörgl", 0.1),
            seg(4.5, 5, "Und das auch."),
        ],
        system=[unsure(10, 12, "Hmm hm", 0.25), seg(12, 13, "Gut.")],
    )
    assert "**[00:00:01] Kim Muster:** Das ist klar. [unverständlich] Und das auch." in text
    assert "**[00:00:10] Speaker 1:** [unverständlich] Gut." in text
    assert "Gschmöis" not in text and "wörgl" not in text


def test_unclear_below_zero_keeps_every_guess(recording: Path, tmp_path: Path) -> None:
    fake = FakeTranscriber(
        {
            "mic.wav": TrackTranscript(segments=[unsure(1, 2, "Gschmöis", 0.1)], language="de"),
            "system.wav": TrackTranscript(segments=[seg(3, 4, "Ja.")], language="de"),
        }
    )
    config = Config(output_dir=tmp_path / "out", unclear_below=0)
    assert "Gschmöis" in process(recording, config, fake).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("mic", "system", "warning"),
    [
        ([], [seg(1, 2, "Hallo.")], "mic track silent"),
        ([seg(1, 2, "Hallo.")], [seg(0, 1, "[BLANK_AUDIO]")], "system track silent"),
    ],
)
def test_a_track_silent_all_through_is_flagged_and_the_transcript_still_written(
    recording: Path, tmp_path: Path, mic: list, system: list, warning: str
) -> None:
    text = run(recording, tmp_path, mic=mic, system=system)
    assert f"warnings: [{warning}" in text
    assert "Hallo." in text


def test_with_speech_on_both_tracks_there_is_no_silence_warning(
    recording: Path, tmp_path: Path
) -> None:
    text = run(recording, tmp_path, mic=[seg(1, 2, "Hallo.")], system=[seg(3, 4, "Ja.")])
    assert "silent" not in text


def test_the_invited_from_the_calendar_go_into_the_transcript(
    recording: Path, tmp_path: Path
) -> None:
    (recording / "session.json").write_text(
        '{"start": "2026-12-15T14:00:00", "invited": ["Anna Meier"]}', encoding="utf-8"
    )
    text = run(recording, tmp_path, mic=[seg(1, 2, "Hallo.")], system=[seg(3, 4, "Ja.")])
    assert 'invited:\n  - "Anna Meier"\n' in text
