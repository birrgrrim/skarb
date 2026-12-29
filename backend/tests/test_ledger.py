import datetime as dt
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from decimal import Decimal

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from skarb.config import Settings
from skarb.database import create_db_engine
from skarb.ledger import (
    LedgerError,
    PostingData,
    TransactionData,
    create_transaction,
    delete_transaction,
    update_transaction,
)
from skarb.migrate import upgrade_database
from skarb.models import Account, AccountType, Counterparty, Person, Posting, Tag, User
from skarb.money import Money, allocate

DATE = dt.date(2026, 1, 15)


@pytest.fixture
def session(settings: Settings) -> Iterator[Session]:
    upgrade_database(settings)
    engine = create_db_engine(settings.database_path)
    with Session(engine) as session:
        yield session
    engine.dispose()


@dataclass
class Books:
    user: int
    person: int
    counterparty: int
    tag: int
    card: int
    usd: int
    food: int
    home: int


def make_books(session: Session, name: str) -> Books:
    user = User(name=name)
    session.add(user)
    session.flush()

    def account(kind: AccountType, title: str, currency: str | None = None) -> Account:
        return Account(user_id=user.id, type=kind, name=title, currency=currency)

    rows: list[Person | Counterparty | Tag | Account] = [
        Person(user_id=user.id, name="Child"),
        Counterparty(user_id=user.id, name="Shop"),
        Tag(user_id=user.id, name="holiday"),
        account(AccountType.LIABILITY, "Credit card", "UAH"),
        account(AccountType.ASSET, "Dollars", "USD"),
        account(AccountType.EXPENSE, "Food"),
        account(AccountType.EXPENSE, "Home"),
    ]
    session.add_all(rows)
    session.flush()
    return Books(user.id, *(row.id for row in rows))


@pytest.fixture
def books(session: Session) -> Books:
    return make_books(session, "owner")


def uah(account_id: int, minor: int, person_id: int | None = None) -> PostingData:
    return PostingData(account_id, Money(minor, "UAH"), minor, person_id)


def purchase(books: Books) -> TransactionData:
    return TransactionData(DATE, [uah(books.card, -10050), uah(books.food, 10050)])


def count_postings(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(Posting)) or 0


def test_split_purchase_with_details(session: Session, books: Books) -> None:
    data = TransactionData(
        DATE,
        [
            uah(books.card, -10050),
            uah(books.food, 8000),
            uah(books.home, 2050, person_id=books.person),
        ],
        counterparty_id=books.counterparty,
        note="weekly shopping",
        tag_ids=[books.tag],
    )

    created = create_transaction(session, books.user, data)
    session.commit()

    assert [(p.account_id, p.amount, p.person_id) for p in created.postings] == [
        (books.card, -10050, None),
        (books.food, 8000, None),
        (books.home, 2050, books.person),
    ]
    assert [tag.name for tag in created.tags] == ["holiday"]
    assert created.source == "manual"


def test_currency_exchange(session: Session, books: Books) -> None:
    data = TransactionData(
        DATE,
        [uah(books.card, -415000), PostingData(books.usd, Money(10000, "USD"), 415000)],
    )

    created = create_transaction(session, books.user, data)

    assert [(p.amount, p.currency, p.base_amount) for p in created.postings] == [
        (-415000, "UAH", -415000),
        (10000, "USD", 415000),
    ]


def test_foreign_purchase_split_across_categories(session: Session, books: Books) -> None:
    lines = [333, 333, 334]
    total = Money(1000, "USD").convert(Decimal("41.2345")).minor
    accounts = [books.food, books.home, books.food]
    postings = [
        PostingData(account, Money(line, "USD"), base)
        for account, line, base in zip(accounts, lines, allocate(total, lines), strict=True)
    ]

    created = create_transaction(
        session,
        books.user,
        TransactionData(DATE, [PostingData(books.usd, Money(-1000, "USD"), -total), *postings]),
    )

    assert sum(p.base_amount for p in created.postings) == 0


