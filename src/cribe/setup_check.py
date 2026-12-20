"""What Cribe needs before it can record and transcribe, and how to get it.

Each component is present or missing. Models at their default paths can be
downloaded; the capture helper can be built where the source is at hand.
"""

import hashlib
import json
import re
import subprocess
import tarfile
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cribe.config import Config, find_program

_SHERPA = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
_BUILD_SCRIPT = Path(__file__).parents[2] / "capture" / "build.sh"

PRIVACY_PANES = {
    "microphone": "x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone",
    "screen": "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture",
    "calendar": "x-apple.systempreferences:com.apple.preference.security?Privacy_Calendars",
}


@dataclass(frozen=True)
class Download:
    url: str
    size: str
    sha256: str  # of the model file as it is stored, after unpacking
    member: str | None = None  # the file to take out, when the download is an archive


_WHISPER = "https://huggingface.co/ggerganov/whisper.cpp/resolve"
_VAD = "https://huggingface.co/ggml-org/whisper-vad/resolve"

# By setting. Offered only while the setting points at its default path. The
# Hugging Face files are pinned to a revision, so the checksums keep matching.
DOWNLOADS = {
    "model_path": Download(
        f"{_WHISPER}/5359861c739e955e79d9a303bcbc70fb988958b1/ggml-large-v3-turbo.bin",
        "1.6 GB",
        "1fc70f774d38eb169993ac391eea357ef47c88757ef72ee5943879b7e8e2bc69",
    ),
    "vad_model_path": Download(
        f"{_VAD}/9ffd54a1e1ee413ddf265af9913beaf518d1639b/ggml-silero-v5.1.2.bin",
        "1 MB",
        "29940d98d42b91fbd05ce489f3ecf7c72f0a42f027e4875919a28fb4c04ea2cf",
    ),
    "segmentation_model_path": Download(
        f"{_SHERPA}/speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2",
        "6 MB",
        "220ad67ca923bef2fa91f2390c786097bf305bceb5e261d4af67b38e938e1079",
        member="sherpa-onnx-pyannote-segmentation-3-0/model.onnx",
    ),
    "embedding_model_path": Download(
        f"{_SHERPA}/speaker-recongition-models/3dspeaker_speech_eres2net_sv_en_voxceleb_16k.onnx",
        "26 MB",
        "c4947caf150b8502fdd75bbe4089b971ab1ec42e90ee3ba547faca2cde44d9ee",
    ),
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        while block := file.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


_TITLES = {
    "whisper_cli": "Transcription program (whisper.cpp)",
    "model_path": "Transcription model (whisper large-v3-turbo)",
    "vad_model_path": "Voice activity model",
    "segmentation_model_path": "Speaker separation model",
    "embedding_model_path": "Voice fingerprint model",
    "capture_helper": "Recording helper",
}
_WITHOUT = {
    "whisper_cli": "Recordings cannot be turned into text. The model alone is not enough.",
    "model_path": "Recordings cannot be turned into text. The program alone is not enough.",
    "vad_model_path": "Turns may get wrong start times and appear in the wrong order.",
    "segmentation_model_path": "The other participants are not told apart.",
    "embedding_model_path": "The other participants are not told apart.",
    "capture_helper": "Nothing can be recorded.",
}

Fetch = Callable[[str, Path, Callable[[int], None]], None]


def fetch(url: str, target: Path, on_percent: Callable[[int], None]) -> None:
    """Download to the target path; the file appears there only when it is complete.

    Done with curl, which trusts what macOS trusts. Python's own HTTPS does not
    on every installation, and not behind a company's inspecting proxy.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    head = subprocess.run(
        ["curl", "-fsSIL", "--max-time", "60", url],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    sizes = re.findall(r"(?im)^content-length:\s*(\d+)", head.stdout)
    total = int(sizes[-1]) if sizes else 0  # the last one: after the redirects

    download = subprocess.Popen(
        ["curl", "-fsSL", "--connect-timeout", "60", "-o", str(part), url],
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    while download.poll() is None:
        if total and part.exists():
            on_percent(min(99, part.stat().st_size * 100 // total))
        time.sleep(0.5)
    if download.returncode != 0:
        part.unlink(missing_ok=True)
        said = download.stderr.read().strip() if download.stderr else ""
        raise OSError(said.removeprefix("curl: ") or f"curl failed with code {download.returncode}")
    on_percent(100)
    part.replace(target)


def _short(path: str) -> str:
    """The path as people write it: `~` for the home folder."""
    home = str(Path.home())
    return "~" + path[len(home) :] if path.startswith(home + "/") else path


class Setup:
    def __init__(
        self,
        config: Config,
        fetch: Fetch = fetch,
        downloads: dict[str, Download] | None = None,
    ) -> None:
        self._config = config
        self._fetch = fetch
        self._downloads = DOWNLOADS if downloads is None else downloads
        self._busy: dict[str, str] = {}  # component -> what is going on
        self._errors: dict[str, str] = {}
        self._threads: list[threading.Thread] = []

    def use(self, config: Config) -> None:
        self._config = config

    def _present(self, key: str) -> bool:
        value = getattr(self._config, key)
        if key == "whisper_cli":
            return find_program(value) is not None
        return Path(value).is_file()

    def _action(self, key: str) -> tuple[str, str, str]:
        """(action, button label, hint) for a missing component."""
        defaults = Config()
        if key == "whisper_cli":
            if getattr(self._config, key) != getattr(defaults, key):
                return "", "", "The program set in Settings was not found."
            if find_program("brew"):
                return "brew", "Install with Homebrew", ""
            return (
                "",
                "",
                "Needs Homebrew, the usual installer for such tools on a Mac: set it up as "
                "shown on brew.sh, then come back here (or run: brew install whisper-cpp).",
            )
        if key == "capture_helper":
            if _BUILD_SCRIPT.exists() and find_program("swiftc"):
                return "build", "Build", ""
            return "", "", "Build it in Terminal, in Cribe's folder: make capture"
        if getattr(self._config, key) != getattr(defaults, key):
            return "", "", "The file set in Settings does not exist."
        return "download", f"Download ({self._downloads[key].size})", ""

    def components(self) -> list[dict[str, Any]]:
        rows = []
        for key, title in _TITLES.items():
            present = self._present(key)
            action, label, hint = ("", "", "") if present else self._action(key)
            rows.append(
                {
                    "key": key,
                    "title": title,
                    "ok": present,
                    "detail": _short(str(getattr(self._config, key))),
                    "without": "" if present else _WITHOUT[key],
                    "action": action,
                    "action_label": label,
                    "hint": hint,
                    "busy": self._busy.get(key, ""),
                    "error": self._errors.get(key, ""),
                }
            )
        return rows

    def _run(self, key: str, start: str, work: Callable[[], None]) -> None:
        if key in self._busy:
            return
        self._busy[key] = start
        self._errors.pop(key, None)

        def job() -> None:
            try:
                work()
            except Exception as error:
                self._errors[key] = str(error)
            finally:
                self._busy.pop(key, None)

        thread = threading.Thread(target=job, daemon=True)
        self._threads.append(thread)
        thread.start()

    def wait(self) -> None:
        for thread in self._threads:
            thread.join()

    def download(self, key: str) -> None:
        """Fetch a missing model in the background; `components` shows the progress."""
        if key not in self._downloads or self._present(key):
            return
        if self._action(key)[0] != "download":
            return
        source, target = self._downloads[key], Path(getattr(self._config, key))

        def progress(percent: int) -> None:
            self._busy[key] = f"Downloading … {percent}%"

        def work() -> None:
            """Download beside the target, check it, and only then put it in place."""
            target.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=target.parent, prefix=".download-") as folder:
                fetched = Path(folder) / "fetched"
                self._fetch(source.url, fetched, progress)
                model = fetched
                if source.member is not None:
                    model = Path(folder) / "model"
                    with tarfile.open(fetched) as tar:
                        member = tar.extractfile(source.member)
                        if member is None:
                            raise RuntimeError(f"{source.member} is not in the download")
                        model.write_bytes(member.read())
                self._busy[key] = "Checking …"
                if _sha256(model) != source.sha256:
                    raise RuntimeError(
                        "the downloaded file is not the expected one (checksum differs); "
                        "nothing was installed"
                    )
                model.replace(target)

        self._run(key, "Downloading …", work)

    def install_whisper(self) -> None:
        """Install whisper.cpp with Homebrew, in the background."""
        brew = find_program("brew")

        def work() -> None:
            done = subprocess.run(
                [str(brew), "install", "whisper-cpp"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=1800,
            )
            if done.returncode != 0:
                said = (done.stderr.strip() or done.stdout.strip()).splitlines()
                raise RuntimeError(said[-1] if said else "Homebrew could not install it")

        if brew and self._action("whisper_cli")[0] == "brew" and not self._present("whisper_cli"):
            self._run("whisper_cli", "Installing … this can take a few minutes", work)

    def build_helper(self) -> None:
        def work() -> None:
            done = subprocess.run(
                [str(_BUILD_SCRIPT)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if done.returncode != 0:
                raise RuntimeError(
                    done.stderr.strip().splitlines()[-1] if done.stderr else "failed"
                )

        if self._action("capture_helper")[0] == "build" and not self._present("capture_helper"):
            self._run("capture_helper", "Building …", work)

    # --- permissions, asked of the helper because it is the one that records

    def _helper(self, flag: str, timeout: float) -> dict[str, str]:
        unknown = {"microphone": "unknown", "screen": "unknown"}
        if not self._present("capture_helper"):
            return unknown
        try:
            done = subprocess.run(
                [str(self._config.capture_helper), flag],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
            state = json.loads(done.stdout.strip().splitlines()[-1])
            return {"microphone": state["microphone"], "screen": state["screen"]}
        except (OSError, ValueError, KeyError, IndexError, subprocess.TimeoutExpired):
            return unknown

    def microphones(self) -> list[dict[str, Any]]:
        """The microphones macOS knows: name, whether Bluetooth, whether the system's default."""
        if not self._present("capture_helper"):
            return []
        try:
            done = subprocess.run(
                [str(self._config.capture_helper), "--list-microphones"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5,
            )
            devices: list[dict[str, Any]] = json.loads(done.stdout.strip().splitlines()[-1])[
                "devices"
            ]
            return devices
        except (OSError, ValueError, KeyError, IndexError, subprocess.TimeoutExpired):
            return []

    def permissions(self) -> dict[str, str]:
        """State of both permissions.

        microphone: granted, denied, not asked or unknown; screen: granted, not
        granted or unknown.
        """
        return self._helper("--check", 5)

    def request_permissions(self) -> None:
        """Make macOS ask. Returns at once; the questions appear on their own."""
        if self._present("capture_helper"):
            subprocess.Popen(
                [str(self._config.capture_helper), "--request-permissions"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

    def open_privacy_settings(self, which: str) -> None:
        if which in PRIVACY_PANES:
            subprocess.run(["open", PRIVACY_PANES[which]], check=False)
