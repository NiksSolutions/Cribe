from pathlib import Path

import pytest
from conftest import FakeTranscriber, seg
from test_speakers import FakeSpeakers

from cribe import cli
from cribe.config import Config
from cribe.pipeline import process, transcribe_recording
from cribe.speakers import SpeakerSpan
from cribe.transcriber import TrackTranscript
from cribe.voices import VoiceLibrary, name_speaker

ANNA, BEN = [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]
ANNA_AGAIN = [0.9, 0.1, 0.0]  # the same voice on another day
MAYBE_ANNA = [0.5, 0.5, 0.7]  # similarity about 0.5: not sure


@pytest.fixture
def config(tmp_path: Path) -> Config:
    return Config(
        output_dir=tmp_path / "out",
        voices_dir=tmp_path / "voices",
        user_name="Kim",
        match_threshold=0.6,
        ask_threshold=0.4,
    )


def library(config: Config) -> VoiceLibrary:
    return VoiceLibrary(config.voices_dir)


def meeting(recording: Path, config: Config, first: list[float], second: list[float]) -> Path:
    """A meeting with two remote voices; returns the written transcript."""
    transcriber = FakeTranscriber(
        {
            "mic.wav": TrackTranscript([seg(0, 1, "Hallo zusammen.")], "de"),
            "system.wav": TrackTranscript(
                [seg(2, 4, "Guten Morgen."), seg(5, 8, "Hi, Speaker 2 here."), seg(9, 11, "Los.")],
                "de",
            ),
        }
    )
    speakers = FakeSpeakers(
        [SpeakerSpan(2, 4, 0), SpeakerSpan(5, 8, 1), SpeakerSpan(9, 11, 0)], {0: first, 1: second}
    )
    return process(recording, config, transcriber, speakers, library(config))


# --- the library itself


def test_known_voice_is_matched_and_unknown_is_not(config: Config) -> None:
    voices = library(config)
    voices.add("Anna Meier", ANNA)
    assert voices.match(ANNA_AGAIN).name == "Anna Meier"
    assert voices.match(ANNA_AGAIN).certain
    unknown = voices.match(BEN)
    assert unknown.name is None and not unknown.certain


def test_match_below_the_threshold_is_uncertain(config: Config) -> None:
    voices = library(config)
    voices.add("Anna Meier", ANNA)
    match = voices.match(MAYBE_ANNA)
    assert match.name == "Anna Meier" and not match.certain


def test_library_survives_a_restart_and_stores_no_audio(config: Config) -> None:
    library(config).add("Anna Meier", ANNA)
    assert library(config).names() == ["Anna Meier"]
    stored = [p for p in config.voices_dir.rglob("*") if p.is_file()]
    assert [p.suffix for p in stored] == [".json"]


def test_a_second_sample_improves_the_stored_voice(config: Config) -> None:
    voices = library(config)
    voices.add("Anna Meier", [1.0, 0.0, 0.0])
    voices.add("Anna Meier", [0.0, 1.0, 0.0])
    # Half way between both samples, not the second one alone.
    assert voices.match([1.0, 1.0, 0.0]).score == pytest.approx(1.0)
    assert voices.match([1.0, 0.0, 0.0]).score == pytest.approx(0.7071, abs=1e-3)
    assert voices.names() == ["Anna Meier"]


def test_forget(config: Config) -> None:
    voices = library(config)
    voices.add("Anna Meier", ANNA)
    assert voices.forget("Anna Meier") is True
    assert voices.forget("Anna Meier") is False
    assert library(config).names() == []


# --- naming a speaker in a written transcript


def test_naming_rewrites_only_that_speaker(recording: Path, config: Config) -> None:
    path = meeting(recording, config, ANNA, BEN)
    before = path.read_text(encoding="utf-8")
    name_speaker(path, "Speaker 2", "Ben Roth", config)
    after = path.read_text(encoding="utf-8")
    assert after == before.replace('  - "Speaker 2"', '  - "Ben Roth"').replace(
        "] Speaker 2:**", "] Ben Roth:**"
    )
    # What Ben said is untouched, even where it contains his old label.
    assert "**[00:00:05] Ben Roth:** Hi, Speaker 2 here." in after
    assert "Speaker 1" in after


