import datetime as dt
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from skarb import auth, password
from skarb.config import Settings
from skarb.errors import DomainError
from skarb.main import create_app
from skarb.models import LoginSession, User
from skarb.users import ensure_owner

PASSWORD = "correct horse"  # noqa: S105
PUBLIC = {"get_health", "login", "logout"}


@pytest.fixture(autouse=True)
def cheap_hashing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(auth, "SCRYPT_N", 2)


@pytest.fixture
def with_password(anonymous: TestClient) -> TestClient:
    with Session(anonymous.app.state.engine) as session, session.begin():  # type: ignore[attr-defined]
        auth.set_password(session, ensure_owner(session), PASSWORD)
    return anonymous


def log_in(client: TestClient, text: str = PASSWORD) -> int:
    return client.post("/api/auth/login", json={"password": text}).status_code


def works(client: TestClient) -> bool:
    status = client.get("/api/accounts").status_code
    assert status in (200, 401)
    return status == 200


def test_every_route_requires_a_session(anonymous: TestClient) -> None:
    schema = anonymous.get("/api/openapi.json").json()
    checked = 0
    for path, methods in schema["paths"].items():
        for method, operation in methods.items():
            if operation["operationId"] in PUBLIC:
                continue
            url = path.replace("{date}", DATE)
            url = url.replace("{year}", "2026")
            for name in ("account_id", "category_id", "entry_id", "transaction_id", "token_id"):
                url = url.replace(f"{{{name}}}", "1")
            response = anonymous.request(method, url)
            assert response.status_code == 401, f"{method} {path}"
            checked += 1
    assert checked > 20


DATE = "2026-01-15"


def test_login_and_logout(with_password: TestClient) -> None:
    client = with_password
    assert not works(client)
    assert log_in(client, "wrong password") == 401
    assert not works(client)
    assert log_in(client) == 204
    assert works(client)

    token = client.cookies["skarb_session"]
    assert client.post("/api/auth/logout").status_code == 204
    assert not works(client)
    # The old cookie is useless even if someone kept it.
    client.cookies.set("skarb_session", token)
    assert not works(client)


@pytest.mark.parametrize("scheme", ["http", "https"])
def test_cookie_flags(with_password: TestClient, scheme: str) -> None:
    response = with_password.post(
        f"{scheme}://testserver/api/auth/login", json={"password": PASSWORD}
    )
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert ("secure" in cookie) == (scheme == "https")


def test_login_without_a_password_set(anonymous: TestClient) -> None:
    response = anonymous.post("/api/auth/login", json={"password": ""})
    assert response.status_code == 400
    assert "make password" in response.json()["detail"]


def test_too_many_attempts(with_password: TestClient) -> None:
    assert [log_in(with_password, "guess") for _ in range(6)] == [401] * 5 + [429]
    response = with_password.post("/api/auth/login", json={"password": PASSWORD})
    assert response.status_code == 429
    assert 0 < int(response.headers["retry-after"]) <= 900


def test_limiter_forgets_old_attempts_and_separates_clients() -> None:
    now = 0.0
    limiter = auth.LoginLimiter(attempts=2, window=10, clock=lambda: now)
    assert [limiter.begin("a") for _ in range(3)] == [0, 0, 11]
    assert limiter.begin("b") == 0
    now = 10.0
    assert limiter.begin("a") == 0
    limiter.succeed("a")
    assert [limiter.begin("a") for _ in range(2)] == [0, 0]


def test_expired_session(with_password: TestClient) -> None:
    log_in(with_password)
    with Session(with_password.app.state.engine) as session, session.begin():  # type: ignore[attr-defined]
        past = dt.datetime(2020, 1, 1)  # noqa: DTZ001
        session.execute(update(LoginSession).values(expires_at=past))
    assert not works(with_password)
    log_in(with_password)
    with Session(with_password.app.state.engine) as session:  # type: ignore[attr-defined]
        assert len(session.scalars(select(LoginSession)).all()) == 1


def test_secrets_are_not_stored(with_password: TestClient, settings: Settings) -> None:
    log_in(with_password)
    token = with_password.cookies["skarb_session"].encode()
    stored = b"".join(p.read_bytes() for p in Path(settings.data_dir).glob("skarb.db*"))
    assert token not in stored
    assert PASSWORD.encode() not in stored


def test_new_password_signs_out(with_password: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    log_in(with_password)
    with Session(with_password.app.state.engine) as session, session.begin():  # type: ignore[attr-defined]
        auth.set_password(session, ensure_owner(session), "another password")
    assert not works(with_password)
    assert log_in(with_password) == 401
    assert log_in(with_password, "another password") == 204


def test_password_rules(session: Session) -> None:
    user_id = ensure_owner(session)
    with pytest.raises(DomainError):
        auth.set_password(session, user_id, "short")
    assert session.get_one(User, user_id).password_hash is None
    assert auth.hash_password("same") != auth.hash_password("same")


def test_password_command(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(password, "Settings", lambda: settings)
    answers = iter([PASSWORD, "different", PASSWORD, PASSWORD])
    monkeypatch.setattr(password, "getpass", lambda prompt: next(answers))
    with pytest.raises(SystemExit):
        password.main()
    password.main()
    with TestClient(create_app(settings)) as client:
        assert log_in(client) == 204
