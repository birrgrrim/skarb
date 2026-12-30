"""Ledger tables.

Sign convention: a positive posting is a debit. Money arriving in an asset account and
an expense are positive; money leaving an asset, income and new debt are negative.
"""

import datetime as dt
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    Dialect,
    Enum,
    ForeignKey,
    Index,
    String,
    TypeDecorator,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from skarb.database import Base


class DecimalText(TypeDecorator[Decimal]):
    """An exact decimal. SQLite has no decimal type, so it is stored as text."""

    impl = String
    cache_ok = True

    def process_bind_param(self, value: Decimal | None, dialect: Dialect) -> str | None:
        return None if value is None else format(value, "f")

    def process_result_value(self, value: str | None, dialect: Dialect) -> Decimal | None:
        return None if value is None else Decimal(value)


class TaxKind(StrEnum):
    SINGLE = "single"
    LEVY = "levy"
    SOCIAL = "social"


class AccountType(StrEnum):
    ASSET = "asset"
    LIABILITY = "liability"
    INCOME = "income"
    EXPENSE = "expense"
    EQUITY = "equity"


class AccountPurpose(StrEnum):
    """Where an account belongs in the cash flow."""

    # Money to live on, including credit cards.
    EVERYDAY = "everyday"
    INVESTMENT = "investment"
    # Loans, and what people owe each other.
    DEBT = "debt"


