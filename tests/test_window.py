import wave
from pathlib import Path

import pytest
from conftest import FakeTranscriber, seg, write_wav
from test_speakers import FakeSpeakers

from cribe.config import Config, load_config
from cribe.pipeline import process
from cribe.speakers import SpeakerSpan
from cribe.transcriber import TrackTranscript
from cribe.voices import clip_file, open_library
from cribe.window_api import WindowApi

ANNA, BEN = [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]


@pytest.fixture
def config(tmp_path: Path) -> Config:
    return Config(
        output_dir=tmp_path / "out",
        voices_dir=tmp_path / "voices",
        recordings_dir=tmp_path / "recordings",
        keep_audio=True,  # only for recordings in recordings_dir; see kept()
        user_name="Kim",
    )


@pytest.fixture
def api(config: Config, tmp_path: Path) -> WindowApi:
    return WindowApi(config, tmp_path / "config.toml", control_socket=tmp_path / "no.sock")


def meeting(tmp_path: Path, config: Config, day: int = 15, known: bool = False) -> Path:
    """A meeting with two remote voices, 20 seconds of audio on the system track."""
    folder = tmp_path / f"rec{day}"
    folder.mkdir()
    write_wav(folder / "mic.wav", 20, rate=1000)
    write_wav(folder / "system.wav", 20, rate=1000)
    (folder / "session.json").write_text(f'{{"start": "2026-12-{day}T14:00:00"}}')
    transcriber = FakeTranscriber(
        {
            "mic.wav": TrackTranscript([seg(0, 1, "Hallo zusammen.")], "de"),
            "system.wav": TrackTranscript(
                [
                    seg(2, 4, "Kurz."),
                    seg(5, 17, "Eine deutlich längere Antwort."),
                    seg(18, 19, "Ja."),
                ],
                "de",
            ),
        }
    )
    speakers = FakeSpeakers(
        [SpeakerSpan(2, 4, 0), SpeakerSpan(5, 17, 1), SpeakerSpan(18, 19, 0)], {0: ANNA, 1: BEN}
    )
    if known:
        open_library(config).add("Anna Meier", ANNA)
    return process(folder, config, transcriber, speakers, open_library(config))


def test_meetings_are_listed_newest_first_and_other_files_ignored(
    api: WindowApi, config: Config, tmp_path: Path
) -> None:
    assert api.meetings() == []
    meeting(tmp_path, config, day=14)
    meeting(tmp_path, config, day=15)
    (config.output_dir / "notes.md").write_text("# just a note\n")
    (config.output_dir / "other.md").write_text("---\ntags: [x]\n---\nNot ours.\n")
    listed = api.meetings()
    assert [m["file"] for m in listed] == ["2026-12-15 1400.md", "2026-12-14 1400.md"]
    assert listed[0] == {
        "file": "2026-12-15 1400.md",
        "date": "15.12.2026",
        "start": "14:00",
        "duration_min": 0,
        "speakers": ["Kim", "Speaker 1", "Speaker 2"],
        "warnings": [],
        "unnamed": 2,
        "title": "",
    }


def test_a_meeting_shows_its_turns_and_unnamed_speakers(
    api: WindowApi, config: Config, tmp_path: Path
) -> None:
    path = meeting(tmp_path, config)
    shown = api.meeting(path.name)
    assert shown["turns"][1] == {"time": "00:00:02", "speaker": "Speaker 1", "text": "Kurz."}
    assert shown["unnamed_speakers"] == [
        {"label": "Speaker 1", "sample": "Kurz.", "candidate": "", "has_clip": True},
        {
            "label": "Speaker 2",
            "sample": "Eine deutlich längere Antwort.",
            "candidate": "",
            "has_clip": True,
        },
    ]


def test_file_names_outside_the_output_folder_are_refused(
    api: WindowApi, config: Config, tmp_path: Path
) -> None:
    meeting(tmp_path, config)
    (tmp_path / "secret.md").write_text("---\ncribe_version: 1\n---\n")
    for name in ("../secret.md", str(tmp_path / "secret.md"), "missing.md", "notes.txt"):
        with pytest.raises(ValueError):
            api.meeting(name)
        with pytest.raises(ValueError):
            api.clip(name, "Speaker 1")


