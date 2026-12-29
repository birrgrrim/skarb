import datetime as dt

import pytest
from sqlalchemy.orm import Session

from skarb.categories import (
    CategoryError,
    archive_category,
    create_category,
    create_default_categories,
    list_categories,
    merge_category,
    move_category,
    rename_category,
    restore_category,
)
from skarb.errors import NotFoundError
from skarb.ledger import PostingData, TransactionData, create_transaction
from skarb.models import Account, AccountType, User
from skarb.money import Money

EXPENSE, INCOME = AccountType.EXPENSE, AccountType.INCOME


@pytest.fixture
def user(session: Session) -> int:
    user = User(name="owner")
    session.add(user)
    session.flush()
    return user.id


@pytest.mark.parametrize(("language", "name"), [("en", "Groceries"), ("uk", "Продукти")])
def test_default_tree(session: Session, user: int, language: str, name: str) -> None:
    create_default_categories(session, user, language)  # type: ignore[arg-type]

    categories = {c.id: c for c in list_categories(session, user)}
    groceries = next(c for c in categories.values() if c.name == name)
    assert groceries.parent_id is not None
    assert categories[groceries.parent_id].parent_id is None
    with pytest.raises(CategoryError, match="already exist"):
        create_default_categories(session, user, "en")


def test_names_are_unique_among_siblings_ignoring_case(session: Session, user: int) -> None:
    food = create_category(session, user, EXPENSE, "  Їжа ")
    assert food.name == "Їжа"

    with pytest.raises(CategoryError, match="already exists"):
        create_category(session, user, EXPENSE, "їжа")
    create_category(session, user, EXPENSE, "Їжа", parent_id=food.id)
    create_category(session, user, INCOME, "Їжа")
    rename_category(session, user, food.id, "ЇЖА")
    with pytest.raises(CategoryError, match="needs a name"):
        rename_category(session, user, food.id, " ")


def test_move(session: Session, user: int) -> None:
    food = create_category(session, user, EXPENSE, "Food")
    home = create_category(session, user, EXPENSE, "Home")
    water = create_category(session, user, EXPENSE, "Water", parent_id=food.id)

    assert move_category(session, user, water.id, home.id).parent_id == home.id
    assert move_category(session, user, water.id, None).parent_id is None


def test_invalid_moves_are_rejected(session: Session, user: int) -> None:
    food = create_category(session, user, EXPENSE, "Food")
    fruit = create_category(session, user, EXPENSE, "Fruit", parent_id=food.id)
    home = create_category(session, user, EXPENSE, "Home")
    work = create_category(session, user, INCOME, "Work")

    for category, parent, message in (
        (home, fruit, "two levels"),
        (food, home, "two levels"),
        (home, home, "own parent"),
        (home, work, "cannot be mixed"),
    ):
        with pytest.raises(CategoryError, match=message):
            move_category(session, user, category.id, parent.id)


def test_merge_keeps_history(session: Session, user: int) -> None:
    card = Account(user_id=user, type=AccountType.ASSET, name="Card", currency="UAH")
    session.add(card)
    cafes = create_category(session, user, EXPENSE, "Cafes")
    coffee = create_category(session, user, EXPENSE, "Coffee")
    spent = create_transaction(
        session,
        user,
        TransactionData(
            dt.date(2026, 1, 1),
            [
                PostingData(card.id, Money(-100, "UAH"), -100),
                PostingData(coffee.id, Money(100, "UAH"), 100),
            ],
        ),
    )

    merge_category(session, user, coffee.id, cafes.id)
    session.commit()

    assert [p.account_id for p in spent.postings] == [card.id, cafes.id]
    assert list_categories(session, user) == [cafes]


def test_invalid_merges_are_rejected(session: Session, user: int) -> None:
    food = create_category(session, user, EXPENSE, "Food")
    fruit = create_category(session, user, EXPENSE, "Fruit", parent_id=food.id)
    work = create_category(session, user, INCOME, "Work")

    for source, target, message in (
        (food, food, "into itself"),
        (fruit, work, "income and expense"),
        (food, fruit, "subcategories first"),
    ):
        with pytest.raises(CategoryError, match=message):
            merge_category(session, user, source.id, target.id)


def test_archive_and_restore(session: Session, user: int) -> None:
    food = create_category(session, user, EXPENSE, "Food")
    fruit = create_category(session, user, EXPENSE, "Fruit", parent_id=food.id)

    archive_category(session, user, food.id)

    assert list_categories(session, user) == []
    assert list_categories(session, user, include_archived=True) == [food, fruit]
    with pytest.raises(CategoryError, match="archived"):
        create_category(session, user, EXPENSE, "Vegetables", parent_id=food.id)
    with pytest.raises(CategoryError, match="parent category first"):
        restore_category(session, user, fruit.id)
    restore_category(session, user, food.id)
    restore_category(session, user, fruit.id)
    assert list_categories(session, user) == [food, fruit]


def test_only_own_categories_are_reachable(session: Session, user: int) -> None:
    other = User(name="other")
    card = Account(user_id=user, type=AccountType.ASSET, name="Card", currency="UAH")
    session.add_all([other, card])
    session.flush()
    foreign = create_category(session, other.id, EXPENSE, "Food")

    for category_id in (foreign.id, card.id, 9999):
        with pytest.raises(NotFoundError, match="does not exist"):
            rename_category(session, user, category_id, "New")
    with pytest.raises(CategoryError, match="not a category type"):
        create_category(session, user, AccountType.ASSET, "Card")
