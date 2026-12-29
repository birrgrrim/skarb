"""Consistent copies of a live database."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from skarb import __version__
from skarb.files import ensure_private_dir, ensure_private_file


def backup_database(database_path: Path, backup_dir: Path, *, revision: str | None) -> Path:
    """Copy the database with SQLite's online backup API, which includes WAL contents."""
    ensure_private_dir(backup_dir)
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    target = backup_dir / f"skarb-{__version__}-{revision or 'none'}-{timestamp}.db"
    partial = target.with_suffix(".partial")
    ensure_private_file(partial)

    with (
        closing(sqlite3.connect(database_path)) as source,
        closing(sqlite3.connect(partial)) as destination,
    ):
        source.backup(destination)

    # Only a finished copy gets the final name.
    return partial.rename(target)