def test_clip_is_the_longest_stretch_capped_at_eight_seconds(
    api: WindowApi, config: Config, tmp_path: Path
) -> None:
    path = meeting(tmp_path, config)

    def seconds(label: str) -> float:
        with wave.open(str(clip_file(config, path, label)), "rb") as clip:
            return clip.getnframes() / clip.getframerate()

    assert seconds("Speaker 1") == pytest.approx(2.0)  # 2-4, not the shorter 18-19
    assert seconds("Speaker 2") == pytest.approx(8.0)  # 12 seconds long, capped
    assert api.clip(path.name, "Speaker 1").startswith("data:audio/wav;base64,UklGR")
    assert api.clip(path.name, "Speaker 9") == ""


def test_known_speakers_get_no_clip(api: WindowApi, config: Config, tmp_path: Path) -> None:
    path = meeting(tmp_path, config, known=True)
    shown = api.meeting(path.name)
    assert shown["speakers"] == ["Kim", "Anna Meier", "Speaker 1"]
    assert [s["label"] for s in shown["unnamed_speakers"]] == ["Speaker 1"]
    assert not clip_file(config, path, "Anna Meier").exists()


def test_naming_in_the_window_renames_remembers_and_removes_the_clip(
    api: WindowApi, config: Config, tmp_path: Path
) -> None:
    path = meeting(tmp_path, config)
    shown = api.name_speaker(path.name, "Speaker 2", "Ben Roth")
    assert shown["speakers"] == ["Kim", "Speaker 1", "Ben Roth"]
    assert [s["label"] for s in shown["unnamed_speakers"]] == ["Speaker 1"]
    assert not clip_file(config, path, "Speaker 2").exists()
    assert clip_file(config, path, "Speaker 1").exists()
    assert api.voices() == ["Ben Roth"]
    assert api.meetings()[0]["unnamed"] == 1
    assert "error" in api.name_speaker(path.name, "Speaker 2", "Again")
    assert "error" in api.name_speaker(path.name, "Speaker 1", "  ")


def test_dismiss_removes_fingerprints_and_clips_but_not_labels(
    api: WindowApi, config: Config, tmp_path: Path
) -> None:
    path = meeting(tmp_path, config)
    shown = api.dismiss_unnamed(path.name)
    assert shown["unnamed_speakers"] == [] and "Speaker 1" in shown["speakers"]
    assert [p for p in (config.voices_dir / "pending").rglob("*") if p.is_file()] == []


def test_forget_voice(api: WindowApi, config: Config) -> None:
    open_library(config).add("Anna Meier", ANNA)
    assert api.forget_voice("Anna Meier") == []


def test_settings_show_every_setting_with_help(api: WindowApi) -> None:
    rows = {row["name"]: row for row in api.settings()}
    assert rows["user_name"] == {
        "name": "user_name",
        "kind": "text",
        "value": "Kim",
        "default": "Me",
        "help": "Your name in the transcript: everything on the microphone track.",
    }
    assert rows["keep_audio"]["kind"] == "bool" and rows["keep_audio"]["value"] is True
    assert rows["match_threshold"]["kind"] == "number"


def test_saved_settings_are_read_back_and_defaults_left_out(api: WindowApi, tmp_path: Path) -> None:
    values = {row["name"]: row["default"] for row in api.settings()}
    values |= {"user_name": 'Kim "K" Muster', "keep_audio": True, "match_threshold": 0.7}
    values["output_dir"] = "~/Meetings"
    assert api.save_settings(values) == {"ok": True, "app_running": False, "applied": True}
    file = tmp_path / "config.toml"
    assert sorted(line.split(" = ")[0] for line in file.read_text().splitlines()) == [
        "keep_audio",
        "match_threshold",
        "output_dir",
        "user_name",
    ]
    config = load_config(file)
    assert config.user_name == 'Kim "K" Muster' and config.keep_audio is True
    assert config.match_threshold == 0.7 and config.output_dir == Path.home() / "Meetings"
    assert {row["name"]: row["value"] for row in api.settings()}["user_name"] == 'Kim "K" Muster'


