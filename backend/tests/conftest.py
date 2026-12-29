from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from skarb.api.deps import SESSION_COOKIE
from skarb.auth import start_session
from skarb.config import Settings
from skarb.database import create_db_engine
from skarb.main import create_app
from skarb.migrate import upgrade_database


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    frontend = tmp_path / "frontend"
    (frontend / "_app").mkdir(parents=True)
    (frontend / "200.html").write_text("spa shell")
    (frontend / "_app" / "app.js").write_text("js")
    return Settings(
        data_dir=tmp_path / "data",
        frontend_dir=frontend,
        sync_rates=False,
        daily_backups=False,
    )


@pytest.fixture
def anonymous(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as client:
        yield client


@pytest.fixture
def client(anonymous: TestClient) -> TestClient:
    """Logged in."""
    state = anonymous.app.state  # type: ignore[attr-defined]
    with Session(state.engine) as session, session.begin():
        anonymous.cookies.set(SESSION_COOKIE, start_session(session, state.owner_id))
    return anonymous


@pytest.fixture
def session(settings: Settings) -> Iterator[Session]:
    upgrade_database(settings)
    engine = create_db_engine(settings.database_path)
    with Session(engine) as session:
        yield session
    engine.dispose()
