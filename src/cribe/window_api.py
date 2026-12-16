"""Everything the window's page can ask for, as plain data. No user interface here."""

import base64
import subprocess
from dataclasses import fields
from pathlib import Path
from typing import Any

from cribe.config import SETTING_HELP, Config, ConfigError, load_config, save_config
from cribe.control import send, socket_path
from cribe.transcript import Transcript, parse
from cribe.voices import (
    clip_file,
    dismiss_pending,
    load_pending,
    name_speaker,
    open_library,
)

_SAMPLE_CHARACTERS = 200


def _plain(value: object) -> object:
    return value if isinstance(value, bool | float) else str(value)


class WindowApi:
    def __init__(self, config: Config, config_path: Path) -> None:
        self._config = config
        self._config_path = config_path

    # --- meetings

    def _file(self, name: str) -> Path:
        """The transcript with this file name; nothing outside the output folder."""
        path = self._config.output_dir / name
        if Path(name).name != name or path.suffix != ".md" or not path.is_file():
            raise ValueError(f"no transcript named '{name}'")
        return path

    def _read(self, path: Path) -> Transcript | None:
        try:
            text = path.read_text(encoding="utf-8")
            if not text.startswith("---\n") or "cribe_version:" not in text.split("---\n", 2)[1]:
                return None  # some other Markdown file
            return parse(text)
        except (OSError, ValueError, KeyError, IndexError):
            return None

    def _summary(self, path: Path, transcript: Transcript) -> dict[str, Any]:
        unnamed, _ = load_pending(self._config, path)
        return {
            "file": path.name,
            "date": f"{transcript.start:%d.%m.%Y}",
            "start": f"{transcript.start:%H:%M}",
            "duration_min": round((transcript.end - transcript.start).total_seconds() / 60),
            "speakers": transcript.speakers,
            "warnings": transcript.warnings,
            "unnamed": len(unnamed),
        }

    def meetings(self) -> list[dict[str, Any]]:
        """Every Cribe transcript in the output folder, newest first."""
        folder = self._config.output_dir
        if not folder.is_dir():
            return []
        found = []
        for path in folder.glob("*.md"):
            transcript = self._read(path)
            if transcript:
                found.append((transcript.start, self._summary(path, transcript)))
        return [summary for _, summary in sorted(found, key=lambda pair: pair[0], reverse=True)]

    def meeting(self, name: str) -> dict[str, Any]:
        path = self._file(name)
        transcript = self._read(path)
        if transcript is None:
            raise ValueError(f"'{name}' is not a Cribe transcript")
        fingerprints, uncertain = load_pending(self._config, path)
        unnamed = []
        for label in fingerprints:
            said = [turn.text for turn in transcript.turns if turn.speaker == label]
            sample = max(said, key=len, default="")
            if len(sample) > _SAMPLE_CHARACTERS:
                sample = sample[:_SAMPLE_CHARACTERS].rsplit(" ", 1)[0] + " …"
            unnamed.append(
                {
                    "label": label,
                    "sample": sample,
                    "candidate": uncertain.get(label, ""),
                    "has_clip": clip_file(self._config, path, label).exists(),
                }
            )
        return {
            **self._summary(path, transcript),
            "path": str(path),
            "me": self._config.user_name,
            "turns": [
                {
                    "time": f"{int(t.start) // 3600:02d}:{int(t.start) % 3600 // 60:02d}"
                    f":{int(t.start) % 60:02d}",
                    "speaker": t.speaker,
                    "text": t.text,
                }
                for t in transcript.turns
            ],
            "unnamed_speakers": unnamed,
        }

    def open_in_editor(self, name: str) -> None:
        subprocess.run(["open", str(self._file(name))], check=False)

    def show_in_finder(self, name: str) -> None:
        subprocess.run(["open", "-R", str(self._file(name))], check=False)

    # --- speakers and voices

    def clip(self, name: str, label: str) -> str:
        """The speaker's voice sample as a data URL the page can play; "" if there is none."""
        clip = clip_file(self._config, self._file(name), label)
        if Path(label).name != label or not clip.exists():
            return ""
        return "data:audio/wav;base64," + base64.b64encode(clip.read_bytes()).decode()

    def name_speaker(self, name: str, label: str, person: str) -> dict[str, Any]:
        """Name a speaker; returns the meeting as it is now, or {"error": ...}."""
        try:
            name_speaker(self._file(name), label, person, self._config)
        except ValueError as error:
            return {"error": str(error)}
        return self.meeting(name)

    def dismiss_unnamed(self, name: str) -> dict[str, Any]:
        dismiss_pending(self._config, self._file(name))
        return self.meeting(name)

    def voices(self) -> list[str]:
        return open_library(self._config).names()

    def forget_voice(self, person: str) -> list[str]:
        open_library(self._config).forget(person)
        return self.voices()

    # --- settings

    def settings(self) -> list[dict[str, Any]]:
        defaults = Config()
        rows = []
        for name in SETTING_HELP:  # in the order worth reading
            value, default = getattr(self._config, name), getattr(defaults, name)
            kind = {bool: "bool", float: "number"}.get(type(default), "text")
            rows.append(
                {
                    "name": name,
                    "kind": kind,
                    "value": _plain(value),
                    "default": _plain(default),
                    "help": SETTING_HELP[name],
                }
            )
        assert {row["name"] for row in rows} == {item.name for item in fields(Config)}
        return rows

    def save_settings(self, values: dict[str, Any]) -> dict[str, Any]:
        """Write the config file: {"ok": True} or {"error": ...}. Applies after a restart."""
        try:
            save_config(self._config_path, values)
            self._config = load_config(self._config_path)
        except ConfigError as error:
            return {"error": str(error).removeprefix("settings: ")}
        return {"ok": True}

    # --- recording, through the menu bar app

    def _control(self, command: str) -> dict[str, Any]:
        reply = send(socket_path(self._config), command)
        return {"app_running": True, **reply} if reply else {"app_running": False}

    def status(self) -> dict[str, Any]:
        return self._control("status")

    def start_recording(self) -> dict[str, Any]:
        """Only to be called after the user answered the consent question with Yes."""
        return self._control("start")

    def stop_recording(self) -> dict[str, Any]:
        return self._control("stop")

    def process_left_over(self) -> dict[str, Any]:
        return self._control("retry")
