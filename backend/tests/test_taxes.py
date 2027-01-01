import datetime as dt
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from skarb import taxes
from skarb.categories import create_default_categories, merge_category
from skarb.errors import DomainError
from skarb.ledger import PostingData, TransactionData, create_transaction
from skarb.models import Account, AccountType, FxRate, TaxKind, TaxRule
from skarb.money import Money
from skarb.taxes import Quarter
from skarb.users import ensure_owner

TODAY = dt.date(2026, 12, 29)
SOCIAL = 570702


@pytest.fixture
def books(session: Session) -> "Books":
    return Books(session)


class Books:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.user = ensure_owner(session)
        create_default_categories(session, self.user, "uk")
        self.business = self.account("Business", True)
        self.card = self.account("Card", False)
        self.work = self.category("Дохід ФОП")

    def account(self, name: str, business: bool) -> int:
        account = Account(
            user_id=self.user,
            type=AccountType.ASSET,
            currency="UAH",
            name=name,
            is_business=business,
        )
        self.session.add(account)
        self.session.flush()
        return account.id

    def category(self, name: str) -> int:
        return self.session.scalars(select(Account.id).where(Account.name == name)).one()

    def move(self, date: str, source: int, target: int, minor: int) -> None:
        postings = [
            PostingData(target, Money(minor, "UAH"), minor),
            PostingData(source, Money(-minor, "UAH"), -minor),
        ]
        create_transaction(
            self.session, self.user, TransactionData(dt.date.fromisoformat(date), postings)
        )

    def earn(self, date: str, minor: int) -> None:
        self.move(date, self.work, self.business, minor)

    def pay(self, date: str, category: str, minor: int) -> None:
        self.move(date, self.card, self.category(category), minor)

    def dues(
        self, kind: TaxKind, year: int = 2026, today: dt.date = TODAY
    ) -> list[tuple[int, int]]:
        report = taxes.year_report(self.session, self.user, year, today)
        return [(d.accrued, d.paid) for q in report.quarters for d in q.dues if d.kind == kind]


def test_quarters() -> None:
    last = Quarter.of(dt.date(2026, 12, 31))
    assert (last, last.start, last.end) == (
        Quarter(2026, 4),
        dt.date(2026, 10, 1),
        dt.date(2026, 12, 31),
    )
    assert last.next == Quarter(2027, 1)


def test_accrual_and_deadlines(books: Books) -> None:
    books.earn("2026-01-10", 10_001)
    books.earn("2026-03-31", 10_000)
    books.earn("2026-04-01", 10_001)
    books.earn("2025-12-31", 99_999)
    books.move("2026-02-01", books.work, books.card, 50_000)  # Not business income.
    books.move("2026-02-02", books.business, books.card, 5_000)

    report = taxes.year_report(books.session, books.user, 2026, dt.date(2026, 4, 5))
    assert [(q.income, q.income_year) for q in report.quarters] == [
        (20_001, 20_001),
        (10_001, 30_002),
    ]
    # Rounded for each quarter, 1000.05 and 500.05, and for the year, 1500.1.
    assert books.dues(TaxKind.SINGLE, today=dt.date(2026, 4, 5)) == [(1000, 0), (500, 0)]
    assert report.quarters[-1].dues[0].accrued_year == 1500
    assert books.dues(TaxKind.SOCIAL, today=dt.date(2026, 4, 5)) == [(SOCIAL, 0)] * 2


def test_foreign_income_is_rounded_up(books: Books) -> None:
    books.session.add(FxRate(currency="USD", date=dt.date(2026, 1, 10), rate=Decimal("40.0011")))

    def earn(date: str, minor: int, base: int) -> None:
        postings = [
            PostingData(books.business, Money(base, "UAH"), base),
            PostingData(books.work, Money(-minor, "USD"), -base),
        ]
        create_transaction(
            books.session, books.user, TransactionData(dt.date.fromisoformat(date), postings)
        )

    earn("2026-01-10", 1_000, 40_001)  # 40001.1 at the NBU rate
    earn("2026-01-10", 10_000, 400_011)  # exact, nothing to round
    earn("2026-01-10", 1_000, 39_000)  # another rate
    earn("2026-03-10", 1_000, 41_000)  # no NBU rate

    report = taxes.year_report(books.session, books.user, 2026, dt.date(2026, 3, 31))
    assert [row.base_amount for row in report.quarters[0].incomes] == [
        40_002,
        400_011,
        39_000,
        41_000,
    ]
    assert report.quarters[0].income == 520_013