@pytest.mark.parametrize(
    ("change", "named"),
    [
        ({"match_threshold": "high"}, "match_threshold"),
        ({"ask_threshold": 1.5}, "ask_threshold"),
        ({"user_name": ""}, "user_name"),
        ({"keep_audio": "yes"}, "keep_audio"),
    ],
)
def test_invalid_settings_are_refused_and_nothing_is_written(
    api: WindowApi, tmp_path: Path, change: dict, named: str
) -> None:
    result = api.save_settings(change)
    assert named in result["error"]
    assert not (tmp_path / "config.toml").exists()


def test_without_the_menu_bar_app_the_status_says_so(api: WindowApi) -> None:
    assert api.status() == {"app_running": False}
    assert api.start_recording() == {"app_running": False}


def test_the_page_only_uses_what_the_api_offers() -> None:
    """Every `api.something(` in the page is a method of WindowApi."""
    import re

    from cribe.window_api import PAGE

    called = set(re.findall(r"\bapi\.(\w+)\(", PAGE.read_text(encoding="utf-8")))
    offered = {name for name in dir(WindowApi) if not name.startswith("_")}
    assert called and called <= offered
    assert "Have all participants agreed to being recorded?" in PAGE.read_text(encoding="utf-8")


def test_any_speaker_can_be_renamed_in_a_transcript(
    api: WindowApi, config: Config, tmp_path: Path
) -> None:
    path = meeting(tmp_path, config, known=True)  # Anna Meier was recognised
    shown = api.rename_speaker(path.name, "Anna Meier", "Anna Maier")
    assert shown["speakers"] == ["Kim", "Anna Maier", "Speaker 1"]
    assert "**[00:00:02] Anna Maier:** Kurz." in path.read_text(encoding="utf-8")
    assert api.voices() == ["Anna Meier"]  # correcting a transcript leaves the voices alone

    assert api.rename_speaker(path.name, "Kim", "Kim Muster")["speakers"][0] == "Kim Muster"
    assert "no speaker 'Nobody'" in api.rename_speaker(path.name, "Nobody", "X")["error"]
    assert "empty" in api.rename_speaker(path.name, "Anna Maier", " ")["error"]


def test_renaming_an_unnamed_speaker_also_remembers_the_voice(
    api: WindowApi, config: Config, tmp_path: Path
) -> None:
    path = meeting(tmp_path, config)
    api.rename_speaker(path.name, "Speaker 2", "Ben Roth")
    assert api.voices() == ["Ben Roth"]


def test_renaming_onto_someone_already_in_the_meeting_merges_them(
    api: WindowApi, config: Config, tmp_path: Path
) -> None:
    path = meeting(tmp_path, config)
    api.rename_speaker(path.name, "Speaker 1", "Anna Meier")
    shown = api.rename_speaker(path.name, "Speaker 2", "Anna Meier")
    assert shown["speakers"] == ["Kim", "Anna Meier"]


def test_a_stored_voice_can_be_renamed(api: WindowApi, config: Config) -> None:
    open_library(config).add("Anna Meier", ANNA)
    open_library(config).add("Ben Roth", BEN)
    assert api.rename_voice("Anna Meier", "Anna Maier") == {"voices": ["Anna Maier", "Ben Roth"]}
    assert open_library(config).match(ANNA).name == "Anna Maier"
    assert "already" in api.rename_voice("Anna Maier", "Ben Roth")["error"]
    assert "no voice" in api.rename_voice("Nobody", "X")["error"]


