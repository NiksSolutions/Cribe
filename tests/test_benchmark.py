import json
from datetime import datetime
from pathlib import Path

import pytest
from conftest import FakeTranscriber, seg, write_wav

from cribe import benchmark
from cribe.benchmark import compare, recognition, run_benchmark, speaker_error, word_error_rate
from cribe.config import Config
from cribe.transcriber import TrackTranscript
from cribe.transcript import Transcript, Turn, render


def turns(*pairs: tuple[str, str]) -> list[Turn]:
    return [Turn(float(i), speaker, text) for i, (speaker, text) in enumerate(pairs)]


def test_word_error_rate_by_hand() -> None:
    # 6 reference words; 1 substitution, 1 deletion, 1 insertion -> 3 / 6.
    reference = turns(("A", "Das ist ein kleiner Test heute"))
    hypothesis = turns(("A", "das ist kein Test heute, wirklich."))
    assert word_error_rate(reference, hypothesis) == pytest.approx(3 / 6)


def test_word_error_rate_ignores_case_punctuation_and_markers() -> None:
    reference = turns(("A", "Guten Tag, Herr Müller!"), ("B", "[unverständlich] Hallo."))
    hypothesis = turns(("X", "guten tag herr müller"), ("Y", "hallo"))
    assert word_error_rate(reference, hypothesis) == 0


def test_speaker_error_maps_temporary_labels_to_reference_names() -> None:
    reference = turns(("Anna", "eins zwei drei vier"), ("Ben", "fünf sechs sieben acht"))
    # Speaker 1 is Anna, Speaker 2 is Ben; "fünf" is given to the wrong one.
    hypothesis = turns(
        ("Speaker 1", "eins zwei drei vier fünf"), ("Speaker 2", "sechs sieben acht")
    )
    assert speaker_error(reference, hypothesis) == pytest.approx(1 / 8)


def test_speaker_error_when_two_people_are_merged_into_one_label() -> None:
    reference = turns(("Anna", "eins zwei drei"), ("Ben", "vier"))
    hypothesis = turns(("Speaker 1", "eins zwei drei vier"))
    assert speaker_error(reference, hypothesis) == pytest.approx(1 / 4)


def make_reference(root: Path, name: str, languages: list[str], reference: list[Turn]) -> None:
    folder = root / name
    folder.mkdir(parents=True)
    write_wav(folder / "mic.wav", 120, rate=100)
    write_wav(folder / "system.wav", 120, rate=100)
    start = datetime(2026, 1, 5, 9, 0)
    doc = Transcript(start=start, end=start, languages=languages, turns=reference)
    (folder / "reference.md").write_text(render(doc), encoding="utf-8")


@pytest.fixture
def references(tmp_path: Path) -> Path:
    root = tmp_path / "refs"
    make_reference(root, "weekly", ["de"], turns(("Kim", "eins zwei drei vier"), ("Anna", "ja")))
    make_reference(root, "review", ["en"], turns(("Kim", "one two"), ("Ben", "three four")))
    return root


def fake() -> FakeTranscriber:
    class ByFolder(FakeTranscriber):
        def transcribe(self, audio: Path) -> TrackTranscript:
            self.calls.append(audio)
            return self.tracks[f"{audio.parent.name}/{audio.name}"]

    return ByFolder(
        {
            "weekly/mic.wav": TrackTranscript([seg(0, 1, "eins zwei drei fünf")], "de"),
            "weekly/system.wav": TrackTranscript([seg(2, 3, "ja")], "de"),
            "review/mic.wav": TrackTranscript([seg(0, 1, "one two")], "en"),
            "review/system.wav": TrackTranscript([seg(2, 3, "three four")], "en"),
        }
    )


def test_run_reports_per_clip_and_per_language(references: Path) -> None:
    result = run_benchmark(references, Config(user_name="Kim"), fake())
    clips = {clip["name"]: clip for clip in result["clips"]}
    assert clips["weekly"]["wer"] == pytest.approx(1 / 5)
    assert clips["review"]["wer"] == 0
    assert clips["weekly"]["speaker_error"] == 0
    assert clips["weekly"]["audio_minutes"] == pytest.approx(2)
    assert clips["weekly"]["seconds_per_audio_minute"] >= 0
    assert result["by_language"] == {"de": pytest.approx(1 / 5), "en": 0}
    assert result["total"]["wer"] == pytest.approx(1 / 9)


