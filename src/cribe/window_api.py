"""Everything the window's page can ask for, as plain data. No user interface here."""

import base64
import subprocess
from collections.abc import Callable
from dataclasses import fields
from pathlib import Path
from typing import Any

from cribe.benchmark import REFERENCE_FILE, make_reference
from cribe.calendar_event import current_event
from cribe.config import SETTING_HELP, Config, ConfigError, load_config, save_config
from cribe.control import CONTROL_SOCKET, send
from cribe.recordings import discard, kept_recording, note_transcript, unfinished_recordings
from cribe.setup_check import Setup
from cribe.transcript import Transcript, file_name, free_path, parse, with_title
from cribe.voices import (
    clip_file,
    dismiss_pending,
    expire_clips,
    load_pending,
    move_pending,
    name_speaker,
    open_library,
    rename_speaker,
)

PAGE = Path(__file__).with_name("window.html")  # what the window shows

_SAMPLE_CHARACTERS = 200


# Languages offered in Settings; any other whisper code can still be typed into the file.
_LANGUAGES = {
    "auto": "Detect it (German, Swiss German, English, ...)",
    "de": "German, also Swiss German (written as Standard German)",
    "en": "English",
    "fr": "French",
    "it": "Italian",
}


def _move_to_trash(path: Path) -> None:
    """Into the Finder's Trash, where it can be put back."""
    from Foundation import NSURL, NSFileManager  # type: ignore[import-not-found,unused-ignore]

    moved, _, error = NSFileManager.defaultManager().trashItemAtURL_resultingItemURL_error_(
        NSURL.fileURLWithPath_(str(path)), None, None
    )
    if not moved:
        raise OSError(f"could not move {path.name} to the Trash: {error}")


def _plain(value: object) -> object:
    return value if isinstance(value, bool | float) else str(value)


