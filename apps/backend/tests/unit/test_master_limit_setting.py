"""One master resume by default; MAX_MASTER_RESUMES raises it for career tracks."""

from pathlib import Path

import pytest
from pydantic import ValidationError

import app.database as database_module
from app.config import Settings
from app.database import Database, MasterResumeLimitError


def test_the_default_is_one_master_resume(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MAX_MASTER_RESUMES", raising=False)
    assert Settings(_env_file=None).max_master_resumes == 1


def test_the_environment_raises_the_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAX_MASTER_RESUMES", "3")
    assert Settings(_env_file=None).max_master_resumes == 3


@pytest.mark.parametrize("value", ["0", "6", "-1"])
def test_the_limit_stays_between_one_and_five(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("MAX_MASTER_RESUMES", value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


async def test_with_the_default_limit_a_second_master_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(database_module, "MAX_MASTER_RESUMES", 1)
    db = Database(db_path=tmp_path / "one-master.db")
    try:
        first = await db.create_resume_atomic_master(content="one")
        with pytest.raises(MasterResumeLimitError):
            await db.create_resume_atomic_master(content="two")
        masters = await db.list_master_resumes()
        assert [master["resume_id"] for master in masters] == [first["resume_id"]]
        assert masters[0]["is_default_master"] is True
    finally:
        await db.close()
