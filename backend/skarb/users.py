"""Users. There is a single one for now."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from skarb.models import User


def ensure_owner(session: Session) -> int:
    """Return the ID of the first user, creating it in a new database."""
    owner_id = session.scalar(select(User.id).order_by(User.id).limit(1))
    if owner_id is None:
        owner = User(name="owner")
        session.add(owner)
        session.flush()
        owner_id = owner.id
    return owner_id
