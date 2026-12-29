"""Application settings, read from SKARB_* environment variables."""

import datetime as dt
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SKARB_")

    data_dir: Path = REPO_ROOT / "data"
    frontend_dir: Path = REPO_ROOT / "frontend" / "build"
    log_level: str = "INFO"
    sync_rates: bool = True
    rates_start: dt.date = dt.date(2020, 1, 1)

    @property
    def database_path(self) -> Path:
        return self.data_dir / "skarb.db"

    @property
    def backup_dir(self) -> Path:
        return self.data_dir / "backups"