def test_voice_clips_expire_but_the_speaker_can_still_be_named(
    config: Config, tmp_path: Path
) -> None:
    import os
    import time

    from cribe.voices import expire_clips

    path = meeting(tmp_path, config)
    old = time.time() - 31 * 86400
    os.utime(clip_file(config, path, "Speaker 1"), (old, old))
    assert expire_clips(config) == 1
    api = WindowApi(config, tmp_path / "config.toml", control_socket=tmp_path / "no.sock")
    shown = {s["label"]: s["has_clip"] for s in api.meeting(path.name)["unnamed_speakers"]}
    assert shown == {"Speaker 1": False, "Speaker 2": True}
    assert api.name_speaker(path.name, "Speaker 1", "Anna Meier")["speakers"][1] == "Anna Meier"

    from dataclasses import replace

    os.utime(clip_file(config, path, "Speaker 2"), (old, old))
    assert expire_clips(replace(config, clip_days=0)) == 0  # 0: never


def test_opening_the_window_clears_out_expired_clips(config: Config, tmp_path: Path) -> None:
    import os
    import time

    path = meeting(tmp_path, config)
    old = time.time() - 40 * 86400
    for label in ("Speaker 1", "Speaker 2"):
        os.utime(clip_file(config, path, label), (old, old))
    WindowApi(config, tmp_path / "config.toml", control_socket=tmp_path / "no.sock")
    assert not list((config.voices_dir / "pending").rglob("*.wav"))
    assert not (config.voices_dir / "pending" / path.stem).exists()


def test_the_microphone_setting_offers_the_microphones_there_are(
    config: Config, tmp_path: Path
) -> None:
    from dataclasses import replace

    helper = tmp_path / "cribe-capture"
    helper.write_text(
        "#!/bin/sh\n"
        'echo \'{"event":"microphones","devices":['
        '{"name":"MacBook Pro Microphone","bluetooth":false,"default":false},'
        '{"name":"AirPods Pro","bluetooth":true,"default":true}]}\'\n'
    )
    helper.chmod(0o755)
    config = replace(config, capture_helper=helper, microphone="Old Headset")
    api = WindowApi(config, tmp_path / "config.toml", control_socket=tmp_path / "no.sock")
    row = {r["name"]: r for r in api.settings()}["microphone"]
    assert row["kind"] == "choice" and row["value"] == "Old Headset" and row["default"] == "auto"
    assert [(o["value"], o["label"]) for o in row["options"]] == [
        ("auto", "Automatic (never a Bluetooth headset's microphone)"),
        ("default", "The Mac's current input"),
        ("MacBook Pro Microphone", "MacBook Pro Microphone"),
        ("AirPods Pro", "AirPods Pro (Bluetooth)"),
        ("Old Headset", "Old Headset (not connected)"),
    ]
    assert api.save_settings({"microphone": "AirPods Pro"})["ok"] is True


def test_a_title_renames_the_meeting_and_its_unnamed_speakers_go_with_it(
    api: WindowApi, config: Config, tmp_path: Path
) -> None:
    path = meeting(tmp_path, config)
    shown = api.set_title(path.name, "Steering Committee")
    assert shown["file"] == "2026-12-15 1400 Steering Committee.md" and not path.exists()
    assert shown["title"] == "Steering Committee"
    assert [m["title"] for m in api.meetings()] == ["Steering Committee"]
    assert len(shown["unnamed_speakers"]) == 2
    assert all(s["has_clip"] for s in shown["unnamed_speakers"])
    api.name_speaker(shown["file"], "Speaker 1", "Anna Meier")
    assert "Anna Meier" in api.meeting(shown["file"])["speakers"]


def test_the_same_title_again_or_none_keeps_one_file(
    api: WindowApi, config: Config, tmp_path: Path
) -> None:
    path = meeting(tmp_path, config)
    named = api.set_title(path.name, "Sync")["file"]
    assert api.set_title(named, "Sync")["file"] == named
    assert api.set_title(named, "")["file"] == path.name
    assert [p.name for p in config.output_dir.iterdir()] == [path.name]


