from pathlib import Path

import pytest

from cribe.config import Config, ConfigError, load_config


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
