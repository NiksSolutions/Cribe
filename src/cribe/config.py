"""Settings, read from one TOML file. Every setting has a default."""

import tomllib
from dataclasses import dataclass, field, fields, replace
from pathlib import Path

DEFAULT_CONFIG_PATH = Path.home() / ".config" / "cribe" / "config.toml"

_SUPPORT = Path.home() / "Library" / "Application Support" / "Cribe"
_MODELS = _SUPPORT / "models"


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
    # Voice activity detection model for whisper.cpp; gives turns their true start time.
    vad_model_path: Path = field(default_factory=lambda: _MODELS / "ggml-silero-v5.1.2.bin")
    # Speaker separation models (sherpa-onnx): who speaks when, and voice fingerprints.
    segmentation_model_path: Path = field(
        default_factory=lambda: _MODELS / "segmentation-pyannote-3-0.onnx"
    )
    embedding_model_path: Path = field(
        default_factory=lambda: _MODELS / "3dspeaker_speech_eres2net_sv_en_voxceleb_16k.onnx"
    )
    # Voices closer than this count as one person: higher means fewer speakers.
    speaker_threshold: float = 0.5
    # Folder of the voice library: names and voice fingerprints, no audio.
    voices_dir: Path = field(default_factory=lambda: _SUPPORT / "voices")
    # A voice this similar to a known one (0 to 1) gets that person's name.
    match_threshold: float = 0.6
    # Between this and match_threshold Cribe asks instead of naming.
    ask_threshold: float = 0.4
    # Spoken language as a whisper code ("de", "en"), or "auto" to detect it.
    language: str = "auto"
    # Name or path of the whisper.cpp command line tool.
    whisper_cli: str = "whisper-cli"
    # Folder the audio of each recording is kept in while it is needed.
    recordings_dir: Path = field(default_factory=lambda: _SUPPORT / "recordings")
    # Keep the audio after its transcript was written (it is deleted otherwise).
    keep_audio: bool = False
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

    kinds = {f.name: type(getattr(Config(), f.name)) for f in fields(Config)}
    values: dict[str, object] = {}
    for key, value in raw.items():
        if key not in kinds:
            raise ConfigError(f"{path}: unknown setting '{key}'")
        kind = kinds[key]
        if issubclass(kind, Path) and isinstance(value, str):
            values[key] = Path(value).expanduser()
        elif kind is bool and isinstance(value, bool):
            values[key] = value
        elif kind is float and isinstance(value, int | float) and not isinstance(value, bool):
            values[key] = float(value)
        elif kind is str and isinstance(value, str):
            values[key] = value
        else:
            wanted = {float: "a number", bool: "true or false"}.get(kind, "a string")
            raise ConfigError(f"{path}: setting '{key}' must be {wanted}")
    return replace(Config(), **values)  # type: ignore[arg-type]