def test_a_title_never_overwrites_another_transcript(
    api: WindowApi, config: Config, tmp_path: Path
) -> None:
    first = api.set_title(meeting(tmp_path, config).name, "Sync")["file"]
    (tmp_path / "rec15").rename(tmp_path / "rec15-old")
    second = meeting(tmp_path, config)
    assert api.set_title(second.name, "Sync")["file"] == "2026-12-15 1400 Sync (2).md"
    assert (config.output_dir / first).exists()


def kept(config: Config, tmp_path: Path) -> Path:
    """A meeting whose audio was kept: returns the transcript."""
    folder = config.recordings_dir / "2026-12-15 140000"
    folder.mkdir(parents=True)
    write_wav(folder / "mic.wav", 2, rate=1000)
    write_wav(folder / "system.wav", 2, rate=1000)
    (folder / "session.json").write_text('{"start": "2026-12-15T14:00:00"}')
    transcriber = FakeTranscriber(
        {
            "mic.wav": TrackTranscript([seg(0, 1, "Hallo.")], "de"),
            "system.wav": TrackTranscript([seg(1, 2, "Ja.")], "de"),
        }
    )
    return process(folder, config, transcriber)


def test_deleting_a_meeting_moves_it_and_its_kept_audio_to_the_trash(
    config: Config, tmp_path: Path
) -> None:
    trashed: list[Path] = []

    def trash(path: Path) -> None:
        trashed.append(path)
        path.rename(tmp_path / path.name)

    api = WindowApi(config, tmp_path / "c.toml", control_socket=tmp_path / "no.sock", trash=trash)
    path = kept(config, tmp_path)
    other = meeting(tmp_path, config, day=14)
    assert api.meeting(path.name)["has_audio"] is True
    assert api.meeting(other.name)["has_audio"] is False

    left = api.delete_meeting(path.name)
    assert trashed == [path, config.recordings_dir / "2026-12-15 140000"]
    assert [m["file"] for m in left] == [other.name]

    api.delete_meeting(other.name)
    assert api.meetings() == [] and not list((config.voices_dir / "pending").iterdir())


def test_renaming_a_meeting_keeps_its_audio_found(
    api: WindowApi, config: Config, tmp_path: Path
) -> None:
    path = kept(config, tmp_path)
    renamed = api.set_title(path.name, "Sync")
    assert renamed["has_audio"] is True


def test_paths_get_a_chooser_language_a_list_and_thresholds_a_maximum(
    config: Config, tmp_path: Path
) -> None:
    asked: list[tuple[str, str]] = []

    def choose(kind: str, current: str) -> str | None:
        asked.append((kind, current))
        return "/Users/kim/Obsidian/Meetings" if kind == "folder" else None

    api = WindowApi(config, tmp_path / "c.toml", control_socket=tmp_path / "no.sock", choose=choose)
    rows = {row["name"]: row for row in api.settings()}
    assert rows["output_dir"]["kind"] == "folder" and rows["model_path"]["kind"] == "file"
    assert rows["language"]["kind"] == "choice"
    assert "de" in [option["value"] for option in rows["language"]["options"]]
    assert rows["match_threshold"]["max"] == 1 and "max" not in rows["silence_stop_minutes"]
    assert api.choose_path("folder", "/x") == "/Users/kim/Obsidian/Meetings"
    assert api.choose_path("file", "/y") == ""
    assert asked == [("folder", "/x"), ("file", "/y")]


def test_a_meeting_with_kept_audio_becomes_a_benchmark_reference(
    api: WindowApi, config: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import cribe.window_api

    opened: list[list[str]] = []
    monkeypatch.setattr(cribe.window_api.subprocess, "run", lambda args, **_: opened.append(args))
    other = meeting(tmp_path, config, day=14)
    assert "error" in api.make_reference(other.name)

    made = api.make_reference(kept(config, tmp_path).name)
    folder = Path(made["folder"])
    assert folder.parent == config.recordings_dir.parent / "references"
    assert {p.name for p in folder.iterdir()} == {"mic.wav", "system.wav", "reference.md"}
    assert opened == [["open", str(folder / "reference.md")]]
    assert "exists already" in api.make_reference(folder.name + ".md")["error"]
