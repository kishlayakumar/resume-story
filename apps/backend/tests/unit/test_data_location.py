"""Where the user's data is kept: under their home folder for a new install.

Data inside the app's own folder is gone when that folder is deleted or fetched
again, and the next session then finds an empty app. A new install therefore
writes to ``~/.resume-story/data``; installs that already keep data inside the
app, and containers, stay as they are.
"""

import os
from pathlib import Path
from typing import NoReturn

import pytest

import app.config as config
from app.config import LEGACY_SQLITE_NAME, Settings, default_data_dir

pytestmark = pytest.mark.unit


def _fetched_app(tmp_path: Path, name: str = "app") -> Path:
    """The data folder of an app that was just fetched: there, with nothing saved."""
    inside = tmp_path / name / "apps" / "backend" / "data"
    inside.mkdir(parents=True)
    (inside / ".gitkeep").touch()
    return inside


def test_a_new_install_keeps_its_data_under_the_home_folder(tmp_path: Path) -> None:
    home = tmp_path / "home"

    assert default_data_dir(_fetched_app(tmp_path), home) == (
        home / ".resume-story" / "data"
    )


def test_an_app_fetched_again_finds_what_the_first_one_saved(tmp_path: Path) -> None:
    home = tmp_path / "home"
    first = default_data_dir(_fetched_app(tmp_path, "first"), home)
    first.mkdir(parents=True)
    (first / "resume_story.db").write_text("the master CV", encoding="utf-8")

    second = default_data_dir(_fetched_app(tmp_path, "second"), home)

    assert second == first
    assert (second / "resume_story.db").read_text(encoding="utf-8") == "the master CV"


@pytest.mark.parametrize(
    "saved",
    [
        "resume_story.db",
        LEGACY_SQLITE_NAME,
        "database.json",
        "config.json",
        ".secret_key",
    ],
)
def test_an_install_with_data_inside_the_app_keeps_it_there(
    tmp_path: Path, saved: str
) -> None:
    inside = _fetched_app(tmp_path)
    (inside / saved).touch()
    home = tmp_path / "home"
    # Data under the home folder as well does not take the install's own away.
    (home / ".resume-story" / "data").mkdir(parents=True)

    assert default_data_dir(inside, home) == inside


def test_a_container_keeps_its_mounted_volume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inside = _fetched_app(tmp_path)
    monkeypatch.setattr(os.path, "ismount", lambda path: Path(path) == inside)

    assert default_data_dir(inside, tmp_path / "home") == inside


def test_a_user_without_a_home_folder_keeps_data_inside_the_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_home() -> NoReturn:
        raise RuntimeError("Could not determine home directory.")

    monkeypatch.setattr(Path, "home", no_home)
    inside = _fetched_app(tmp_path)

    assert default_data_dir(inside) == inside


def test_the_settings_use_it_unless_data_dir_names_another_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setattr(config, "APP_DATA_DIR", _fetched_app(tmp_path))
    monkeypatch.delenv("DATA_DIR", raising=False)

    assert Settings(_env_file=None).data_dir == home / ".resume-story" / "data"

    monkeypatch.setenv("DATA_DIR", str(tmp_path / "elsewhere"))
    assert Settings(_env_file=None).data_dir == tmp_path / "elsewhere"
    monkeypatch.setenv("DATA_DIR", "~/kept")
    assert Settings(_env_file=None).data_dir == home / "kept"


def test_this_checkout_s_tests_never_write_to_the_user_s_real_data() -> None:
    """The suite installs its own DATA_DIR before the app is imported."""
    real = (Path.home() / ".resume-story").resolve()
    used = config.settings.data_dir.resolve()

    assert used != config.APP_DATA_DIR.resolve()
    assert real not in (used, *used.parents)