@pytest.mark.parametrize(
    ("make_postings", "message"),
    [
        (lambda b: [uah(b.card, -100)], "at least two"),
        (lambda b: [uah(b.card, -100), uah(b.food, 99)], "sum to zero in UAH"),
        (lambda b: [uah(b.card, 0), uah(b.food, 0)], "cannot be zero"),
        (
            lambda b: [uah(b.card, -100), PostingData(b.food, Money(90, "UAH"), 100)],
            "must equal its amount",
        ),
        (
            lambda b: [uah(b.card, 100), PostingData(b.usd, Money(2, "USD"), -100)],
            "same sign",
        ),
        (
            lambda b: [
                PostingData(b.usd, Money(-10, "USD"), -400),
                PostingData(b.food, Money(9, "USD"), 400),
            ],
            "single currency",
        ),
        (
            lambda b: [uah(b.usd, -100), uah(b.food, 100)],
            "is in USD, not UAH",
        ),
        (lambda b: [uah(b.card, -100), uah(9999, 100)], "Account .* does not exist"),
        (lambda b: [uah(b.card, -100), uah(b.food, 100, 9999)], "Person .* does not exist"),
    ],
)
def test_invalid_postings_are_rejected(
    session: Session,
    books: Books,
    make_postings: Callable[[Books], list[PostingData]],
    message: str,
) -> None:
    with pytest.raises(LedgerError, match=message):
        create_transaction(session, books.user, TransactionData(DATE, make_postings(books)))

    assert count_postings(session) == 0


def test_data_of_another_user_is_out_of_reach(session: Session, books: Books) -> None:
    other = make_books(session, "other")
    foreign = create_transaction(session, other.user, purchase(other))
    valid = purchase(books)

    for data in (
        purchase(other),
        replace(valid, counterparty_id=other.counterparty),
        replace(valid, tag_ids=[other.tag]),
    ):
        with pytest.raises(LedgerError, match="does not exist"):
            create_transaction(session, books.user, data)
    with pytest.raises(LedgerError, match="does not exist"):
        update_transaction(session, books.user, foreign.id, valid)
    with pytest.raises(LedgerError, match="does not exist"):
        delete_transaction(session, books.user, foreign.id)


def test_update_replaces_postings(session: Session, books: Books) -> None:
    created = create_transaction(
        session, books.user, purchase(books), source="bank", external_id="42"
    )
    session.commit()

    new = TransactionData(DATE, [uah(books.card, -500), uah(books.home, 500)], note="fixed")
    updated = update_transaction(session, books.user, created.id, new)
    session.commit()

    assert [p.amount for p in updated.postings] == [-500, 500]
    assert (updated.note, updated.source, updated.external_id) == ("fixed", "bank", "42")
    assert count_postings(session) == 2


def test_rejected_update_changes_nothing(session: Session, books: Books) -> None:
    created = create_transaction(session, books.user, purchase(books))
    session.commit()

    bad = TransactionData(DATE, [uah(books.card, -5), uah(books.food, 4)], note="bad")
    with pytest.raises(LedgerError):
        update_transaction(session, books.user, created.id, bad)
    session.commit()
    session.expire_all()

    assert created.note == ""
    assert [p.amount for p in created.postings] == [-10050, 10050]


def test_delete_removes_postings_and_tag_links(session: Session, books: Books) -> None:
    data = replace(purchase(books), tag_ids=[books.tag])
    created = create_transaction(session, books.user, data)
    session.commit()

    delete_transaction(session, books.user, created.id)
    session.commit()

    assert count_postings(session) == 0
    assert session.scalar(text("SELECT count(*) FROM transaction_tags")) == 0


def test_external_record_cannot_be_imported_twice(session: Session, books: Books) -> None:
    create_transaction(session, books.user, purchase(books), source="bank", external_id="1")
    with pytest.raises(IntegrityError):
        create_transaction(session, books.user, purchase(books), source="bank", external_id="1")


def test_manual_transactions_may_repeat(session: Session, books: Books) -> None:
    create_transaction(session, books.user, purchase(books))
    create_transaction(session, books.user, purchase(books))

    assert count_postings(session) == 4


def test_used_account_cannot_be_deleted(session: Session, books: Books) -> None:
    create_transaction(session, books.user, purchase(books))
    with pytest.raises(IntegrityError):
        session.execute(text("DELETE FROM accounts WHERE id = :id"), {"id": books.card})


def test_database_refuses_fractional_amounts(session: Session, books: Books) -> None:
    created = create_transaction(session, books.user, purchase(books))
    with pytest.raises(IntegrityError, match="amount_is_integer"):
        session.execute(
            text("UPDATE postings SET amount = 0.5 WHERE transaction_id = :id"),
            {"id": created.id},
        )


@pytest.mark.parametrize(("kind", "currency"), [("asset", None), ("expense", "UAH")])
def test_only_places_with_money_have_a_currency(
    session: Session, books: Books, kind: str, currency: str | None
) -> None:
    session.add(
        Account(user_id=books.user, type=AccountType(kind), name="Wrong", currency=currency)
    )
    with pytest.raises(IntegrityError, match="currency_by_type"):
        session.flush()
