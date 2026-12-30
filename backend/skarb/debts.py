"""Loans and debts: how much is left, how it changed, and what is still to be paid."""

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from itertools import accumulate

from sqlalchemy import select
from sqlalchemy.orm import Session

from skarb.accounts import MONEY_ACCOUNT_TYPES, account_balances, get_account
from skarb.balances import CORRECTION_SOURCE
from skarb.errors import DomainError
from skarb.models import Account, AccountPurpose, AccountType, LoanTerms, Posting, Transaction
from skarb.money import BASE_CURRENCY
from skarb.periods import last_months, shift_month
from skarb.rates import today
from skarb.valuation import Converter, ReportCurrency

# Banks here count interest by calendar days, but over a year of 360.
YEAR_DAYS = 360
# A payment made this many days before it is due, or later, is that payment and not an extra one.
EARLY_DAYS = 20
MAX_PAYMENTS = 600


@dataclass(frozen=True)
class LoanPayment:
    date: dt.date
    principal: int
    interest: int
    # Insurance or another yearly cost, not a part of the loan.
    extra: int
    left: int


@dataclass(frozen=True)
class DebtChange:
    """opening - paid + borrowed + other = closing, all positive while something is owed."""

    account_id: int
    # Someone owes it to the owner of the books.
    owed_to_me: bool
    opening: int
    paid: int
    borrowed: int
    # Changes in exchange rates and balance corrections.
    other: int
    closing: int
    # What the loan cost in this period, on top of what was paid off.
    interest: int
    # In the currency of the account: owed at the end of the period, now, and at the most.
    held: int
    left: int
    peak: int
    schedule: list[LoanPayment] = field(default_factory=list)


def report(
    session: Session,
    user_id: int,
    date_from: dt.date,
    date_to: dt.date,
    currency: ReportCurrency = BASE_CURRENCY,
) -> list[DebtChange]:
    """Every debt that is not over, or that changed in the period."""
    converter = Converter(session, currency)
    interest = _interest(session, user_id, date_from, date_to, converter)
    result = []
    for account, sign, moves in _debts(session, user_id):
        assert account.currency is not None  # noqa: S101
        before = sum(m.amount for m in moves if m.date < date_from) * sign
        after = sum(m.amount for m in moves if m.date <= date_to) * sign
        inside = [m for m in moves if date_from <= m.date <= date_to]
        left = sum(m.amount for m in moves) * sign
        if not (before or after or left or inside):
            continue
        totals = converter.total(
            (m.base_amount * sign < 0, m.date, abs(m.base_amount))
            for m in inside
            if not m.is_correction
        )
        paid, borrowed = totals.get(True, 0), totals.get(False, 0)
        opening = round(converter.value(before, account.currency, date_from - dt.timedelta(days=1)))
        closing = round(converter.value(after, account.currency, date_to))
        days: defaultdict[dt.date, int] = defaultdict(int)
        for move in moves:
            days[move.date] += move.amount * sign
        result.append(
            DebtChange(
                account_id=account.id,
                owed_to_me=sign > 0,
                opening=opening,
                paid=paid,
                borrowed=borrowed,
                other=closing - opening + paid - borrowed,
                closing=closing,
                interest=interest.get(account.id, 0),
                held=after,
                left=left,
                peak=max(accumulate(days[day] for day in sorted(days)), default=0),
                schedule=schedule(session, account),
            )
        )
    return result


def owed_by_month(
    session: Session, user_id: int, last: dt.date, currency: ReportCurrency, months: int = 12
) -> list[tuple[dt.date, int]]:
    """What the owner owed in total at the end of every month. Debts to the owner are left out."""
    converter = Converter(session, currency)
    owed = [(a.currency, moves) for a, sign, moves in _debts(session, user_id) if sign < 0]
    result = []
    for first in last_months(last, months):
        end = shift_month(first, 1) - dt.timedelta(days=1)
        total = Decimal()
        for held, moves in owed:
            assert held is not None  # noqa: S101
            total -= converter.value(sum(m.amount for m in moves if m.date <= end), held, end)
        result.append((first, round(total)))
    return result


def get_terms(session: Session, user_id: int, account_id: int) -> LoanTerms | None:
    return session.get(LoanTerms, get_account(session, user_id, account_id).id)


def set_terms(session: Session, user_id: int, terms: LoanTerms) -> LoanTerms:
    account = get_account(session, user_id, terms.account_id)
    if account.type is not AccountType.LIABILITY or account.purpose is not AccountPurpose.DEBT:
        raise DomainError("Only a loan can have a payment calendar")
    if (terms.later_rate is None) != (terms.later_rate_from is None):
        raise DomainError("A later rate needs the date it starts on, and the other way round")
    if (terms.yearly_cost is None) != (terms.yearly_cost_from is None):
        raise DomainError("A yearly cost needs its first date, and the other way round")
    terms = session.merge(terms)
    session.flush()
    payments = schedule(session, account)
    if payments and payments[-1].left:
        raise DomainError("With this payment the loan is never paid off")
    return terms