def test_cli_prints_a_table_and_writes_json(
    references: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = {}

    def make(config: Config) -> FakeTranscriber:
        seen["config"] = config
        return fake()

    monkeypatch.setattr(benchmark, "make_transcriber", make)
    monkeypatch.setattr(benchmark, "make_speaker_model", lambda config: None)
    out = tmp_path / "run.json"
    code = benchmark.main(
        [str(references), "--json", str(out), "--config", str(tmp_path / "none.toml"),
         "--model", "/models/swiss.bin", "--language", "de", "--user-name", "Kim"]
    )  # fmt: skip
    assert code == 0
    table = capsys.readouterr().out
    assert "weekly" in table and "review" in table and "20.0%" in table
    saved = json.loads(out.read_text())
    assert saved["settings"]["model_path"] == "/models/swiss.bin"
    assert seen["config"].language == "de"
    assert len(saved["clips"]) == 2


def test_compare_shows_what_got_worse(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    def result(wer: float, spk: float, speed: float) -> dict:
        clip = {"name": "weekly", "languages": ["de"], "wer": wer, "speaker_error": spk,
                "seconds_per_audio_minute": speed, "audio_minutes": 2.0, "words": 5}  # fmt: skip
        total = {"wer": wer, "speaker_error": spk, "seconds_per_audio_minute": speed}
        voices = {"recognised": 2, "heard_again": 2, "wrong_name": 0}
        return {"settings": {}, "clips": [clip], "by_language": {"de": wer}, "total": total,
                "voices": voices}  # fmt: skip

    a, b = tmp_path / "a.json", tmp_path / "b.json"
    a.write_text(json.dumps(result(0.10, 0.05, 4.0)))
    b.write_text(json.dumps(result(0.12, 0.02, 4.1)))
    assert compare(json.loads(a.read_text()), json.loads(a.read_text())) == []
    worse = compare(json.loads(a.read_text()), json.loads(b.read_text()))
    assert worse == ["weekly: wer 10.0% -> 12.0%", "total: wer 10.0% -> 12.0%"]

    assert benchmark.main(["--compare", str(a), str(b)]) == 1
    assert "weekly: wer 10.0% -> 12.0%" in capsys.readouterr().out
    assert benchmark.main(["--compare", str(a), str(a)]) == 0


def test_folder_without_references_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert benchmark.main([str(tmp_path), "--config", str(tmp_path / "none.toml")]) == 1
    assert "reference.md" in capsys.readouterr().err


def test_recognition_counts_people_heard_again_and_wrong_names() -> None:
    anna, ben, cem = [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]
    clips = [
        {"Anna": anna, "Ben": ben},
        # Anna is recognised, Ben sounds different today, Cem sounds like Anna.
        {"Anna": [0.9, 0.1, 0.0], "Ben": [0.0, 0.3, 0.9], "Cem": [0.95, 0.0, 0.1]},
        {"Cem": cem},
    ]
    counts = recognition(Config(match_threshold=0.6, ask_threshold=0.4), clips)
    assert counts == {"recognised": 1, "heard_again": 3, "wrong_name": 1}


def test_run_reports_voices_across_clips(references: Path) -> None:
    from test_speakers import FakeSpeakers

    from cribe.speakers import SpeakerSpan

    # The remote speaker has the same voice in both clips but different names in the
    # references (Anna, Ben): heard once each, so nobody is heard again.
    speakers = FakeSpeakers([SpeakerSpan(2, 3, 0)], {0: [1.0, 0.0]})
    result = run_benchmark(references, Config(user_name="Kim"), fake(), speakers)
    assert result["voices"] == {"recognised": 0, "heard_again": 0, "wrong_name": 1}


def test_a_reference_is_the_first_minutes_ending_where_a_paragraph_begins(
    tmp_path: Path,
) -> None:
    recording = tmp_path / "recording"
    recording.mkdir()
    write_wav(recording / "mic.wav", 900, rate=100)
    write_wav(recording / "system.wav", 900, rate=100)
    start = datetime(2026, 12, 15, 14, 0)
    meeting = Transcript(
        start=start,
        end=datetime(2026, 12, 15, 14, 15),
        languages=["de"],
        turns=[Turn(0, "Kim", "Hallo."), Turn(590, "Anna", "Lang."), Turn(615, "Kim", "Später.")],
        warnings=["mic track silent"],
        title="Sync",
    )
    transcript = tmp_path / "2026-12-15 1400 Sync.md"
    transcript.write_text(render(meeting), encoding="utf-8")

    folder = benchmark.make_reference(transcript, recording, tmp_path / "references")
    assert folder == tmp_path / "references" / "2026-12-15 1400 Sync"
    reference = benchmark.parse((folder / "reference.md").read_text(encoding="utf-8"))
    assert [turn.text for turn in reference.turns] == ["Hallo.", "Lang."]
    assert reference.end == datetime(2026, 12, 15, 14, 10) and reference.warnings == []
    assert benchmark.audio_seconds(folder) == 615

    with pytest.raises(FileExistsError):  # a correction is never overwritten
        benchmark.make_reference(transcript, recording, tmp_path / "references")
