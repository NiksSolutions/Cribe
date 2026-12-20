"""Settings, read from one TOML file. Every setting has a default."""

import json
import os
import shutil
import tomllib
from dataclasses import dataclass, field, fields, replace
from pathlib import Path

DEFAULT_CONFIG_PATH = Path.home() / ".config" / "cribe" / "config.toml"

_SUPPORT = Path.home() / "Library" / "Application Support" / "Cribe"
_MODELS = _SUPPORT / "models"


# An app started from the Finder does not get the shell's PATH, so Homebrew's
# folders are searched as well.
_PROGRAM_FOLDERS = ("/opt/homebrew/bin", "/usr/local/bin")
# Last: the programs that come with Cribe (`make whisper`), for Macs without Homebrew's.
_BUNDLED = Path(__file__).parent / "bin"


def find_program(name: str) -> str | None:
    """The full path of a command line tool, or None if it is not installed."""
    folders = os.pathsep.join(
        [os.environ.get("PATH", os.defpath), *_PROGRAM_FOLDERS, str(_BUNDLED)]
    )
    return shutil.which(name, path=folders)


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
    # Which microphone records the user: "auto" (the system's, but never a Bluetooth
    # headset's: using that one makes the headphones sound muffled), "default"
    # (the system's, whatever it is), or the name of a microphone.
    microphone: str = "auto"
    # A passage the transcriber is less sure of than this (0 to 1) is written as
    # "[unverständlich]" instead of a guess; 0: never.
    unclear_below: float = 0.3
    # Spoken language as a whisper code ("de", "en"), or "auto" to detect it.
    language: str = "auto"
    # Name or path of the whisper.cpp command line tool.
    whisper_cli: str = "whisper-cli"
    # Folder the audio of each recording is kept in while it is needed.
    recordings_dir: Path = field(default_factory=lambda: _SUPPORT / "recordings")
    # Keep the audio after its transcript was written (it is deleted otherwise).
    keep_audio: bool = False
    # Ask whether to record when Teams, Zoom & co. start using the microphone.
    ask_on_calls: bool = True
    # Starts and stops a recording from anywhere, like "ctrl+option+cmd+R"; "": none.
    hotkey: str = "ctrl+option+cmd+R"
    # Take the title and the invitees of the meeting under way from the calendar.
    use_calendar: bool = True
    # A recording stops by itself after this many minutes without sound; 0: never.
    silence_stop_minutes: float = 15.0
    # ... and after this many hours whatever happens; 0: never.
    max_recording_hours: float = 4.0
    # Voice clips of unnamed speakers are deleted after this many days; 0: never.
    clip_days: float = 30.0
    # The cribe-capture binary; capture/build.sh puts it next to the package.
    capture_helper: Path = field(
        default_factory=lambda: Path(__file__).parent / "bin" / "cribe-capture"
    )


# One line per setting, shown in the settings window.
SETTING_HELP = {
    "output_dir": "Folder the transcripts are written to.",
    "user_name": "Your name in the transcript: everything on the microphone track.",
    "microphone": "The microphone that records you.",
    "language": 'Spoken language as a code ("de", "en"), or "auto" to detect it.',
    "unclear_below": (
        'Write a passage as "[unverständlich]" when whisper is less sure than this (0 to 1). '
        "0: never."
    ),
    "ask_on_calls": "Ask whether to record when Teams, Zoom, Webex or a browser call starts.",
    "hotkey": 'Key combination that starts and stops a recording, like "ctrl+option+cmd+R". '
    "Empty: none.",
    "use_calendar": "Take the meeting's title and invitees from the calendar (needs access).",
    "keep_audio": "Keep the audio after its transcript was written. It is deleted otherwise.",
    "silence_stop_minutes": "Stop a recording after this many minutes of silence. 0: never.",
    "max_recording_hours": "Stop a recording after this many hours in any case. 0: never.",
    "clip_days": "Delete the voice clips of unnamed speakers after this many days. 0: never.",
    "match_threshold": "How similar (0 to 1) a voice must be to a known one to get that name.",
    "ask_threshold": "Below this similarity (0 to 1) a voice counts as unknown.",
    "speaker_threshold": (
        "Voices closer than this (0 to 1) count as one person: higher means fewer speakers."
    ),
    "model_path": "The whisper.cpp model file (ggml format).",
    "vad_model_path": "Voice activity model for whisper.cpp; gives turns their true start time.",
    "segmentation_model_path": "Speaker separation model: who speaks when.",
    "embedding_model_path": "Voice fingerprint model.",
    "whisper_cli": "Name or path of the whisper.cpp command line tool.",
    "recordings_dir": "Folder the audio of a recording is kept in while it is needed.",
    "voices_dir": "Folder of the voice library: names and voice fingerprints.",
    "capture_helper": "The cribe-capture program that records microphone and system audio.",
}

_THRESHOLDS = {"match_threshold", "ask_threshold", "speaker_threshold"}


def _coerce(key: str, value: object, source: str) -> object:
    """The value as the setting's type, or a ConfigError naming the setting."""
    kinds = {f.name: type(getattr(Config(), f.name)) for f in fields(Config)}
    if key not in kinds:
        raise ConfigError(f"{source}: unknown setting '{key}'")
    kind = kinds[key]
    if issubclass(kind, Path) and isinstance(value, str) and value.strip():
        return Path(value.strip()).expanduser()
    if kind is bool and isinstance(value, bool):
        return value
    if kind is float and isinstance(value, int | float) and not isinstance(value, bool):
        if key in _THRESHOLDS and not 0 <= value <= 1:
            raise ConfigError(f"{source}: setting '{key}' must be between 0 and 1")
        if value < 0:
            raise ConfigError(f"{source}: setting '{key}' must not be negative")
        return float(value)
    if kind is str and isinstance(value, str) and value.strip():
        return value.strip()
    wanted = {float: "a number", bool: "true or false"}.get(kind, "a text that is not empty")
    raise ConfigError(f"{source}: setting '{key}' must be {wanted}")


def load_config(path: Path = DEFAULT_CONFIG_PATH) -> Config:
    if not path.exists():
        return Config()
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{path}: {error}") from error
    values = {key: _coerce(key, value, str(path)) for key, value in raw.items()}
    return replace(Config(), **values)  # type: ignore[arg-type]


def save_config(path: Path, values: dict[str, object]) -> Config:
    """Check the values and write them as the config file; defaults are left out."""
    checked = {key: _coerce(key, value, "settings") for key, value in values.items()}
    config = replace(Config(), **checked)  # type: ignore[arg-type]
    defaults = Config()
    lines = []
    for item in fields(Config):
        value = getattr(config, item.name)
        if value == getattr(defaults, item.name):
            continue
        if isinstance(value, bool):
            written = "true" if value else "false"
        elif isinstance(value, float):
            written = repr(value)
        else:
            written = json.dumps(str(value), ensure_ascii=False)  # a valid TOML string
        lines.append(f"{item.name} = {written}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return config