def delete_terms(session: Session, user_id: int, account_id: int) -> None:
    if terms := get_terms(session, user_id, account_id):
        session.delete(terms)
        session.flush()


def schedule(session: Session, account: Account) -> list[LoanPayment]:
    """What is still to be paid, from what is really owed now.

    So paying extra makes it shorter. Empty without terms, or when nothing is owed.
    """
    terms = session.get(LoanTerms, account.id)
    owed = -account_balances(session, account.user_id).get(account.id, 0)
    if terms is None or owed <= 0:
        return []
    now = today()
    due = now.replace(day=terms.payment_day)
    if due < now:
        due = shift_month(due, 1)
    if _is_paid(session, account.id, due, now):
        due = shift_month(due, 1)
    payments: list[LoanPayment] = []
    while owed and len(payments) < MAX_PAYMENTS:
        start = shift_month(due, -1)
        rate = terms.rate
        if (
            terms.later_rate is not None
            and terms.later_rate_from
            and start >= terms.later_rate_from
        ):
            rate = terms.later_rate
        exact = owed * rate * (due - start).days / (100 * YEAR_DAYS)
        interest = int(exact.quantize(Decimal(1), rounding=ROUND_HALF_UP))
        principal = min(owed, terms.payment - interest)
        owed -= principal
        extra = _yearly_cost(terms, start, due) if owed else 0
        payments.append(LoanPayment(due, principal, interest, extra, owed))
        if principal <= 0:
            break
        due = shift_month(due, 1)
    return payments


def _yearly_cost(terms: LoanTerms, after: dt.date, until: dt.date) -> int:
    """When an anniversary of the first one falls after one payment and by the next."""
    first = terms.yearly_cost_from
    if first is None or terms.yearly_cost is None or until < first:
        return 0
    first = first.replace(day=min(first.day, 28))
    dates = (first.replace(year=year) for year in {after.year, until.year})
    return terms.yearly_cost if any(after < date <= until for date in dates) else 0


def _is_paid(session: Session, account_id: int, due: dt.date, now: dt.date) -> bool:
    query = (
        select(Posting.id)
        .join(Transaction, Posting.transaction_id == Transaction.id)
        .where(
            Posting.account_id == account_id,
            Posting.amount > 0,
            Transaction.source != CORRECTION_SOURCE,
            Transaction.date.between(due - dt.timedelta(days=EARLY_DAYS), now),
        )
    )
    return session.scalar(query.limit(1)) is not None


@dataclass(frozen=True)
class _Move:
    date: dt.date
    amount: int
    base_amount: int
    is_correction: bool


def _debts(session: Session, user_id: int) -> list[tuple[Account, int, list[_Move]]]:
    """Debt accounts, the sign that makes what is owed positive, and all their postings."""
    accounts = session.scalars(
        select(Account)
        .where(
            Account.user_id == user_id,
            Account.type.in_(MONEY_ACCOUNT_TYPES),
            Account.purpose == AccountPurpose.DEBT,
        )
        .order_by(Account.id)
    ).all()
    moves: defaultdict[int, list[_Move]] = defaultdict(list)
    rows = session.execute(
        select(
            Posting.account_id,
            Transaction.date,
            Posting.amount,
            Posting.base_amount,
            Transaction.source,
        )
        .join(Transaction, Posting.transaction_id == Transaction.id)
        .where(Posting.account_id.in_([account.id for account in accounts]))
    )
    for account_id, date, amount, base_amount, source in rows:
        moves[account_id].append(_Move(date, amount, base_amount, source == CORRECTION_SOURCE))
    return [(a, 1 if a.type is AccountType.ASSET else -1, moves[a.id]) for a in accounts]


def _interest(
    session: Session, user_id: int, date_from: dt.date, date_to: dt.date, converter: Converter
) -> dict[int, int]:
    """Expenses recorded together with a payment, by debt account."""
    debt = (
        select(Posting.transaction_id, Posting.account_id)
        .join(Account, Posting.account_id == Account.id)
        .where(Account.user_id == user_id, Account.purpose == AccountPurpose.DEBT)
        .where(Account.type.in_(MONEY_ACCOUNT_TYPES))
        .distinct()
        .subquery()
    )
    rows = session.execute(
        select(debt.c.account_id, Transaction.date, Posting.base_amount)
        .join(Transaction, Posting.transaction_id == Transaction.id)
        .join(debt, debt.c.transaction_id == Transaction.id)
        .join(Account, Posting.account_id == Account.id)
        .where(
            Account.type == AccountType.EXPENSE,
            Transaction.source != CORRECTION_SOURCE,
            Transaction.date.between(date_from, date_to),
        )
    )
    return converter.total((account_id, date, amount) for account_id, date, amount in rows)
