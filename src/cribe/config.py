"""Settings, read from one TOML file. Every setting has a default."""

import tomllib
from dataclasses import dataclass, field, fields, replace
from pathlib import Path

DEFAULT_CONFIG_PATH = Path.home() / ".config" / "cribe" / "config.toml"

_PATH_SETTINGS = {"output_dir", "model_path", "recordings_dir", "capture_helper"}

_SUPPORT = Path.home() / "Library" / "Application Support" / "Cribe"


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    # Folder the transcripts are written to.
    output_dir: Path = field(
        default_factory=lambda: Path.home() / "Documents" / "Cribe" / "transcripts"
    )
    # Name given to everything said on the microphone track.
    user_name: str = "Me"
    # whisper.cpp model file (ggml format).
    model_path: Path = field(
        default_factory=lambda: (
            Path.home()
            / "Library"
            / "Application Support"
            / "Cribe"
            / "models"
            / "ggml-large-v3-turbo.bin"
        )
    )
    # Spoken language as a whisper code ("de", "en"), or "auto" to detect it.
    language: str = "auto"
    # Name or path of the whisper.cpp command line tool.
    whisper_cli: str = "whisper-cli"
    # Folder the audio of each recording is kept in while it is needed.
    recordings_dir: Path = field(default_factory=lambda: _SUPPORT / "recordings")
    # The cribe-capture binary; capture/build.sh puts it next to the package.
    capture_helper: Path = field(
        default_factory=lambda: Path(__file__).parent / "bin" / "cribe-capture"
    )


def load_config(path: Path = DEFAULT_CONFIG_PATH) -> Config:
    if not path.exists():
        return Config()
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{path}: {error}") from error

    known = {f.name for f in fields(Config)}
    values: dict[str, object] = {}
    for key, value in raw.items():
        if key not in known:
            raise ConfigError(f"{path}: unknown setting '{key}'")
        if not isinstance(value, str):
            raise ConfigError(f"{path}: setting '{key}' must be a string")
        values[key] = Path(value).expanduser() if key in _PATH_SETTINGS else value
    return replace(Config(), **values)  # type: ignore[arg-type]
