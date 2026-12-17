import json
import stat
from pathlib import Path

import pytest

from cribe.transcriber import TranscriberError, WhisperCpp

FAKE_CLI = """#!/bin/sh
# Stands in for whisper-cli: writes canned JSON to the path given after -of.
while [ $# -gt 0 ]; do
  case "$1" in -of) out="$2"; shift;; esac
  shift
done
cat > "$out.json" <<'JSON'
%s
JSON
"""


def fake_cli(tmp_path: Path, payload: dict) -> Path:
    cli = tmp_path / "whisper-cli"
    cli.write_text(FAKE_CLI % json.dumps(payload))
    cli.chmod(cli.stat().st_mode | stat.S_IEXEC)
    return cli


def test_parses_segments_and_language(tmp_path: Path) -> None:
    model = tmp_path / "model.bin"
    model.touch()
    audio = tmp_path / "mic.wav"
    audio.touch()
    cli = fake_cli(
        tmp_path,
        {
            "result": {"language": "de"},
            "transcription": [
                {"offsets": {"from": 4000, "to": 8500}, "text": " Guten Tag."},
                {"offsets": {"from": 9000, "to": 12000}, "text": " Hallo."},
            ],
        },
    )
    result = WhisperCpp(model_path=model, cli=str(cli)).transcribe(audio)
    assert result.language == "de"
    assert [(s.start, s.end, s.text) for s in result.segments] == [
        (4.0, 8.5, " Guten Tag."),
        (9.0, 12.0, " Hallo."),
    ]


def test_missing_model_says_where_it_was_expected(tmp_path: Path) -> None:
    with pytest.raises(TranscriberError, match="model.bin"):
        WhisperCpp(model_path=tmp_path / "model.bin").transcribe(tmp_path / "mic.wav")


def test_missing_cli_is_reported(tmp_path: Path) -> None:
    model = tmp_path / "model.bin"
    model.touch()
    with pytest.raises(TranscriberError, match="no-such-whisper"):
        WhisperCpp(model_path=model, cli="no-such-whisper").transcribe(tmp_path / "mic.wav")


def test_failing_cli_is_reported(tmp_path: Path) -> None:
    model = tmp_path / "model.bin"
    model.touch()
    cli = tmp_path / "whisper-cli"
    cli.write_text("#!/bin/sh\necho 'bad audio' >&2\nexit 3\n")
    cli.chmod(0o755)
    with pytest.raises(TranscriberError, match="bad audio"):
        WhisperCpp(model_path=model, cli=str(cli)).transcribe(tmp_path / "mic.wav")


def test_confidence_is_the_geometric_mean_of_the_text_tokens(tmp_path: Path) -> None:
    model = tmp_path / "model.bin"
    model.touch()
    audio = tmp_path / "mic.wav"
    audio.touch()
    tokens = [
        {"text": "[_BEG_]", "p": 0.01},  # whisper's markers do not count
        {"text": " Guten", "p": 0.9},
        {"text": " Tag", "p": 0.4},
        {"text": "[_TT_150]", "p": 0.01},
    ]
    cli = fake_cli(
        tmp_path,
        {
            "result": {"language": "de"},
            "transcription": [
                {"offsets": {"from": 0, "to": 3000}, "text": " Guten Tag", "tokens": tokens},
                {"offsets": {"from": 3000, "to": 4000}, "text": " Ja."},
            ],
        },
    )
    first, second = WhisperCpp(model_path=model, cli=str(cli)).transcribe(audio).segments
    assert first.confidence == pytest.approx(0.6)
    assert second.confidence == 1.0
