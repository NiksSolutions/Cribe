from pathlib import Path

import pytest

from cribe import cli


def test_missing_recording_folder_fails_with_a_message(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = cli.process_main([str(tmp_path / "nope"), "--config", str(tmp_path / "c.toml")])
    assert code == 1
    assert "nope" in capsys.readouterr().err


def test_prints_the_transcript_path(
    recording: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    model = tmp_path / "model.bin"
    model.touch()
    fake = tmp_path / "whisper-cli"
    fake.write_text(
        "#!/bin/sh\n"
        'while [ $# -gt 0 ]; do case "$1" in -of) out="$2"; shift;; esac; shift; done\n'
        'echo \'{"result":{"language":"de"},"transcription":'
        '[{"offsets":{"from":1000,"to":2000},"text":" Hallo."}]}\' > "$out.json"\n'
    )
    fake.chmod(0o755)
    config = tmp_path / "config.toml"
    config.write_text(
        f'output_dir = "{tmp_path / "out"}"\nmodel_path = "{model}"\nwhisper_cli = "{fake}"\n'
        f'segmentation_model_path = "{tmp_path / "no-model.onnx"}"\n'
    )
    code = cli.process_main([str(recording), "--config", str(config)])
    assert code == 0
    out = capsys.readouterr().out.strip()
    assert out == str(tmp_path / "out" / "2026-12-15 1400.md")
    assert "**[00:00:01] Me:** Hallo." in Path(out).read_text(encoding="utf-8")
