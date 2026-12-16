import hashlib
import io
import tarfile
from dataclasses import replace
from pathlib import Path

import pytest

from cribe import setup_check
from cribe.config import Config
from cribe.setup_check import DOWNLOADS, Download, Setup
from cribe.window_api import WindowApi


@pytest.fixture
def config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Config:
    """Every component missing, with the default paths moved into a temporary folder."""
    models = tmp_path / "models"
    defaults = {
        "model_path": models / "whisper.bin",
        "vad_model_path": models / "vad.bin",
        "segmentation_model_path": models / "segmentation.onnx",
        "embedding_model_path": models / "embedding.onnx",
        "capture_helper": tmp_path / "bin" / "cribe-capture",
        "whisper_cli": "no-such-whisper-cli",
    }
    real = Config

    def moved(**values: object) -> Config:
        return real(**{**defaults, **values})  # type: ignore[arg-type]

    monkeypatch.setattr(setup_check, "Config", moved)
    monkeypatch.setattr(setup_check, "_BUILD_SCRIPT", tmp_path / "no-build.sh")
    real_find = setup_check.find_program
    monkeypatch.setattr(
        setup_check, "find_program", lambda name: None if name == "brew" else real_find(name)
    )
    return moved()


def rows(setup: Setup) -> dict[str, dict]:
    return {row["key"]: row for row in setup.components()}


def test_everything_missing_says_what_it_costs_and_what_to_do(config: Config) -> None:
    found = rows(Setup(config))
    assert [row["ok"] for row in found.values()] == [False] * 6
    assert found["model_path"]["action"] == "download"
    assert found["model_path"]["action_label"] == "Download (1.6 GB)"
    assert "cannot be turned into text" in found["model_path"]["without"]
    assert "brew.sh" in found["whisper_cli"]["hint"]  # no Homebrew on this imagined Mac
    assert found["whisper_cli"]["action"] == ""
    assert "make capture" in found["capture_helper"]["hint"]


def test_present_components_need_nothing(config: Config, tmp_path: Path) -> None:
    config.model_path.parent.mkdir(parents=True)
    config.model_path.touch()
    found = rows(Setup(replace(config, whisper_cli="sh")))
    assert found["model_path"]["ok"] and found["model_path"]["action"] == ""
    assert found["whisper_cli"]["ok"] and found["whisper_cli"]["without"] == ""


def test_a_model_at_a_path_of_the_users_own_is_not_downloaded(
    config: Config, tmp_path: Path
) -> None:
    setup = Setup(replace(config, model_path=tmp_path / "mine.bin"))
    row = rows(setup)["model_path"]
    assert row["action"] == "" and "Settings" in row["hint"]
    setup.download("model_path")
    setup.wait()
    assert not (tmp_path / "mine.bin").exists()


def source(data: bytes, member: str | None = None) -> dict[str, Download]:
    """Download table whose every entry expects these bytes."""
    sha = hashlib.sha256(data).hexdigest()
    return {key: Download(f"https://example.org/{key}", "1 MB", sha, member) for key in DOWNLOADS}


def test_download_fetches_the_model_and_shows_progress(config: Config) -> None:
    seen: list[str] = []

    def fake_fetch(url: str, target: Path, on_percent) -> None:
        assert url == "https://example.org/vad_model_path"
        on_percent(40)
        seen.append(rows(setup)["vad_model_path"]["busy"])
        target.write_bytes(b"model")

    setup = Setup(config, fetch=fake_fetch, downloads=source(b"model"))
    setup.download("vad_model_path")
    setup.wait()
    assert seen == ["Downloading … 40%"]
    row = rows(setup)["vad_model_path"]
    assert row["ok"] and row["busy"] == "" and config.vad_model_path.read_bytes() == b"model"
    assert [p.name for p in config.vad_model_path.parent.iterdir()] == ["vad.bin"]


def test_the_segmentation_model_is_taken_out_of_its_archive(config: Config) -> None:
    member = "sherpa-onnx-pyannote-segmentation-3-0/model.onnx"

    def fake_fetch(url: str, target: Path, on_percent) -> None:
        with tarfile.open(target, "w:bz2") as tar:
            data = b"onnx bytes"
            info = tarfile.TarInfo(member)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))

    setup = Setup(config, fetch=fake_fetch, downloads=source(b"onnx bytes", member))
    setup.download("segmentation_model_path")
    setup.wait()
    assert config.segmentation_model_path.read_bytes() == b"onnx bytes"


def test_a_download_that_is_not_the_expected_file_is_not_installed(config: Config) -> None:
    def tampered(url: str, target: Path, on_percent) -> None:
        target.write_bytes(b"something else")

    setup = Setup(config, fetch=tampered, downloads=source(b"model"))
    setup.download("model_path")
    setup.wait()
    row = rows(setup)["model_path"]
    assert "checksum" in row["error"] and not row["ok"]
    assert not config.model_path.exists()
    assert list(config.model_path.parent.iterdir()) == []