class User(Base):
    """A login that owns a set of books."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(unique=True)
    # Until it is set, nobody can log in. See skarb.auth.
    password_hash: Mapped[str | None]
    # Taxes up to this day were paid outside Skarb. See skarb.taxes.
    taxes_settled_until: Mapped[dt.date | None]
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.current_timestamp())


class LoginSession(Base):
    """A signed-in browser. Holds only a hash of its token."""

    __tablename__ = "login_sessions"

    token_hash: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    expires_at: Mapped[dt.datetime]


class AccessToken(Base):
    """A key for a program that uses the books through MCP. Holds only its hash."""

    __tablename__ = "access_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str]
    token_hash: Mapped[str] = mapped_column(unique=True)
    # Without it the key only reads.
    can_draft: Mapped[bool] = mapped_column(default=False, server_default=false())
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.current_timestamp())


class Person(Base):
    """A household member who holds accounts or whom spending is for. Not a login."""

    __tablename__ = "people"
    __table_args__ = (UniqueConstraint("user_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str]


class Account(Base):
    """A place money sits in, or a category when the type is income or expense."""

    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint(
            "(type IN ('asset', 'liability')) = (currency IS NOT NULL)", name="currency_by_type"
        ),
        Index(None, "user_id", "type"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"))
    type: Mapped[AccountType] = mapped_column(
        Enum(
            AccountType,
            name="type",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda types: [t.value for t in types],
        )
    )
    name: Mapped[str]
    # Categories and equity have no currency of their own and accept any.
    currency: Mapped[str | None] = mapped_column(String(3))
    institution: Mapped[str | None]
    holder_id: Mapped[int | None] = mapped_column(ForeignKey("people.id"))
    is_business: Mapped[bool] = mapped_column(default=False)
    # Says nothing for categories and equity.
    purpose: Mapped[AccountPurpose] = mapped_column(
        Enum(
            AccountPurpose,
            native_enum=False,
            values_callable=lambda items: [i.value for i in items],
        ),
        default=AccountPurpose.EVERYDAY,
        server_default=AccountPurpose.EVERYDAY.value,
    )
    # A broker account: its value comes from skarb.investments.
    holds_securities: Mapped[bool] = mapped_column(default=False, server_default="0")
    # Marks the expense category that holds payments of this tax.
    tax_kind: Mapped[TaxKind | None] = mapped_column(
        Enum(TaxKind, native_enum=False, values_callable=lambda kinds: [k.value for k in kinds])
    )
    archived_at: Mapped[dt.datetime | None]


class LoanTerms(Base):
    """What a loan account needs for its payment calendar. See skarb.debts."""

    __tablename__ = "loan_terms"
    __table_args__ = (
        CheckConstraint("typeof(payment) = 'integer'", name="payment_is_integer"),
        CheckConstraint("payment_day BETWEEN 1 AND 28", name="payment_day_exists"),
    )

    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    # Monthly, with interest.
    payment: Mapped[int]
    payment_day: Mapped[int]
    # Percent a year, until the later rate starts.
    rate: Mapped[Decimal] = mapped_column(DecimalText)
    later_rate: Mapped[Decimal | None] = mapped_column(DecimalText)
    later_rate_from: Mapped[dt.date | None]
    # Insurance that the loan requires, or something like it. Repeats every year.
    yearly_cost: Mapped[int | None]
    yearly_cost_from: Mapped[dt.date | None]


class Counterparty(Base):
    """A client, shop or anyone else on the other side of a transaction."""

    __tablename__ = "counterparties"
    __table_args__ = (UniqueConstraint("user_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str]


class Tag(Base):
    __tablename__ = "tags"
    __table_args__ = (UniqueConstraint("user_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str]
    # Someone else pays these expenses back, so they can be left out of reports.
    is_reimbursed: Mapped[bool] = mapped_column(default=False, server_default=false())


class TransactionTag(Base):
    __tablename__ = "transaction_tags"

    transaction_id: Mapped[int] = mapped_column(
        ForeignKey("transactions.id", ondelete="CASCADE"), primary_key=True
    )
    tag_id: Mapped[int] = mapped_column(
        ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class Draft(Base):
    """An operation proposed by an assistant, waiting for the owner. See skarb.drafts."""

    __tablename__ = "drafts"
    __table_args__ = (UniqueConstraint("user_id", "external_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    # Name of the access key.
    author: Mapped[str]
    # The recorded transaction that this one would replace. Null for a new one.
    transaction_id: Mapped[int | None] = mapped_column(
        ForeignKey("transactions.id", ondelete="CASCADE"), unique=True
    )
    # JSON of skarb.operations.Operation.
    operation: Mapped[str]
    date: Mapped[dt.date]
    # A name that is not in the directory yet. It is added there on confirmation.
    counterparty: Mapped[str] = mapped_column(default="")
    external_id: Mapped[str | None]
    question: Mapped[str] = mapped_column(default="")
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.current_timestamp())


class Transaction(Base):
    """Create and change through skarb.ledger, which keeps postings balanced."""

    __tablename__ = "transactions"
    __table_args__ = (
        # Importing the same external record twice must fail.
        UniqueConstraint("user_id", "source", "external_id"),
        Index(None, "user_id", "date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    date: Mapped[dt.date]
    counterparty_id: Mapped[int | None] = mapped_column(ForeignKey("counterparties.id"), index=True)
    note: Mapped[str] = mapped_column(default="")
    source: Mapped[str] = mapped_column(default="manual")
    external_id: Mapped[str | None]
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.current_timestamp())

    postings: Mapped[list["Posting"]] = relationship(
        cascade="all, delete-orphan", order_by="Posting.id"
    )
    tags: Mapped[list[Tag]] = relationship(secondary="transaction_tags", order_by="Tag.name")


class Posting(Base):
    __tablename__ = "postings"
    __table_args__ = (
        # SQLite would otherwise store a float in an integer column.
        CheckConstraint("typeof(amount) = 'integer'", name="amount_is_integer"),
        CheckConstraint("typeof(base_amount) = 'integer'", name="base_amount_is_integer"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    transaction_id: Mapped[int] = mapped_column(
        ForeignKey("transactions.id", ondelete="CASCADE"), index=True
    )
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"), index=True)
    amount: Mapped[int]
    currency: Mapped[str] = mapped_column(String(3))
    # Value in UAH on the transaction date.
    base_amount: Mapped[int]
    # Who the spending was for.
    person_id: Mapped[int | None] = mapped_column(ForeignKey("people.id"), index=True)


class BalanceCheck(Base):
    """The real balance of an account at the end of a day. See skarb.balances."""

    __tablename__ = "balance_checks"
    __table_args__ = (
        UniqueConstraint("account_id", "date"),
        CheckConstraint("typeof(amount) = 'integer'", name="amount_is_integer"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    date: Mapped[dt.date]
    amount: Mapped[int]
    # Where the difference is counted. Without it, it is neither spending nor income.
    category_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"))
    # Transactions of the same day with a higher ID were entered after the check.
    last_transaction_id: Mapped[int]
    # Missing when the calculated balance was right.
    correction_id: Mapped[int | None] = mapped_column(ForeignKey("transactions.id"), unique=True)

    account: Mapped[Account] = relationship(foreign_keys=account_id)
    correction: Mapped[Transaction | None] = relationship()


class SecurityKind(StrEnum):
    FUND = "fund"
    BOND = "bond"


class SecurityEventKind(StrEnum):
    BUY = "buy"
    SELL = "sell"
    GIFT = "gift"
    DIVIDEND = "dividend"
    COUPON = "coupon"
    # Withheld by the broker.
    TAX = "tax"


class Security(Base):
    """A fund or bond that the user has traded. See skarb.investments."""

    __tablename__ = "securities"
    __table_args__ = (UniqueConstraint("user_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str]
    kind: Mapped[SecurityKind] = mapped_column(
        Enum(
            SecurityKind, native_enum=False, values_callable=lambda items: [i.value for i in items]
        )
    )
    currency: Mapped[str] = mapped_column(String(3))
    # Where prices come from, for example "inzhur:21" or "nbu:<ISIN>". See skarb.quotes.
    quote_code: Mapped[str | None]


class SecurityEvent(Base):
    """What happened at a broker. The full history is kept, since tax returns need it.

    Money put in and taken out is not here: those are transfers in the ledger. Create and change
    through skarb.trades.
    """

    __tablename__ = "security_events"
    __table_args__ = (
        UniqueConstraint("account_id", "external_id"),
        CheckConstraint("typeof(amount) = 'integer'", name="amount_is_integer"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    security_id: Mapped[int] = mapped_column(ForeignKey("securities.id"), index=True)
    time: Mapped[dt.datetime]
    kind: Mapped[SecurityEventKind] = mapped_column(
        Enum(
            SecurityEventKind,
            native_enum=False,
            values_callable=lambda items: [i.value for i in items],
        )
    )
    # Negative for a sale, zero when no securities move.
    quantity: Mapped[Decimal] = mapped_column(DecimalText)
    # Change of the cash at the broker, in minor units of the account currency.
    amount: Mapped[int]
    external_id: Mapped[str | None]

    security: Mapped[Security] = relationship()


class SecurityPrice(Base):
    """Value of one security at the end of a day. Shared by all users."""

    __tablename__ = "security_prices"

    quote_code: Mapped[str] = mapped_column(primary_key=True)
    date: Mapped[dt.date] = mapped_column(primary_key=True)
    price: Mapped[Decimal] = mapped_column(DecimalText)


class MarketValue(Base):
    """A public figure on a day, shared by all users. See skarb.market_sources.Series."""

    __tablename__ = "market_values"

    series: Mapped[str] = mapped_column(primary_key=True)
    date: Mapped[dt.date] = mapped_column(primary_key=True)
    value: Mapped[Decimal] = mapped_column(DecimalText)


class TaxRule(Base):
    """Rates for group 3 without VAT, from a date until the next row."""

    __tablename__ = "tax_rules"

    valid_from: Mapped[dt.date] = mapped_column(primary_key=True)
    minimum_wage: Mapped[Decimal] = mapped_column(DecimalText)
    single_rate: Mapped[Decimal] = mapped_column(DecimalText)
    levy_rate: Mapped[Decimal] = mapped_column(DecimalText)
    # Share of the minimum wage per month.
    social_rate: Mapped[Decimal] = mapped_column(DecimalText)
    # Yearly, in minimum wages.
    income_limit_wages: Mapped[int]
    # On interest from bank deposits: income tax and military levy together.
    interest_tax_rate: Mapped[Decimal] = mapped_column(DecimalText, server_default="0.23")
    # Checked against the law or the State Tax Service.
    verified: Mapped[bool]


class FxRate(Base):
    """Official NBU rate: UAH for one unit of the currency. Shared by all users."""

    __tablename__ = "fx_rates"

    currency: Mapped[str] = mapped_column(String(3), primary_key=True)
    date: Mapped[dt.date] = mapped_column(primary_key=True)
    rate: Mapped[Decimal] = mapped_column(DecimalText)
