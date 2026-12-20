from pathlib import Path

import pytest

from cribe.config import Config, ConfigError, find_program, load_config


def test_defaults_without_a_file(tmp_path: Path) -> None:
    config = load_config(tmp_path / "missing.toml")
    assert config.output_dir == Path.home() / "Documents" / "Cribe" / "transcripts"
    assert config.user_name == "Me"
    assert config.language == "auto"


def test_values_come_from_the_file(tmp_path: Path) -> None:
    file = tmp_path / "config.toml"
    file.write_text('output_dir = "~/notes/meetings"\nuser_name = "Kim Muster"\n')
    config = load_config(file)
    assert config.output_dir == Path.home() / "notes" / "meetings"
    assert config.user_name == "Kim Muster"
    assert config.model_path == Config().model_path


def test_unknown_setting_is_named(tmp_path: Path) -> None:
    file = tmp_path / "config.toml"
    file.write_text('output_folder = "x"\n')
    with pytest.raises(ConfigError, match="output_folder"):
        load_config(file)


def test_programs_are_found_without_the_shells_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An app started from the Finder has a bare PATH; Homebrew's folder is still searched."""
    from cribe import config

    tool = tmp_path / "whisper-cli"
    tool.write_text("#!/bin/sh\n")
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    assert config.find_program("whisper-cli-that-is-nowhere") is None
    monkeypatch.setattr(config, "_PROGRAM_FOLDERS", (str(tmp_path),))
    assert config.find_program("whisper-cli") == str(tool)
    assert (config.find_program("sh") or "").endswith("/sh")
    assert config.find_program(str(tool)) == str(tool)  # a full path is taken as it is


def test_a_program_that_came_with_cribe_is_found_last(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import cribe.config

    bundled, homebrew = tmp_path / "bin", tmp_path / "homebrew"
    for folder in (bundled, homebrew):
        folder.mkdir()
    (bundled / "whisper-cli").write_text("#!/bin/sh\n")
    (bundled / "whisper-cli").chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path / "nothing"))
    monkeypatch.setattr(cribe.config, "_PROGRAM_FOLDERS", (str(homebrew),))
    monkeypatch.setattr(cribe.config, "_BUNDLED", bundled)
    assert find_program("whisper-cli") == str(bundled / "whisper-cli")

    (homebrew / "whisper-cli").write_text("#!/bin/sh\n")
    (homebrew / "whisper-cli").chmod(0o755)
    assert find_program("whisper-cli") == str(homebrew / "whisper-cli")