def test_tax_is_rounded_to_the_nearest(books: Books) -> None:
    books.earn("2026-01-10", 12_345_665)
    books.earn("2026-04-10", 12_345_665)
    today = dt.date(2026, 4, 30)
    # 617283.25 and 123456.65 for a quarter, 1234566.5 and 246913.3 for the year.
    assert books.dues(TaxKind.SINGLE, today=today) == [(617_283, 0)] * 2
    assert books.dues(TaxKind.LEVY, today=today) == [(123_457, 0)] * 2
    last = taxes.year_report(books.session, books.user, 2026, today).quarters[-1]
    assert [due.accrued_year for due in last.dues[:2]] == [1_234_567, 246_913]


def test_deadlines(books: Books) -> None:
    books.earn("2026-10-01", 100)
    report = taxes.year_report(books.session, books.user, 2026, TODAY).quarters[-1]
    assert report.declaration_deadline == dt.date(2027, 2, 9)
    assert {d.kind: d.deadline for d in report.dues} == {
        TaxKind.SINGLE: dt.date(2027, 2, 19),
        TaxKind.LEVY: dt.date(2027, 2, 19),
        TaxKind.SOCIAL: dt.date(2027, 1, 19),
    }


def test_payments_cover_the_oldest_quarter_first(books: Books) -> None:
    for month in ("01", "04", "07", "10"):
        books.earn(f"2026-{month}-01", 100_000)
    books.pay("2026-08-01", "Єдиний податок", 7_000)
    assert books.dues(TaxKind.SINGLE) == [(5000, 5000), (5000, 2000), (5000, 0), (5000, 0)]
    books.pay("2027-01-10", "Єдиний податок", 14_000)
    january = dt.date(2027, 1, 15)
    assert books.dues(TaxKind.SINGLE, today=january)[-1] == (5000, 5000)
    # The extra 1000 waits for the first tax of the next year.
    report = taxes.year_report(books.session, books.user, 2027, january)
    assert report.prepaid[TaxKind.SINGLE] == 1000


def test_settled_quarters(books: Books) -> None:
    books.earn("2026-01-01", 100_000)
    books.earn("2026-07-01", 100_000)
    books.pay("2026-05-01", "Єдиний податок", 5_000)
    books.pay("2026-11-05", "Єдиний податок", 4_000)
    taxes.settle_until(books.session, books.user, dt.date(2026, 6, 30))
    assert books.dues(TaxKind.SINGLE) == [(5000, 5000), (0, 0), (5000, 4000), (0, 0)]
    assert books.dues(TaxKind.SOCIAL)[1:3] == [(SOCIAL, SOCIAL), (SOCIAL, 0)]
    with pytest.raises(DomainError):
        taxes.settle_until(books.session, books.user, dt.date(2026, 6, 29))
    taxes.settle_until(books.session, books.user, None)
    assert books.dues(TaxKind.SINGLE)[2] == (5000, 4000)


def test_merged_tax_category_is_still_recognised(books: Books) -> None:
    books.earn("2026-01-01", 100_000)
    books.pay("2026-05-01", "Єдиний податок", 5_000)
    fees = books.category("Одяг і взуття")
    merge_category(books.session, books.user, books.category("Єдиний податок"), fees)
    assert books.dues(TaxKind.SINGLE)[0] == (5000, 5000)
    with pytest.raises(DomainError):
        merge_category(books.session, books.user, books.category("ЄСВ"), fees)


def test_rules(session: Session) -> None:
    rule = taxes.rule_on(session, dt.date(2026, 6, 1))
    assert taxes.income_limit(rule) == 10_091_049_00
    assert rule.verified
    later = taxes.rule_on(session, dt.date(2027, 1, 1))
    assert (later.minimum_wage, later.verified) == (Decimal(9546), True)
    with pytest.raises(DomainError):
        taxes.rule_on(session, dt.date(2025, 12, 31))
    assert all(isinstance(r.single_rate, Decimal) for r in session.scalars(select(TaxRule)))


def test_incomes_name_the_account(books: Books) -> None:
    books.earn("2026-02-01", 100)
    # Income on a personal account is not taxed.
    books.move("2026-02-02", books.work, books.card, 500)

    incomes = (
        taxes.year_report(books.session, books.user, 2026, dt.date(2026, 3, 1)).quarters[0].incomes
    )

    assert [(row.account, row.client, row.base_amount) for row in incomes] == [
        ("Business", None, 100)
    ]


def test_no_income_means_no_quarters(books: Books) -> None:
    assert taxes.year_report(books.session, books.user, 2026, TODAY).quarters == []
