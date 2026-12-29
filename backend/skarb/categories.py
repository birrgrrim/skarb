"""Categories: a two-level tree of income and expense accounts."""

import datetime as dt
from typing import Literal

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from skarb.default_categories import DEFAULT_CATEGORIES, TAX_CATEGORIES
from skarb.errors import DomainError, NotFoundError
from skarb.models import Account, AccountType, BalanceCheck, Posting

CATEGORY_TYPES = (AccountType.INCOME, AccountType.EXPENSE)

type Language = Literal["en", "uk"]


class CategoryError(DomainError):
    """The requested change is not possible."""


def list_categories(
    session: Session, user_id: int, *, include_archived: bool = False
) -> list[Account]:
    query = select(Account).where(Account.user_id == user_id, Account.type.in_(CATEGORY_TYPES))
    if not include_archived:
        query = query.where(Account.archived_at.is_(None))
    return list(session.scalars(query.order_by(Account.id)))


def create_default_categories(session: Session, user_id: int, language: Language) -> None:
    """Fill an empty tree. The result is ordinary data that the user can change freely."""
    if list_categories(session, user_id, include_archived=True):
        raise CategoryError("Categories already exist")
    for group in DEFAULT_CATEGORIES:
        parent = create_category(session, user_id, group.type, getattr(group.name, language))
        for child in group.children:
            category = create_category(
                session, user_id, group.type, getattr(child, language), parent_id=parent.id
            )
            category.tax_kind = TAX_CATEGORIES.get(child.en)
    session.flush()


def create_category(
    session: Session, user_id: int, kind: AccountType, name: str, parent_id: int | None = None
) -> Account:
    if kind not in CATEGORY_TYPES:
        raise CategoryError(f"{kind} is not a category type")
    category = Account(user_id=user_id, type=kind, name=_clean_name(name))
    _place(session, category, parent_id)
    session.add(category)
    session.flush()
    return category


def rename_category(session: Session, user_id: int, category_id: int, name: str) -> Account:
    category = get_category(session, user_id, category_id)
    name = _clean_name(name)
    _check_name_is_free(session, category, name, category.parent_id)
    category.name = name
    session.flush()
    return category


def move_category(
    session: Session, user_id: int, category_id: int, parent_id: int | None
) -> Account:
    """Move under another top-level category, or to the top level with None."""
    category = get_category(session, user_id, category_id)
    _place(session, category, parent_id)
    session.flush()
    return category


def merge_category(session: Session, user_id: int, source_id: int, target_id: int) -> Account:
    """Move all history from the source to the target, then delete the source."""
    source = get_category(session, user_id, source_id)
    target = get_category(session, user_id, target_id)
    if source.id == target.id:
        raise CategoryError("Cannot merge a category into itself")
    if source.type != target.type:
        raise CategoryError("Cannot merge income and expense categories")
    if _children(session, source):
        raise CategoryError("Move or merge the subcategories first")
    session.execute(
        update(Posting).where(Posting.account_id == source.id).values(account_id=target.id)
    )
    session.execute(
        update(BalanceCheck)
        .where(BalanceCheck.category_id == source.id)
        .values(category_id=target.id)
    )
    # Payments moved, so the target has to be recognised as this tax from now on.
    if source.tax_kind is not None:
        if target.tax_kind not in (None, source.tax_kind):
            raise CategoryError("Different taxes cannot share a category")
        target.tax_kind = source.tax_kind
    session.delete(source)
    session.flush()
    return target


def archive_category(session: Session, user_id: int, category_id: int) -> Account:
    """Hide a category and its subcategories from selection. History stays."""
    category = get_category(session, user_id, category_id)
    now = dt.datetime.now(dt.UTC).replace(tzinfo=None)
    for item in (category, *_children(session, category)):
        item.archived_at = item.archived_at or now
    session.flush()
    return category


def restore_category(session: Session, user_id: int, category_id: int) -> Account:
    category = get_category(session, user_id, category_id)
    if category.parent_id is not None:
        parent = get_category(session, user_id, category.parent_id)
        if parent.archived_at is not None:
            raise CategoryError("Restore the parent category first")
    category.archived_at = None
    session.flush()
    return category


def get_category(session: Session, user_id: int, category_id: int) -> Account:
    category = session.get(Account, category_id)
    if category is None or category.user_id != user_id or category.type not in CATEGORY_TYPES:
        raise NotFoundError(f"Category {category_id} does not exist")
    return category


def _clean_name(name: str) -> str:
    name = " ".join(name.split())
    if not name:
        raise CategoryError("A category needs a name")
    return name


def _children(session: Session, category: Account) -> list[Account]:
    return list(session.scalars(select(Account).where(Account.parent_id == category.id)))


def _place(session: Session, category: Account, parent_id: int | None) -> None:
    """Set the parent, keeping the tree two levels deep and of one type."""
    if parent_id is not None:
        parent = get_category(session, category.user_id, parent_id)
        if parent.id == category.id:
            raise CategoryError("A category cannot be its own parent")
        if parent.type != category.type:
            raise CategoryError("Income and expense categories cannot be mixed")
        if parent.parent_id is not None or (category.id and _children(session, category)):
            raise CategoryError("Categories can only be two levels deep")
        if parent.archived_at is not None:
            raise CategoryError("The parent category is archived")
    _check_name_is_free(session, category, category.name, parent_id)
    category.parent_id = parent_id


def _check_name_is_free(
    session: Session, category: Account, name: str, parent_id: int | None
) -> None:
    siblings = select(Account).where(
        Account.user_id == category.user_id,
        Account.type == category.type,
        Account.parent_id.is_(None) if parent_id is None else Account.parent_id == parent_id,
    )
    # Compared in Python, because SQLite ignores case only for ASCII letters.
    with session.no_autoflush:
        for sibling in session.scalars(siblings):
            if sibling.id != category.id and sibling.name.casefold() == name.casefold():
                raise CategoryError(f"Category {name!r} already exists here")
