from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from skarb.config import Settings
from skarb.main import create_app


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    frontend = tmp_path / "frontend"
    (frontend / "_app").mkdir(parents=True)
    (frontend / "200.html").write_text("spa shell")
    (frontend / "_app" / "app.js").write_text("js")
    return Settings(data_dir=tmp_path / "data", frontend_dir=frontend)


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as client:
        yield client