class WindowApi:
    def __init__(
        self,
        config: Config,
        config_path: Path,
        control_socket: Path = CONTROL_SOCKET,
        setup: Setup | None = None,
        trash: Callable[[Path], None] = _move_to_trash,
        choose: Callable[[str, str], str | None] = lambda kind, current: None,
    ) -> None:
        """`choose(kind, current)` shows a "folder" or "file" dialog; None if cancelled."""
        self._config = config
        self._config_path = config_path
        self._control_socket = control_socket
        self._setup = setup or Setup(config)
        self._trash = trash
        self._choose = choose
        expire_clips(config)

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
            "title": transcript.title,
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
            "has_audio": kept_recording(self._config, path) is not None,
            "invited": transcript.invited,
        }

    def set_title(self, name: str, title: str) -> dict[str, Any]:
        """Give the meeting a title; the file is renamed to match. Returns the meeting."""
        path = self._file(name)
        transcript = self._read(path)
        if transcript is None:
            raise ValueError(f"'{name}' is not a Cribe transcript")
        text = with_title(path.read_text(encoding="utf-8"), title)
        target = self._config.output_dir / file_name(transcript.start, " ".join(title.split()))
        if target != path:
            target = free_path(target)
        path.write_text(text, encoding="utf-8")
        if target != path:
            audio = kept_recording(self._config, path)
            path.rename(target)
            move_pending(self._config, path, target)
            if audio:
                note_transcript(audio, target)
        return self.meeting(target.name)

    def delete_meeting(self, name: str) -> list[dict[str, Any]]:
        """Move the transcript, and its audio if kept, to the Trash. Returns the meetings."""
        path = self._file(name)
        audio = kept_recording(self._config, path)
        self._trash(path)
        if audio:
            self._trash(audio)
        dismiss_pending(self._config, path)
        return self.meetings()

    def make_reference(self, name: str) -> dict[str, Any]:
        """Copy about the first 10 minutes into a benchmark reference; opens it to correct."""
        path = self._file(name)
        audio = kept_recording(self._config, path)
        if audio is None:
            return {"error": "Only a meeting whose audio was kept can become a reference."}
        try:
            folder = make_reference(path, audio, self._config.recordings_dir.parent / "references")
        except OSError as error:
            return {"error": str(error)}
        subprocess.run(["open", str(folder / REFERENCE_FILE)], check=False)
        return {"folder": str(folder)}

    def process_again(self, name: str) -> dict[str, Any]:
        """Write a new transcript from the kept audio; the old one stays."""
        return self._control("process", transcript=self._file(name).name)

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

    def rename_speaker(self, name: str, old: str, new: str) -> dict[str, Any]:
        """Correct any speaker's name in this transcript; the voice library stays as it is."""
        try:
            rename_speaker(self._file(name), old, new, self._config)
        except ValueError as error:
            return {"error": str(error)}
        return self.meeting(name)

    def rename_voice(self, old: str, new: str) -> dict[str, Any]:
        try:
            open_library(self._config).rename(old, new)
        except ValueError as error:
            return {"error": str(error)}
        return {"voices": self.voices()}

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
            row = {
                "name": name,
                "kind": kind,
                "value": _plain(value),
                "default": _plain(default),
                "help": SETTING_HELP[name],
            }
            if name == "microphone":
                row |= {"kind": "choice", "options": self._microphone_options(str(value))}
            elif name == "language":
                options = [{"value": code, "label": label} for code, label in _LANGUAGES.items()]
                if value not in _LANGUAGES:
                    options.append({"value": str(value), "label": str(value)})
                row |= {"kind": "choice", "options": options}
            elif isinstance(default, Path):
                row["kind"] = "folder" if name.endswith("_dir") else "file"
            elif kind == "number" and "(0 to 1)" in SETTING_HELP[name]:
                row["max"] = 1
            rows.append(row)
        assert {row["name"] for row in rows} == {item.name for item in fields(Config)}
        return rows

    def _microphone_options(self, current: str) -> list[dict[str, str]]:
        options = [
            {"value": "auto", "label": "Automatic (never a Bluetooth headset's microphone)"},
            {"value": "default", "label": "The Mac's current input"},
        ]
        for device in self._setup.microphones():
            label = device["name"] + (" (Bluetooth)" if device.get("bluetooth") else "")
            options.append({"value": device["name"], "label": label})
        if current not in {option["value"] for option in options}:
            options.append({"value": current, "label": f"{current} (not connected)"})
        return options

    def calendar_now(self) -> dict[str, Any]:
        """The calendar's meeting under way, to offer its title: {"title": ..} or {}."""
        event = current_event(self._config)
        return {"title": event.title, "invited": event.invited} if event else {}

    def choose_path(self, kind: str, current: str) -> str:
        """Let the user pick a folder or file; "" if they cancelled."""
        return self._choose(kind, current) or ""

    def save_settings(self, values: dict[str, Any]) -> dict[str, Any]:
        """Write the config file and tell the menu bar app: {"ok": True, ...} or {"error": ...}.

        `applied` is False while a recording is under way: the new settings then
        count from the next recording on.
        """
        try:
            save_config(self._config_path, values)
            self._config = load_config(self._config_path)
        except ConfigError as error:
            return {"error": str(error).removeprefix("settings: ")}
        self._setup.use(self._config)
        reply = self._control("reload")
        return {
            "ok": True,
            "app_running": reply["app_running"],
            "applied": not reply.get("settings_pending", False),
        }

    # --- setup

    def setup(self) -> dict[str, Any]:
        """What Cribe needs to work, what is missing, and the state of the permissions."""
        components = self._setup.components()
        permissions = self._setup.permissions()
        ready = (
            all(row["ok"] for row in components)
            and permissions["microphone"] in ("granted", "unknown")
            and permissions["screen"] in ("granted", "unknown")
        )
        return {"components": components, "permissions": permissions, "ready": ready}

    def download(self, key: str) -> dict[str, Any]:
        self._setup.download(key)
        return self.setup()

    def install_whisper(self) -> dict[str, Any]:
        self._setup.install_whisper()
        return self.setup()

    def build_helper(self) -> dict[str, Any]:
        self._setup.build_helper()
        return self.setup()

    def request_permissions(self) -> None:
        self._setup.request_permissions()

    def open_privacy_settings(self, which: str) -> None:
        self._setup.open_privacy_settings(which)

    # --- recording, through the menu bar app

    def _control(self, command: str, **fields: str) -> dict[str, Any]:
        reply = send(self._control_socket, command, fields)
        return {"app_running": True, **reply} if reply else {"app_running": False}

    def status(self) -> dict[str, Any]:
        return self._control("status")

    def start_recording(self, title: str = "") -> dict[str, Any]:
        """Only to be called after the user answered the consent question with Yes."""
        return self._control("start", title=title)

    def set_recording_title(self, title: str) -> dict[str, Any]:
        """The title of the meeting being recorded, for its transcript."""
        return self._control("title", title=title)

    def stop_recording(self) -> dict[str, Any]:
        return self._control("stop")

    def process_left_over(self) -> dict[str, Any]:
        return self._control("retry")

    def discard_left_over(self) -> dict[str, Any]:
        """Delete the oldest recording that has no transcript, audio and all.

        Only to be called after the user confirmed it. Refused while the app is
        busy, because it may be working on that very recording.
        """
        status = self.status()
        if status["app_running"] and status["state"] != "idle":
            return {**status, "error": "Cribe is busy; try again when it is ready."}
        left = unfinished_recordings(self._config)
        if left:
            discard(left[0], self._config)
        return self.status()
