"""Taxes of a sole proprietor (FOP) in group 3 without VAT.

Each quarter owes the tax on its own income. The declaration also needs the tax on the year
to date. Every fraction of a kopiyka is rounded up, so that the tax is never short. Because
of that the quarters can add up to a kopiyka or two more than the year.
"""

import datetime as dt
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import ROUND_CEILING, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from skarb.errors import DomainError
from skarb.models import (
    Account,
    AccountType,
    Counterparty,
    Posting,
    TaxKind,
    TaxRule,
    Transaction,
    User,
)
from skarb.money import BASE_CURRENCY, Money
from skarb.rates import KYIV, RateNotFoundError, rate_on

DECLARATION_DAYS = 40
PAYMENT_DAYS = DECLARATION_DAYS + 10
MONTHS_IN_QUARTER = 3


@dataclass(frozen=True, order=True)
class Quarter:
    year: int
    number: int

    @classmethod
    def of(cls, date: dt.date) -> "Quarter":
        return cls(date.year, (date.month + 2) // 3)

    @property
    def start(self) -> dt.date:
        return dt.date(self.year, self.number * 3 - 2, 1)

    @property
    def end(self) -> dt.date:
        return self.next.start - dt.timedelta(days=1)

    @property
    def next(self) -> "Quarter":
        if self.number == 4:
            return Quarter(self.year + 1, 1)
        return Quarter(self.year, self.number + 1)


@dataclass(frozen=True)
class Income:
    transaction_id: int
    date: dt.date
    account: str
    bank: str | None
    client: str | None
    amount: Money
    base_amount: int
    note: str


@dataclass
class Due:
    """One tax for one quarter, in UAH minor units."""

    kind: TaxKind
    accrued: int
    # From the start of the year. Not used for the social contribution.
    accrued_year: int
    deadline: dt.date
    paid: int = 0

    @property
    def remaining(self) -> int:
        return self.accrued - self.paid


@dataclass
class QuarterReport:
    quarter: Quarter
    rule: TaxRule
    income: int
    income_year: int
    incomes: list[Income]
    dues: list[Due]
    declaration_deadline: dt.date
    # Marked by the user as paid before Skarb knew about payments.
    settled: bool = False


@dataclass
class TaxReport:
    quarters: list[QuarterReport] = field(default_factory=list)
    # Paid, but not needed by any quarter that has started.
    prepaid: dict[TaxKind, int] = field(default_factory=dict)


def year_report(
    session: Session, user_id: int, year: int, today: dt.date | None = None
) -> TaxReport:
    """Quarters of a year that have started, with payments applied to the oldest debt first."""
    today = today or dt.datetime.now(KYIV).date()
    settled_until = session.get_one(User, user_id).taxes_settled_until
    incomes = _incomes(session, user_id)
    first = _first_quarter(session, incomes)
    # Payments of one year can cover the previous one, so everything is calculated in order.
    quarters: list[QuarterReport] = []
    quarter = first
    while quarter <= Quarter.of(today):
        quarters.append(_accrue(session, quarter, incomes))
        quarter = quarter.next

    for report in quarters:
        report.settled = settled_until is not None and report.quarter.end <= settled_until
        if report.settled:
            for due in report.dues:
                due.paid = due.accrued
    prepaid = _payments(session, user_id, settled_until)
    for report in quarters:
        for due in report.dues:
            used = max(0, min(prepaid[due.kind], due.remaining))
            due.paid += used
            prepaid[due.kind] -= used
    return TaxReport(
        quarters=[report for report in quarters if report.quarter.year == year],
        prepaid={kind: amount for kind, amount in prepaid.items() if amount > 0},
    )


def settle_until(session: Session, user_id: int, date: dt.date | None) -> None:
    """Treat all taxes up to the end of a quarter as paid. Payments made by then are ignored."""
    if date is not None and date != Quarter.of(date).end:
        raise DomainError("Choose the last day of a quarter")
    session.get_one(User, user_id).taxes_settled_until = date
    session.flush()


def rule_on(session: Session, date: dt.date) -> TaxRule:
    rule = session.scalar(
        select(TaxRule)
        .where(TaxRule.valid_from <= date)
        .order_by(TaxRule.valid_from.desc())
        .limit(1)
    )
    if rule is None:
        raise DomainError(f"There are no tax rates for {date}")
    return rule


def income_limit(rule: TaxRule) -> int:
    return _minor(rule.minimum_wage * rule.income_limit_wages)


def _first_quarter(session: Session, incomes: Iterable[Income]) -> Quarter:
    earliest_rule = session.scalar(select(func.min(TaxRule.valid_from)))
    assert earliest_rule is not None  # noqa: S101
    dates = [row.date for row in incomes if row.date >= earliest_rule]
    # Without income there is nothing to report yet.
    return Quarter.of(min(dates)) if dates else Quarter(9999, 1)


def _accrue(session: Session, quarter: Quarter, incomes: Iterable[Income]) -> QuarterReport:
    rule = rule_on(session, quarter.start)
    this_year = [row for row in incomes if row.date.year == quarter.year]
    own = [row for row in this_year if Quarter.of(row.date) == quarter]
    before = sum(row.base_amount for row in this_year if Quarter.of(row.date) < quarter)
    income = sum(row.base_amount for row in own)

    def percentage(kind: TaxKind, rate: Decimal) -> Due:
        return Due(
            kind=kind,
            accrued=_round_up(income, rate),
            accrued_year=_round_up(before + income, rate),
            deadline=quarter.end + dt.timedelta(days=PAYMENT_DAYS),
        )

    monthly = _minor(
        (rule.minimum_wage * rule.social_rate).quantize(Decimal("0.01"), ROUND_CEILING)
    )
    social = monthly * MONTHS_IN_QUARTER
    return QuarterReport(
        quarter=quarter,
        rule=rule,
        income=income,
        income_year=before + income,
        incomes=own,
        dues=[
            percentage(TaxKind.SINGLE, rule.single_rate),
            percentage(TaxKind.LEVY, rule.levy_rate),
            Due(
                kind=TaxKind.SOCIAL,
                accrued=social,
                accrued_year=social * quarter.number,
                # Before the 20th of the next month.
                deadline=quarter.next.start.replace(day=19),
            ),
        ],
        declaration_deadline=quarter.end + dt.timedelta(days=DECLARATION_DAYS),
    )


def _incomes(session: Session, user_id: int) -> list[Income]:
    """Income received on business accounts, in UAH for taxes."""
    received = {
        transaction_id: (account, bank)
        for transaction_id, account, bank in session.execute(
            select(Posting.transaction_id, Account.name, Account.institution)
            .join(Account, Posting.account_id == Account.id)
            .where(Account.user_id == user_id, Account.is_business)
        )
    }
    rows = session.execute(
        select(
            Transaction.id,
            Transaction.date,
            Counterparty.name,
            Posting.currency,
            Posting.amount,
            Posting.base_amount,
            Transaction.note,
        )
        .join(Transaction, Posting.transaction_id == Transaction.id)
        .join(Account, Posting.account_id == Account.id)
        .outerjoin(Counterparty, Transaction.counterparty_id == Counterparty.id)
        .where(Transaction.user_id == user_id, Account.type == AccountType.INCOME)
        .order_by(Transaction.date, Posting.id)
    )
    return [
        Income(
            id_,
            date,
            *received[id_],
            client,
            Money(-amount, currency),
            _taxable(session, Money(-amount, currency), -base, date),
            note,
        )
        for id_, date, client, currency, amount, base, note in rows
        if id_ in received
    ]


def _taxable(session: Session, amount: Money, recorded: int, date: dt.date) -> int:
    """Foreign income at the NBU rate, each receipt rounded up, so that tax is never short.

    The ledger rounds to the nearest. Income recorded at another rate stays as it is.
    """
    if amount.currency == BASE_CURRENCY:
        return recorded
    try:
        rate = rate_on(session, amount.currency, date)
    except RateNotFoundError:
        return recorded
    if amount.convert(rate).minor != recorded:
        return recorded
    return amount.convert(rate, rounding=ROUND_CEILING).minor


def _payments(session: Session, user_id: int, after: dt.date | None) -> defaultdict[TaxKind, int]:
    query = (
        select(Account.tax_kind, func.sum(Posting.base_amount))
        .join(Transaction, Posting.transaction_id == Transaction.id)
        .join(Account, Posting.account_id == Account.id)
        .where(Transaction.user_id == user_id, Account.tax_kind.is_not(None))
        .group_by(Account.tax_kind)
    )
    if after is not None:
        query = query.where(Transaction.date > after)
    totals: defaultdict[TaxKind, int] = defaultdict(int)
    for kind, total in session.execute(query):
        assert kind is not None  # noqa: S101
        totals[kind] = total
    return totals


def _round_up(minor: int, rate: Decimal) -> int:
    return int((minor * rate).to_integral_value(ROUND_CEILING))


def _minor(amount: Decimal) -> int:
    return Money.from_decimal(amount, BASE_CURRENCY).minor