def test_a_named_voice_is_recognised_in_the_next_meeting(
    recording: Path, config: Config, tmp_path: Path
) -> None:
    first = meeting(recording, config, ANNA, BEN)
    name_speaker(first, "Speaker 1", "Anna Meier", config)

    result = transcribe_recording(
        recording,
        config,
        FakeTranscriber(
            {
                "mic.wav": TrackTranscript([], "de"),
                "system.wav": TrackTranscript(
                    [seg(2, 4, "Neu hier."), seg(5, 8, "Ich bins.")], "de"
                ),
            }
        ),
        FakeSpeakers([SpeakerSpan(2, 4, 0), SpeakerSpan(5, 8, 1)], {0: BEN, 1: ANNA_AGAIN}),
        library(config),
    )
    turns = [(turn.speaker, turn.text) for turn in result.transcript.turns]
    assert turns == [("Speaker 1", "Neu hier."), ("Anna Meier", "Ich bins.")]
    assert result.uncertain == {}
    assert set(result.fingerprints) == {"Speaker 1"}  # only the unnamed still need a name


def test_an_uncertain_match_keeps_the_label_and_offers_the_candidate(
    recording: Path, config: Config
) -> None:
    library(config).add("Anna Meier", ANNA)
    result = transcribe_recording(
        recording,
        config,
        FakeTranscriber(
            {
                "mic.wav": TrackTranscript([], "de"),
                "system.wav": TrackTranscript([seg(2, 4, "Wer bin ich?")], "de"),
            }
        ),
        FakeSpeakers([SpeakerSpan(2, 4, 0)], {0: MAYBE_ANNA}),
        library(config),
    )
    assert result.transcript.speakers == ["Speaker 1"]
    assert result.uncertain == {"Speaker 1": "Anna Meier"}


def test_two_voices_cannot_both_be_the_same_person(recording: Path, config: Config) -> None:
    library(config).add("Anna Meier", ANNA)
    result = transcribe_recording(
        recording,
        config,
        FakeTranscriber(
            {
                "mic.wav": TrackTranscript([], "de"),
                "system.wav": TrackTranscript([seg(2, 4, "Eins."), seg(5, 8, "Zwei.")], "de"),
            }
        ),
        FakeSpeakers([SpeakerSpan(2, 4, 0), SpeakerSpan(5, 8, 1)], {0: ANNA_AGAIN, 1: ANNA}),
        library(config),
    )
    assert result.transcript.speakers == ["Speaker 1", "Anna Meier"]
    assert result.uncertain == {"Speaker 1": "Anna Meier"}


def test_naming_an_unknown_label_or_file_fails_clearly(recording: Path, config: Config) -> None:
    path = meeting(recording, config, ANNA, BEN)
    with pytest.raises(ValueError, match="Speaker 9"):
        name_speaker(path, "Speaker 9", "Nobody", config)
    with pytest.raises(ValueError, match="Kim"):
        name_speaker(path, "Kim", "Somebody Else", config)


# --- the commands


def test_name_and_voices_commands(
    recording: Path, config: Config, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = meeting(recording, config, ANNA, BEN)
    file = tmp_path / "config.toml"
    file.write_text(f'voices_dir = "{config.voices_dir}"\noutput_dir = "{config.output_dir}"\n')

    assert cli.main(["--config", str(file), "name", str(path), "Speaker 1", "Anna Meier"]) == 0
    assert "**[00:00:02] Anna Meier:** Guten Morgen." in path.read_text(encoding="utf-8")
    capsys.readouterr()

    assert cli.main(["--config", str(file), "voices"]) == 0
    assert capsys.readouterr().out.strip() == "Anna Meier"

    assert cli.main(["--config", str(file), "voices", "--forget", "Anna Meier"]) == 0
    assert cli.main(["--config", str(file), "voices"]) == 0
    assert "Anna Meier" not in capsys.readouterr().out

    assert cli.main(["--config", str(file), "name", str(path), "Speaker 7", "X"]) == 1
    assert "Speaker 7" in capsys.readouterr().err
