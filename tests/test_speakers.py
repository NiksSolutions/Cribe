from pathlib import Path

from conftest import FakeTranscriber, seg

from cribe.config import Config
from cribe.pipeline import transcribe_recording
from cribe.speakers import Diarization, SpeakerSpan
from cribe.transcriber import TrackTranscript


class FakeSpeakers:
    def __init__(self, spans: list[SpeakerSpan], fingerprints: dict[int, list[float]]) -> None:
        self.result = Diarization(spans=spans, fingerprints=fingerprints)
        self.calls: list[Path] = []

    def diarize(self, audio: Path) -> Diarization:
        self.calls.append(audio)
        return self.result


def run(recording: Path, system: list, speakers: FakeSpeakers | None, mic: list | None = None):
    fake = FakeTranscriber(
        {
            "mic.wav": TrackTranscript(mic or [], "de"),
            "system.wav": TrackTranscript(system, "de"),
        }
    )
    return transcribe_recording(recording, Config(user_name="Kim"), fake, speakers)


def said(result) -> list[tuple[str, str]]:
    return [(turn.speaker, turn.text) for turn in result.transcript.turns]


def test_two_alternating_voices_get_two_consistent_labels(recording: Path) -> None:
    speakers = FakeSpeakers(
        # The model's own numbering is arbitrary: 7 speaks first here.
        [SpeakerSpan(0, 5, 7), SpeakerSpan(5, 10, 3), SpeakerSpan(10, 15, 7)],
        {7: [1.0, 0.0], 3: [0.0, 1.0]},
    )
    result = run(
        recording,
        [seg(0.2, 4.8, "Guten Morgen."), seg(5.1, 9.7, "Hallo."), seg(10.2, 14, "Fangen wir an.")],
        speakers,
    )
    assert said(result) == [
        ("Speaker 1", "Guten Morgen."),
        ("Speaker 2", "Hallo."),
        ("Speaker 1", "Fangen wir an."),
    ]
    assert result.transcript.speakers == ["Speaker 1", "Speaker 2"]
    assert [call.name for call in speakers.calls] == ["system.wav"]


def test_fingerprints_come_back_under_the_transcript_labels(recording: Path) -> None:
    speakers = FakeSpeakers(
        [SpeakerSpan(0, 5, 7), SpeakerSpan(5, 10, 3)], {7: [1.0, 0.0], 3: [0.0, 1.0]}
    )
    result = run(recording, [seg(0, 5, "Eins."), seg(5, 10, "Zwei.")], speakers)
    assert result.fingerprints == {"Speaker 1": [1.0, 0.0], "Speaker 2": [0.0, 1.0]}


def test_the_user_is_never_a_numbered_speaker(recording: Path) -> None:
    speakers = FakeSpeakers([SpeakerSpan(0, 20, 0)], {0: [1.0]})
    result = run(recording, [seg(6, 9, "Ja.")], speakers, mic=[seg(1, 5, "Hört ihr mich?")])
    assert said(result) == [("Kim", "Hört ihr mich?"), ("Speaker 1", "Ja.")]
    assert "Kim" not in result.fingerprints


def test_a_segment_goes_to_the_speaker_who_talks_most_during_it(recording: Path) -> None:
    speakers = FakeSpeakers([SpeakerSpan(0, 2, 0), SpeakerSpan(2, 10, 1)], {0: [1.0], 1: [2.0]})
    result = run(recording, [seg(0, 1.5, "Kurz."), seg(1.5, 9, "Lange Antwort.")], speakers)
    assert said(result) == [("Speaker 1", "Kurz."), ("Speaker 2", "Lange Antwort.")]


def test_a_segment_outside_every_span_goes_to_the_nearest_speaker(recording: Path) -> None:
    speakers = FakeSpeakers([SpeakerSpan(0, 2, 0), SpeakerSpan(20, 30, 1)], {0: [1.0], 1: [2.0]})
    result = run(recording, [seg(0, 2, "A."), seg(17, 19, "B."), seg(21, 25, "C.")], speakers)
    assert said(result) == [("Speaker 1", "A."), ("Speaker 2", "B. C.")]


def test_no_speech_on_the_system_track_gives_no_speakers(recording: Path) -> None:
    result = run(recording, [], FakeSpeakers([], {}))
    assert result.transcript.speakers == [] and result.fingerprints == {}


def test_without_a_speaker_model_everyone_is_one_speaker_and_it_is_flagged(
    recording: Path,
) -> None:
    result = run(recording, [seg(0, 5, "Eins."), seg(5, 10, "Zwei.")], None)
    assert said(result) == [("Speaker 1", "Eins. Zwei.")]
    assert result.transcript.warnings == ["speakers not separated"]
