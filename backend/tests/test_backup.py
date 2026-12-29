import datetime as dt
import sqlite3
from contextlib import closing
from pathlib import Path

import pyrage
import pytest
from fastapi.testclient import TestClient

from skarb import backup_key
from skarb.backup import COPIED_MARKER, back_up_if_due, backup_status
from skarb.config import Settings
from skarb.errors import DomainError
from skarb.migrate import upgrade_database
from skarb.restore import decrypt_backup, restore_database


def utc(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text).replace(tzinfo=dt.UTC)


def place(directory: Path, *moments: str, suffix: str = "") -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for moment in moments:
        stamp = utc(moment).strftime("%Y%m%dT%H%M%S%fZ")
        (directory / f"skarb-0.0.1-0001-{stamp}.db{suffix}").write_text("")


def days(directory: Path) -> list[str]:
    return sorted(path.name.split("-")[3][:8] for path in directory.glob("skarb-*"))


@pytest.mark.parametrize(
    ("last", "now", "due"),
    [
        # Kyiv is two hours ahead in winter, so the day starts at 01:00 UTC.
        ("2026-01-10T01:05", "2026-01-11T00:55", False),
        ("2026-01-10T01:05", "2026-01-11T01:05", True),
        ("2026-01-10T12:00", "2026-03-01T12:00", True),
    ],
)
def test_one_backup_a_day(settings: Settings, last: str, now: str, due: bool) -> None:
    upgrade_database(settings)
    place(settings.backup_dir, last)
    back_up_if_due(settings, "0001", utc(now))
    assert len(days(settings.backup_dir)) == 1 + due


def test_old_backups_are_thinned_out(settings: Settings) -> None:
    upgrade_database(settings)
    old = ["2026-01-05", "2026-01-20", "2026-02-03", "2026-02-04"]
    place(settings.backup_dir, *old, "2026-05-10", "2026-05-11")
    back_up_if_due(settings, "0001", utc("2026-05-20"))
    assert days(settings.backup_dir)[:4] == ["20260105", "20260203", "20260510", "20260511"]


def test_offsite_copy_opens_only_with_the_secret_key(
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    offsite = tmp_path / "offsite"
    offsite.mkdir()
    settings = settings.model_copy(update={"offsite_dir": offsite})
    upgrade_database(settings)
    now = dt.datetime.now(dt.UTC)
    back_up_if_due(settings, "0001", now)
    assert not list(offsite.iterdir())  # No key yet.

    monkeypatch.setattr(backup_key, "Settings", lambda: settings)
    backup_key.main()
    [secret] = [line for line in capsys.readouterr().out.splitlines() if "SECRET" in line]
    assert secret not in settings.backup_key_path.read_text()
    with pytest.raises(SystemExit):
        backup_key.main()

    back_up_if_due(settings, "0001", now)
    back_up_if_due(settings, "0001", now)
    [encrypted] = offsite.iterdir()
    assert b"SQLite" not in encrypted.read_bytes()

    with pytest.raises(DomainError, match="Cannot decrypt"):
        decrypt_backup(encrypted, str(pyrage.x25519.Identity.generate()), tmp_path / "wrong.db")
    decrypt_backup(encrypted, secret, tmp_path / "plain.db")
    restore_database(settings, tmp_path / "plain.db")

    assert backup_status(settings).is_stale(now)  # Nobody has copied it yet.
    (offsite / COPIED_MARKER).write_text(f"{encrypted.name}\n")
    assert not backup_status(settings).is_stale(now)
    assert backup_status(settings).is_stale(now + dt.timedelta(hours=49))


def test_restore(settings: Settings, tmp_path: Path) -> None:
    def names() -> list[str]:
        with closing(sqlite3.connect(settings.database_path)) as connection:
            return [name for [name] in connection.execute("SELECT name FROM users")]

    def rename(name: str) -> None:
        with closing(sqlite3.connect(settings.database_path)) as connection:
            connection.execute("DELETE FROM users")
            connection.execute("INSERT INTO users (id, name) VALUES (1, ?)", (name,))
            connection.commit()

    upgrade_database(settings)
    rename("before")
    back_up_if_due(settings, "0001", dt.datetime.now(dt.UTC))
    [backup] = settings.backup_dir.iterdir()
    rename("after")

    broken = tmp_path / "broken.db"
    broken.write_text("not a database, but long enough to look like one")
    with pytest.raises(DomainError, match="not a Skarb backup"):
        restore_database(settings, broken)
    assert names() == ["after"]

    replaced = restore_database(settings, backup)
    assert names() == ["before"]
    assert replaced is not None
    # The newest backup holds the current data, not the replaced.
    newest = max(settings.backup_dir.iterdir(), key=lambda path: path.name)
    assert newest != replaced
    with closing(sqlite3.connect(newest)) as connection:
        assert connection.execute("SELECT name FROM users").fetchall() == [("before",)]
    restore_database(settings, replaced)
    assert names() == ["after"]


def test_backup_status_api(client: TestClient, settings: Settings) -> None:
    empty = {"last": None, "last_offsite": None, "offsite_expected": False, "stale": True}
    assert client.get("/api/backups").json() == empty
    back_up_if_due(settings, "0001", dt.datetime.now(dt.UTC))
    assert client.get("/api/backups").json()["stale"] is False
