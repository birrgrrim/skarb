"""Simple named lists: people, counterparties and tags."""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from skarb.errors import DomainError, NotFoundError
from skarb.models import Counterparty, Person, Tag


def list_entries[T: (Person, Counterparty, Tag)](
    session: Session, model: type[T], user_id: int
) -> list[T]:
    rows = session.scalars(select(model).where(model.user_id == user_id))
    return sorted(rows, key=lambda row: row.name.casefold())


def save_entry[T: (Person, Counterparty, Tag)](
    session: Session, model: type[T], user_id: int, name: str, entry_id: int | None = None
) -> T:
    """Create an entry, or rename an existing one."""
    name = " ".join(name.split())
    if not name:
        raise DomainError("A name is required")
    for other in list_entries(session, model, user_id):
        if other.id != entry_id and other.name.casefold() == name.casefold():
            raise DomainError(f"{name!r} already exists")
    if entry_id is None:
        entry = model(user_id=user_id)
        session.add(entry)
    else:
        entry = _get(session, model, user_id, entry_id)
    entry.name = name
    session.flush()
    return entry


def set_reimbursed(session: Session, user_id: int, tag_id: int, reimbursed: bool) -> Tag:
    tag = _get(session, Tag, user_id, tag_id)
    tag.is_reimbursed = reimbursed
    return tag


def delete_entry[T: (Person, Counterparty, Tag)](
    session: Session, model: type[T], user_id: int, entry_id: int
) -> None:
    entry = _get(session, model, user_id, entry_id)
    try:
        with session.begin_nested():
            session.delete(entry)
    except IntegrityError as error:
        raise DomainError(f"{entry.name!r} is in use") from error


def _get[T: (Person, Counterparty, Tag)](
    session: Session, model: type[T], user_id: int, entry_id: int
) -> T:
    entry = session.get(model, entry_id)
    if entry is None or entry.user_id != user_id:
        raise NotFoundError(f"{model.__name__} {entry_id} does not exist")
    return entry
