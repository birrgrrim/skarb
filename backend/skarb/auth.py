"""Password login and sessions."""

import base64
import datetime as dt
import hashlib
import hmac
import secrets
import threading
import time
from collections.abc import Callable

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from skarb.errors import DomainError, NotFoundError
from skarb.models import AccessToken, LoginSession, User

SESSION_LIFETIME = dt.timedelta(days=90)
MIN_PASSWORD_LENGTH = 10

# OWASP recommendation for scrypt. One hash needs 128 MB.
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**17, 8, 1
SCRYPT_MAX_MEMORY = 256 * 1024 * 1024
# One at a time, so that a burst of logins cannot exhaust the memory.
_hashing = threading.Lock()


def set_password(session: Session, user_id: int, password: str) -> None:
    """Also signs out everywhere."""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise DomainError(f"The password needs at least {MIN_PASSWORD_LENGTH} characters")
    session.get_one(User, user_id).password_hash = hash_password(password)
    session.execute(delete(LoginSession).where(LoginSession.user_id == user_id))
    session.flush()


def check_password(session: Session, user_id: int, password: str) -> bool:
    stored = session.get_one(User, user_id).password_hash
    if stored is None:
        raise DomainError("No password is set yet. Run `make password` on the server")
    return verify_password(password, stored)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    key = _scrypt(password, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P)
    parts = ("scrypt", SCRYPT_N, SCRYPT_R, SCRYPT_P, _encode(salt), _encode(key))
    return "$".join(map(str, parts))


def verify_password(password: str, stored: str) -> bool:
    _, n, r, p, salt, key = stored.split("$")
    actual = _scrypt(password, base64.b64decode(salt), int(n), int(r), int(p))
    return hmac.compare_digest(actual, base64.b64decode(key))


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    with _hashing:
        return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, maxmem=SCRYPT_MAX_MEMORY)


def _encode(value: bytes) -> str:
    return base64.b64encode(value).decode()


def start_session(session: Session, user_id: int) -> str:
    """Return a new token. Only its hash is stored, so a leaked backup contains no logins."""
    now = _now()
    session.execute(delete(LoginSession).where(LoginSession.expires_at <= now))
    token = secrets.token_urlsafe(32)
    session.add(
        LoginSession(
            token_hash=_hash_token(token), user_id=user_id, expires_at=now + SESSION_LIFETIME
        )
    )
    session.flush()
    return token


def find_user_id(session: Session, token: str) -> int | None:
    return session.scalar(
        select(LoginSession.user_id).where(
            LoginSession.token_hash == _hash_token(token), LoginSession.expires_at > _now()
        )
    )


def end_session(session: Session, token: str) -> None:
    session.execute(delete(LoginSession).where(LoginSession.token_hash == _hash_token(token)))


def create_access_token(
    session: Session, user_id: int, name: str, *, can_draft: bool = False
) -> tuple[AccessToken, str]:
    """Returns the key itself as well. It cannot be shown again."""
    name = " ".join(name.split())
    if not name:
        raise DomainError("A name is required")
    # The prefix makes a leaked key easy to recognise and to scan for.
    key = f"skarb_{secrets.token_urlsafe(32)}"
    token = AccessToken(
        user_id=user_id, name=name, token_hash=_hash_token(key), can_draft=can_draft
    )
    session.add(token)
    session.flush()
    return token, key


def list_access_tokens(session: Session, user_id: int) -> list[AccessToken]:
    query = select(AccessToken).where(AccessToken.user_id == user_id).order_by(AccessToken.id)
    return list(session.scalars(query))


def allow_drafts(session: Session, user_id: int, token_id: int, allowed: bool) -> AccessToken:
    token = _get_access_token(session, user_id, token_id)
    token.can_draft = allowed
    return token


def revoke_access_token(session: Session, user_id: int, token_id: int) -> None:
    session.delete(_get_access_token(session, user_id, token_id))


def find_access_token(session: Session, key: str) -> AccessToken | None:
    return session.scalar(select(AccessToken).where(AccessToken.token_hash == _hash_token(key)))


def _get_access_token(session: Session, user_id: int, token_id: int) -> AccessToken:
    token = session.get(AccessToken, token_id)
    if token is None or token.user_id != user_id:
        raise NotFoundError(f"Access key {token_id} does not exist")
    return token


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC).replace(tzinfo=None)


class LoginLimiter:
    """Limits password guesses per client address. Kept in memory: a restart resets it."""

    def __init__(
        self,
        attempts: int = 5,
        window: float = 15 * 60,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._attempts = attempts
        self._window = window
        self._clock = clock
        self._started: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def begin(self, client: str) -> int:
        """Count an attempt before checking it, so parallel guesses cannot slip through.

        Returns the seconds to wait, or 0 when the attempt is allowed.
        """
        with self._lock:
            now = self._clock()
            recent = {
                name: [t for t in times if t > now - self._window]
                for name, times in self._started.items()
            }
            self._started = {name: times for name, times in recent.items() if times}
            times = self._started.setdefault(client, [])
            if len(times) >= self._attempts:
                return int(times[0] + self._window - now) + 1
            times.append(now)
            return 0

    def succeed(self, client: str) -> None:
        with self._lock:
            self._started.pop(client, None)
