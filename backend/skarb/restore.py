"""Replaces the database with a backup. Run with `python -m skarb.restore FILE`.

Stop the server first. The current data is backed up before it is replaced.
"""

import sqlite3
import sys
import tempfile
from contextlib import closing
from getpass import getpass
from pathlib import Path

import pyrage

from skarb.backup import backup_database
from skarb.config import Settings
from skarb.errors import DomainError
from skarb.files import ensure_private_dir, ensure_private_file
from skarb.migrate import current_revision


def restore_database(settings: Settings, backup: Path) -> Path | None:
    """Returns the backup made of the data that was replaced."""
    check_backup(backup)
    ensure_private_dir(settings.data_dir)
    target = settings.database_path
    replaced = None
    if target.exists() and target.stat().st_size > 0:
        revision = current_revision(target)
        replaced = backup_database(target, settings.backup_dir, revision=revision)
    ensure_private_file(target)
    with closing(sqlite3.connect(backup)) as source, closing(sqlite3.connect(target)) as current:
        source.backup(current)
    # Otherwise the newest backup would hold the data that was just replaced.
    backup_database(target, settings.backup_dir, revision=current_revision(target))
    return replaced


def check_backup(path: Path) -> None:
    try:
        with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as connection:
            [result] = connection.execute("PRAGMA integrity_check").fetchone()
            connection.execute("SELECT count(*) FROM transactions")
    except sqlite3.Error as error:
        raise DomainError(f"{path} is not a Skarb backup: {error}") from error
    if result != "ok":
        raise DomainError(f"{path} is damaged: {result}")


def decrypt_backup(path: Path, secret_key: str, target: Path) -> None:
    try:
        identity = pyrage.x25519.Identity.from_str(secret_key.strip())
        content = pyrage.decrypt(path.read_bytes(), [identity])
    except (pyrage.IdentityError, pyrage.DecryptError) as error:
        raise DomainError(f"Cannot decrypt {path}: {error}") from error
    ensure_private_file(target)
    target.write_bytes(content)


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m skarb.restore FILE")
    backup = Path(sys.argv[1])
    try:
        with tempfile.TemporaryDirectory() as directory:
            if backup.suffix == ".age":
                decrypted = Path(directory) / "backup.db"
                decrypt_backup(backup, getpass("Secret key: "), decrypted)
                backup = decrypted
            replaced = restore_database(Settings(), backup)
    except (DomainError, OSError) as error:
        sys.exit(str(error))
    print("Restored." + (f" The previous data is in {replaced}" if replaced else ""))


if __name__ == "__main__":
    main()
