from pathlib import Path

from alembic import context

import skarb.models  # noqa: F401  Registers the tables on Base.metadata.
from skarb.config import Settings
from skarb.database import Base, create_db_engine
from skarb.files import ensure_private_dir, ensure_private_file


def database_path() -> Path:
    configured: Path | None = context.config.attributes.get("database_path")
    if configured is not None:
        return configured
    settings = Settings()
    ensure_private_dir(settings.data_dir)
    ensure_private_file(settings.database_path)
    return settings.database_path


def run_migrations() -> None:
    # Batch migrations recreate tables. With foreign keys enforced, dropping the old
    # table would cascade into its children, so check integrity afterwards instead.
    engine = create_db_engine(database_path(), foreign_keys=False)
    try:
        with engine.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=Base.metadata,
                render_as_batch=True,
                # SQLite can roll back schema changes, but Alembic assumes it cannot.
                transactional_ddl=True,
            )
            with context.begin_transaction():
                context.run_migrations()
                violations = connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
                if violations:
                    raise RuntimeError(f"Migration broke foreign keys: {violations}")
    finally:
        engine.dispose()


if context.is_offline_mode():
    raise RuntimeError("Offline migrations are not supported")
run_migrations()