def test_every_real_download_is_pinned_to_a_checksum() -> None:
    for download in DOWNLOADS.values():
        assert len(download.sha256) == 64 and download.url.startswith("https://")
        assert "/resolve/main/" not in download.url  # a moving target would break the checksum


def test_a_failed_download_is_reported_and_leaves_no_file(config: Config) -> None:
    def broken(url: str, target: Path, on_percent) -> None:
        raise OSError("no connection")

    setup = Setup(config, fetch=broken, downloads=source(b"model"))
    setup.download("embedding_model_path")
    setup.wait()
    row = rows(setup)["embedding_model_path"]
    assert row["error"] == "no connection" and not row["ok"] and row["busy"] == ""


def test_fetch_writes_the_file_only_when_complete(tmp_path: Path) -> None:
    source = tmp_path / "source.bin"
    source.write_bytes(b"x" * 3_000_000)
    target = tmp_path / "models" / "model.bin"
    percents: list[int] = []
    setup_check.fetch(source.as_uri(), target, percents.append)
    assert target.read_bytes() == source.read_bytes()
    assert percents[-1] == 100 and not target.with_name("model.bin.part").exists()


def helper(tmp_path: Path, config: Config, line: str) -> Config:
    path = config.capture_helper
    path.parent.mkdir(parents=True)
    path.write_text(f"#!/bin/sh\necho '{line}'\n")
    path.chmod(0o755)
    return config


def test_permissions_come_from_the_helper(config: Config, tmp_path: Path) -> None:
    assert Setup(config).permissions() == {"microphone": "unknown", "screen": "unknown"}
    helper(tmp_path, config, '{"event":"permissions","microphone":"denied","screen":"granted"}')
    assert Setup(config).permissions() == {"microphone": "denied", "screen": "granted"}


def test_setup_is_ready_only_when_nothing_is_missing(config: Config, tmp_path: Path) -> None:
    api = WindowApi(config, tmp_path / "config.toml", control_socket=tmp_path / "no.sock")
    assert api.setup()["ready"] is False
    for key in ("model_path", "vad_model_path", "segmentation_model_path", "embedding_model_path"):
        path = getattr(config, key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    helper(tmp_path, config, '{"event":"permissions","microphone":"not asked","screen":"granted"}')
    ready = replace(config, whisper_cli="sh")
    api = WindowApi(ready, tmp_path / "config.toml", control_socket=tmp_path / "no.sock")
    state = api.setup()
    assert all(row["ok"] for row in state["components"])
    assert state["ready"] is False  # the microphone was never allowed
    helper_file = config.capture_helper
    helper_file.write_text(
        '#!/bin/sh\necho \'{"event":"permissions","microphone":"granted","screen":"granted"}\'\n'
    )
    assert api.setup()["ready"] is True


def test_paths_in_the_home_folder_are_shown_with_a_tilde(config: Config) -> None:
    inside = replace(config, model_path=Path.home() / "models" / "whisper.bin")
    found = rows(Setup(inside))
    assert found["model_path"]["detail"] == "~/models/whisper.bin"
    assert found["whisper_cli"]["detail"] == "no-such-whisper-cli"


def test_the_transcription_program_is_installed_with_homebrew_where_there_is_one(
    config: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The model's Download button does not bring the program; this button does."""
    installed = tmp_path / "bin" / "no-such-whisper-cli"
    brew = tmp_path / "brew"
    brew.write_text(
        f'#!/bin/sh\n[ "$1 $2" = "install whisper-cpp" ] || exit 9\n'
        f'mkdir -p "{installed.parent}" && printf "#!/bin/sh\\n" > "{installed}" '
        f'&& chmod +x "{installed}"\n'
    )
    brew.chmod(0o755)

    def find(name: str) -> str | None:
        if name == "brew":
            return str(brew)
        return str(installed) if name == installed.name and installed.exists() else None

    monkeypatch.setattr(setup_check, "find_program", find)
    setup = Setup(config)
    row = rows(setup)["whisper_cli"]
    assert (row["action"], row["action_label"]) == ("brew", "Install with Homebrew")
    setup.install_whisper()
    setup.wait()
    row = rows(setup)["whisper_cli"]
    assert row["ok"] and row["error"] == "" and row["action"] == ""


def test_a_failed_homebrew_install_is_reported(
    config: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    brew = tmp_path / "brew"
    brew.write_text("#!/bin/sh\necho 'Error: no bottle available' >&2\nexit 1\n")
    brew.chmod(0o755)
    monkeypatch.setattr(
        setup_check, "find_program", lambda name: str(brew) if name == "brew" else None
    )
    setup = Setup(config)
    setup.install_whisper()
    setup.wait()
    row = rows(setup)["whisper_cli"]
    assert row["error"] == "Error: no bottle available" and not row["ok"]
