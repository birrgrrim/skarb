"""Consistent copies of a live database: daily, encrypted for elsewhere, and cleaned up."""

import asyncio
import datetime as dt
import logging
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

import pyrage

from skarb import __version__
from skarb.config import Settings
from skarb.files import ensure_private_dir, ensure_private_file
from skarb.rates import KYIV

logger = logging.getLogger(__name__)


def backup_database(database_path: Path, backup_dir: Path, *, revision: str | None) -> Path:
    """Copy the database with SQLite's online backup API, which includes WAL contents."""
    ensure_private_dir(backup_dir)
    timestamp = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%S%fZ")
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


# How a backup file name says when it was made.
_TIMESTAMP = re.compile(r"-(\d{8}T\d{12})Z\.db(\.age)?$")
KEEP_ALL = dt.timedelta(days=30)
WARN_AFTER = dt.timedelta(hours=48)
CHECK_INTERVAL = dt.timedelta(minutes=30)
# The day starts at 3:00 at night, when nobody is entering anything.
DAY_START = dt.timedelta(hours=3)
# Written by the job that carries encrypted copies away: the name of the newest one it copied.
COPIED_MARKER = ".copied"


@dataclass(frozen=True)
class BackupStatus:
    last: dt.datetime | None
    # The newest copy known to have left the machine.
    last_offsite: dt.datetime | None
    offsite_expected: bool

    def is_stale(self, now: dt.datetime) -> bool:
        expected = [self.last] + ([self.last_offsite] if self.offsite_expected else [])
        return any(made is None or now - made > WARN_AFTER for made in expected)


def backup_status(settings: Settings) -> BackupStatus:
    made = _list(settings.backup_dir)
    copied = None
    if settings.offsite_dir is not None:
        marker = settings.offsite_dir / COPIED_MARKER
        copied = _made_at(marker.read_text().strip()) if marker.exists() else None
    return BackupStatus(
        last=max(made.values(), default=None),
        last_offsite=copied,
        offsite_expected=settings.offsite_dir is not None,
    )


async def keep_backed_up(settings: Settings, revision: str | None) -> None:
    """Catch up at startup, then make one backup a day."""
    while True:
        try:
            await asyncio.to_thread(back_up_if_due, settings, revision, dt.datetime.now(dt.UTC))
        except Exception:
            logger.exception("Backup failed, trying again later")
        await asyncio.sleep(CHECK_INTERVAL.total_seconds())


def back_up_if_due(settings: Settings, revision: str | None, now: dt.datetime) -> None:
    def day(moment: dt.datetime) -> dt.date:
        return (moment.astimezone(KYIV) - DAY_START).date()

    last = max(_list(settings.backup_dir).values(), default=None)
    if last is None or day(last) < day(now):
        made = backup_database(settings.database_path, settings.backup_dir, revision=revision)
        logger.info("Backed up database to %s", made)
        _prune(settings.backup_dir, now)
    if settings.offsite_dir is not None and settings.backup_key_path.exists():
        _encrypt_newest(settings, settings.offsite_dir)
        _prune(settings.offsite_dir, now)


def _encrypt_newest(settings: Settings, offsite_dir: Path) -> None:
    backups = _list(settings.backup_dir)
    newest = max(backups, key=lambda path: backups[path])
    target = offsite_dir / f"{newest.name}.age"
    if target.exists():
        return
    key = pyrage.x25519.Recipient.from_str(settings.backup_key_path.read_text().strip())
    partial = target.with_suffix(".partial")
    partial.write_bytes(pyrage.encrypt(newest.read_bytes(), [key]))
    # Safe to read for others, and the job that copies it away runs as another user.
    partial.chmod(0o644)
    partial.rename(target)


def _prune(directory: Path, now: dt.datetime) -> None:
    """Keep everything recent and the first backup of every older month."""
    months = set()
    for path, made in sorted(_list(directory).items(), key=lambda item: item[1]):
        month = (made.year, made.month)
        if now - made > KEEP_ALL and month in months:
            path.unlink()
        months.add(month)


def _list(directory: Path) -> dict[Path, dt.datetime]:
    paths = directory.iterdir() if directory.is_dir() else []
    return {path: made for path in paths if (made := _made_at(path.name))}


def _made_at(name: str) -> dt.datetime | None:
    match = _TIMESTAMP.search(name)
    if match is None:
        return None
    return dt.datetime.strptime(match[1], "%Y%m%dT%H%M%S%f").replace(tzinfo=dt.UTC)


def main() -> None:
    """Make a backup now: `python -m skarb.backup`."""
    # Imported here, because migrations make backups too.
    from skarb.migrate import current_revision

    settings = Settings()
    path = settings.database_path
    print(backup_database(path, settings.backup_dir, revision=current_revision(path)))


if __name__ == "__main__":
    main()
