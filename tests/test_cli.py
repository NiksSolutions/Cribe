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


def test_setup_command_lists_what_is_missing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = tmp_path / "config.toml"
    config.write_text(
        f'model_path = "{tmp_path / "no-model.bin"}"\n'
        f'capture_helper = "{tmp_path / "no-helper"}"\nwhisper_cli = "sh"\n'
    )
    assert cli.main(["--config", str(config), "setup"]) == 1
    out = capsys.readouterr().out
    assert (
        f"MISSING  Transcription model (whisper large-v3-turbo): {tmp_path / 'no-model.bin'}" in out
    )
    assert "ok       Transcription program (whisper.cpp): sh" in out
    assert "MISSING  microphone permission: unknown" in out


def test_process_is_also_a_command_of_cribe_itself(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Cribe.app has one program, not the separate `cribe-process`."""
    code = cli.main(["--config", str(tmp_path / "c.toml"), "process", str(tmp_path / "nope")])
    assert code == 1
    assert "nope" in capsys.readouterr().err


def test_every_program_cribe_runs_is_read_as_utf8() -> None:
    """Started from the Finder, Cribe has no locale: text from other programs would be
    read as ASCII, and the first umlaut in a transcript would end the transcription."""
    import re

    for source in Path(cli.__file__).parent.glob("*.py"):
        code = source.read_text(encoding="utf-8")
        as_text = len(re.findall(r"text=True", code))
        as_utf8 = len(re.findall(r'text=True,\s*encoding="utf-8"', code))
        assert as_text == as_utf8, source.name


def test_an_unexpected_error_in_the_app_is_logged_and_explained(tmp_path: Path) -> None:
    shown: list[str] = []
    log = tmp_path / "logs" / "crash.log"

    def broken(argv: object) -> int:
        raise RuntimeError("the socket is gone")

    assert cli.app_main(["window"], run=broken, show=shown.append, log=log) == 1
    assert "RuntimeError: the socket is gone" in shown[0] and str(log) in shown[0]
    written = log.read_text(encoding="utf-8")
    assert "Traceback" in written and "the socket is gone" in written

    assert cli.app_main([], run=lambda argv: 0, show=shown.append, log=log) == 0
    assert len(shown) == 1  # nothing to report when all is well
