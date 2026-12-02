"""An install made before the rename keeps opening its database file."""

from pathlib import Path

import pytest

from app.config import LEGACY_SQLITE_NAME, Settings

pytestmark = pytest.mark.unit


def _settings(data_dir: Path) -> Settings:
    return Settings(data_dir=data_dir)


def test_a_new_install_uses_the_new_file_name(tmp_path: Path) -> None:
    assert _settings(tmp_path).sqlite_path == tmp_path / "resume_story.db"


def test_an_existing_database_under_the_old_name_is_kept(tmp_path: Path) -> None:
    (tmp_path / LEGACY_SQLITE_NAME).write_bytes(b"data")
    assert _settings(tmp_path).sqlite_path == tmp_path / LEGACY_SQLITE_NAME


def test_the_new_file_wins_once_it_exists(tmp_path: Path) -> None:
    (tmp_path / LEGACY_SQLITE_NAME).write_bytes(b"old")
    (tmp_path / "resume_story.db").write_bytes(b"new")
    assert _settings(tmp_path).sqlite_path == tmp_path / "resume_story.db"
