"""SQLite engine and declarative base."""

import sqlite3
from pathlib import Path

from sqlalchemy import URL, Engine, MetaData, create_engine, event
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import ConnectionPoolEntry

# Batch migrations can only alter constraints that have a name.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def _casefold(value: str | None) -> str | None:
    return None if value is None else value.casefold()


def create_db_engine(database_path: Path, *, foreign_keys: bool = True) -> Engine:
    """Create an engine. Only migrations should turn foreign key enforcement off."""
    engine = create_engine(URL.create("sqlite", database=str(database_path)))

    @event.listens_for(engine, "connect")
    def configure_connection(connection: sqlite3.Connection, _: ConnectionPoolEntry) -> None:
        # SQLite ignores these pragmas inside a transaction.
        connection.autocommit = True
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute(f"PRAGMA foreign_keys = {'ON' if foreign_keys else 'OFF'}")
        # SQLite's own lower() handles ASCII letters only.
        connection.create_function("casefold", 1, _casefold, deterministic=True)
        # Explicit transactions, so that schema changes roll back too.
        connection.autocommit = False

    return engine
