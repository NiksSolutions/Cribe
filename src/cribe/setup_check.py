"""What Cribe needs before it can record and transcribe, and how to get it.

Each component is present or missing. Models at their default paths can be
downloaded; the capture helper can be built where the source is at hand.
"""

import json
import shutil
import subprocess
import tarfile
import tempfile
import threading
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cribe.config import Config

_SHERPA = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
_BUILD_SCRIPT = Path(__file__).parents[2] / "capture" / "build.sh"

PRIVACY_PANES = {
    "microphone": "x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone",
    "screen": "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture",
}


@dataclass(frozen=True)
class Download:
    url: str
    size: str
    member: str | None = None  # the file to take out, when the download is an archive


# By setting. Offered only while the setting points at its default path.
DOWNLOADS = {
    "model_path": Download(
        "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo.bin",
        "1.6 GB",
    ),
    "vad_model_path": Download(
        "https://huggingface.co/ggml-org/whisper-vad/resolve/main/ggml-silero-v5.1.2.bin", "1 MB"
    ),
    "segmentation_model_path": Download(
        f"{_SHERPA}/speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2",
        "6 MB",
        member="sherpa-onnx-pyannote-segmentation-3-0/model.onnx",
    ),
    "embedding_model_path": Download(
        f"{_SHERPA}/speaker-recongition-models/3dspeaker_speech_eres2net_sv_en_voxceleb_16k.onnx",
        "26 MB",
    ),
}

_TITLES = {
    "whisper_cli": "Whisper program (whisper.cpp)",
    "model_path": "Whisper model",
    "vad_model_path": "Voice activity model",
    "segmentation_model_path": "Speaker separation model",
    "embedding_model_path": "Voice fingerprint model",
    "capture_helper": "Recording helper",
}
_WITHOUT = {
    "whisper_cli": "Nothing can be transcribed.",
    "model_path": "Nothing can be transcribed.",
    "vad_model_path": "Turns may get wrong start times and appear in the wrong order.",
    "segmentation_model_path": "The other participants are not told apart.",
    "embedding_model_path": "The other participants are not told apart.",
    "capture_helper": "Nothing can be recorded.",
}

Fetch = Callable[[str, Path, Callable[[int], None]], None]


def fetch(url: str, target: Path, on_percent: Callable[[int], None]) -> None:
    """Download to the target path; the file appears there only when it is complete."""
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    with urllib.request.urlopen(url, timeout=60) as response, part.open("wb") as out:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        while block := response.read(1 << 20):
            out.write(block)
            done += len(block)
            if total:
                on_percent(done * 100 // total)
    part.replace(target)


class Setup:
    def __init__(self, config: Config, fetch: Fetch = fetch) -> None:
        self._config = config
        self._fetch = fetch
        self._busy: dict[str, str] = {}  # component -> what is going on
        self._errors: dict[str, str] = {}
        self._threads: list[threading.Thread] = []

    def use(self, config: Config) -> None:
        self._config = config

    def _present(self, key: str) -> bool:
        value = getattr(self._config, key)
        if key == "whisper_cli":
            return shutil.which(value) is not None
        return Path(value).is_file()

    def _action(self, key: str) -> tuple[str, str, str]:
        """(action, button label, hint) for a missing component."""
        defaults = Config()
        if key == "whisper_cli":
            return "", "", "Install it in Terminal: brew install whisper-cpp"
        if key == "capture_helper":
            if _BUILD_SCRIPT.exists() and shutil.which("swiftc"):
                return "build", "Build", ""
            return "", "", "Build it in Terminal, in Cribe's folder: make capture"
        if getattr(self._config, key) != getattr(defaults, key):
            return "", "", "The file set in Settings does not exist."
        return "download", f"Download ({DOWNLOADS[key].size})", ""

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
                    "detail": str(getattr(self._config, key)),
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
        if key not in DOWNLOADS or self._present(key) or self._action(key)[0] != "download":
            return
        source, target = DOWNLOADS[key], Path(getattr(self._config, key))

        def progress(percent: int) -> None:
            self._busy[key] = f"Downloading … {percent}%"

        def work() -> None:
            if source.member is None:
                self._fetch(source.url, target, progress)
                return
            with tempfile.TemporaryDirectory() as folder:
                archive = Path(folder) / "archive"
                self._fetch(source.url, archive, progress)
                with tarfile.open(archive) as tar:
                    member = tar.extractfile(source.member)
                    if member is None:
                        raise RuntimeError(f"{source.member} is not in the download")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(member.read())

        self._run(key, "Downloading …", work)

    def build_helper(self) -> None:
        def work() -> None:
            done = subprocess.run([str(_BUILD_SCRIPT)], capture_output=True, text=True)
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
                timeout=timeout,
            )
            state = json.loads(done.stdout.strip().splitlines()[-1])
            return {"microphone": state["microphone"], "screen": state["screen"]}
        except (OSError, ValueError, KeyError, IndexError, subprocess.TimeoutExpired):
            return unknown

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
