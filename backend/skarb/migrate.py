"""Applies schema migrations, backing up existing data first."""

import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory

from skarb.backup import backup_database
from skarb.config import Settings
from skarb.database import create_db_engine
from skarb.files import ensure_private_dir, ensure_private_file

logger = logging.getLogger(__name__)

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def current_revision(database_path: Path) -> str | None:
    engine = create_db_engine(database_path)
    try:
        with engine.connect() as connection:
            return MigrationContext.configure(connection).get_current_revision()
    finally:
        engine.dispose()


def alembic_config(database_path: Path) -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS_DIR).replace("%", "%%"))
    config.set_main_option("path_separator", "os")
    config.attributes["database_path"] = database_path
    return config


def head_revision(config: Config) -> str | None:
    return ScriptDirectory.from_config(config).get_current_head()


def upgrade_database(settings: Settings) -> None:
    database_path = settings.database_path
    has_data = database_path.exists() and database_path.stat().st_size > 0

    ensure_private_dir(settings.data_dir)
    ensure_private_file(database_path)

    config = alembic_config(database_path)
    current = current_revision(database_path)
    head = head_revision(config)
    if current == head:
        logger.info("Database is up to date at revision %s", current)
        return

    if has_data:
        backup = backup_database(database_path, settings.backup_dir, revision=current)
        logger.info("Backed up database to %s", backup)

    logger.info("Migrating database from %s to %s", current, head)
    command.upgrade(config, "head")
