import pytest
from fastapi.testclient import TestClient

from skarb import __version__
from skarb.config import Settings


def test_health_ok(client: TestClient) -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__, "database": "ok"}


def test_health_reports_broken_database(client: TestClient, settings: Settings) -> None:
    client.app.state.engine.dispose()  # type: ignore[attr-defined]
    for path in settings.data_dir.glob("skarb.db*"):
        path.unlink()

    response = client.get("/api/health")

    assert response.status_code == 503
    assert response.json()["database"] == "error"


@pytest.mark.parametrize("path", ["/", "/transactions/42"])
def test_pages_get_the_spa_shell(client: TestClient, path: str) -> None:
    response = client.get(path)

    assert response.status_code == 200
    assert response.text == "spa shell"


def test_assets_are_served(client: TestClient) -> None:
    assert client.get("/_app/app.js").text == "js"


@pytest.mark.parametrize("path", ["/api/unknown", "/_app/missing.js"])
def test_unknown_api_and_asset_paths_are_404(client: TestClient, path: str) -> None:
    assert client.get(path).status_code == 404
