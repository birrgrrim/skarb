import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from skarb import migrate
from skarb.backup import backup_database
from skarb.config import Settings
from skarb.database import create_db_engine
from skarb.migrate import current_revision, upgrade_database


def read_schema(path: Path) -> list[tuple[str, str]]:
    with closing(sqlite3.connect(path)) as connection:
        return connection.execute("SELECT name, sql FROM sqlite_master ORDER BY name").fetchall()


def mode(path: Path) -> int:
    return path.stat().st_mode & 0o777


def test_every_connection_uses_wal_and_foreign_keys(tmp_path: Path) -> None:
    engine = create_db_engine(tmp_path / "test.db")
    with engine.connect() as first, engine.connect() as second:
        for connection in (first, second):
            assert connection.scalar(text("PRAGMA journal_mode")) == "wal"
            assert connection.scalar(text("PRAGMA foreign_keys")) == 1
    engine.dispose()


def test_foreign_keys_are_enforced(tmp_path: Path) -> None:
    engine = create_db_engine(tmp_path / "test.db")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE parent (id INTEGER PRIMARY KEY)"))
        connection.execute(text("CREATE TABLE child (parent_id INTEGER REFERENCES parent (id))"))
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(text("INSERT INTO child VALUES (1)"))
    engine.dispose()


def test_schema_changes_roll_back(tmp_path: Path) -> None:
    engine = create_db_engine(tmp_path / "test.db")
    with engine.connect() as connection:
        connection.execute(text("CREATE TABLE t (id INTEGER)"))
        connection.rollback()
        assert connection.scalar(text("SELECT count(*) FROM sqlite_master")) == 0
    engine.dispose()


def test_new_database_is_migrated_private_and_not_backed_up(settings: Settings) -> None:
    upgrade_database(settings)

    head = migrate.head_revision(migrate.alembic_config(settings.database_path))
    assert current_revision(settings.database_path) == head
    assert mode(settings.data_dir) == 0o700
    assert mode(settings.database_path) == 0o600
    assert not settings.backup_dir.exists()


def test_existing_data_is_backed_up_before_migrating(settings: Settings) -> None:
    settings.data_dir.mkdir()
    with closing(sqlite3.connect(settings.database_path)) as connection:
        connection.execute("CREATE TABLE t (value TEXT)")
        connection.execute("INSERT INTO t VALUES ('precious')")
        connection.commit()

    upgrade_database(settings)
    upgrade_database(settings)  # Up to date: must not create a second backup.

    [backup] = settings.backup_dir.iterdir()
    assert mode(backup) == 0o600
    with closing(sqlite3.connect(backup)) as connection:
        assert connection.execute("SELECT value FROM t").fetchall() == [("precious",)]


def test_backup_includes_uncheckpointed_wal(tmp_path: Path) -> None:
    source = tmp_path / "source.db"
    engine = create_db_engine(source)
    with engine.connect() as connection:
        connection.execute(text("CREATE TABLE t (value INTEGER)"))
        connection.execute(text("INSERT INTO t VALUES (1)"))
        connection.commit()
        assert (tmp_path / "source.db-wal").stat().st_size > 0

        backup = backup_database(source, tmp_path / "backups", revision="0001")

    with closing(sqlite3.connect(backup)) as copy:
        assert copy.execute("SELECT value FROM t").fetchone() == (1,)
    engine.dispose()


BROKEN_MIGRATION = """
from alembic import op

revision = "broken"
down_revision = "{head}"


def upgrade() -> None:
    op.execute("CREATE TABLE parent (id INTEGER PRIMARY KEY)")
    op.execute("CREATE TABLE child (parent_id INTEGER REFERENCES parent (id))")
    op.execute("INSERT INTO child VALUES (1)")
"""


def test_migration_that_breaks_foreign_keys_is_rolled_back(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upgrade_database(settings)
    head = current_revision(settings.database_path)
    schema = read_schema(settings.database_path)
    broken = tmp_path / "migrations"
    shutil.copytree(migrate.MIGRATIONS_DIR, broken)
    (broken / "versions" / "broken.py").write_text(BROKEN_MIGRATION.format(head=head))
    monkeypatch.setattr(migrate, "MIGRATIONS_DIR", broken)

    with pytest.raises(RuntimeError, match="broke foreign keys"):
        upgrade_database(settings)

    assert current_revision(settings.database_path) == head
    assert read_schema(settings.database_path) == schema


def test_migrations_match_the_models(settings: Settings) -> None:
    upgrade_database(settings)

    command.check(migrate.alembic_config(settings.database_path))
