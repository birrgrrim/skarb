"""Operations proposed by an assistant. They count nowhere until the owner confirms them."""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Annotated

from pydantic import Field, TypeAdapter, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from skarb import entries, ledger, trades
from skarb.accounts import MONEY_ACCOUNT_TYPES
from skarb.balances import CORRECTION_SOURCE
from skarb.directory import list_entries, save_entry
from skarb.errors import DomainError, NotFoundError
from skarb.ledger import TransactionData
from skarb.models import Account, Counterparty, Draft, Posting, SecurityEvent, Transaction
from skarb.operations import Expense, Income, Operation, Transfer, build_transaction
from skarb.trades import Trade

SOURCE = "assistant"
MAX_PENDING = 1000
# A bank can post a payment a few days after it was made.
SIMILAR_WITHIN = dt.timedelta(days=3)

type DraftOperation = Annotated[Expense | Income | Transfer | Trade, Field(discriminator="kind")]

_operation: TypeAdapter[DraftOperation] = TypeAdapter(DraftOperation)


@dataclass(frozen=True)
class Proposal:
    operation: DraftOperation
    counterparty: str = ""
    external_id: str = ""
    question: str = ""
    # A recorded transaction to replace.
    transaction_id: int | None = None


@dataclass(frozen=True)
class DraftView:
    draft: Draft
    # An operation has either data or a trade. If it can no longer be recorded, the problem says
    # why, and there is no data.
    data: TransactionData | None
    problem: str | None
    similar: list[Transaction]
    # What is recorded now, if the draft would replace it.
    current: Transaction | None = None
    trade: Trade | None = None
    similar_trades: list[SecurityEvent] = field(default_factory=list)


def propose(session: Session, user_id: int, author: str, proposal: Proposal) -> Draft | None:
    """Returns None if a record with this external ID is already recorded or proposed."""
    operation = proposal.operation
    if isinstance(operation, Trade):
        if proposal.transaction_id is not None or proposal.counterparty.strip():
            raise DomainError(
                "An operation with securities has no counterparty and cannot correct another one"
            )
        operation = operation.model_copy(
            update={"security": trades.security_name(operation.security)}
        )
    elif proposal.transaction_id is not None:
        if proposal.external_id:
            raise DomainError("A recorded transaction keeps its external ID")
        operation = _keep_unmentioned(session, user_id, proposal.transaction_id, operation)
    # The same ID may mean different things in different banks.
    external_id = (
        f"{_account_id(operation)}:{proposal.external_id}" if proposal.external_id else None
    )
    if external_id and _is_known(session, user_id, external_id):
        return None
    pending = select(func.count()).select_from(Draft).where(Draft.user_id == user_id)
    if (session.scalar(pending) or 0) >= MAX_PENDING:
        raise DomainError(f"There are already {MAX_PENDING} drafts. Confirm or delete some first")

    name = " ".join(proposal.counterparty.split())
    if name and not isinstance(operation, Trade):
        known = _find_counterparty(session, user_id, name)
        operation = operation.model_copy(update={"counterparty_id": known.id if known else None})
        if known:
            name = ""
    _check(session, user_id, operation)
    draft = Draft(
        user_id=user_id,
        author=author,
        transaction_id=proposal.transaction_id,
        operation=_operation.dump_json(operation).decode(),
        date=operation.date,
        counterparty=name,
        external_id=external_id,
        question=proposal.question.strip(),
    )
    session.add(draft)
    session.flush()
    return draft


def list_drafts(session: Session, user_id: int) -> list[DraftView]:
    query = select(Draft).where(Draft.user_id == user_id).order_by(Draft.date.desc(), Draft.id)
    return [view(session, draft) for draft in session.scalars(query)]


def view(session: Session, draft: Draft) -> DraftView:
    current = session.get(Transaction, draft.transaction_id) if draft.transaction_id else None
    trade = None
    try:
        operation = _stored_operation(draft)
        if isinstance(operation, Trade):
            trade = operation
        data = _check(session, draft.user_id, operation)
    except DomainError as error:
        return DraftView(draft, None, str(error), [], current, trade)
    if trade or not data:
        assert trade  # noqa: S101
        found = trades.find_similar(session, draft.user_id, trade)
        return DraftView(draft, None, None, [], trade=trade, similar_trades=found)
    similar = [] if current else _find_similar(session, draft.user_id, data)
    return DraftView(draft, data, None, similar, current)


def confirm(
    session: Session, user_id: int, draft_id: int, operation: DraftOperation | None = None
) -> Transaction | SecurityEvent:
    """Record a draft, as proposed or as edited by the owner."""
    draft = _get(session, user_id, draft_id)
    result: Transaction | SecurityEvent
    if operation is None:
        operation = _stored_operation(draft)
        if draft.counterparty and not isinstance(operation, Trade):
            # Another draft may have created it in the meantime.
            shop = _find_counterparty(session, user_id, draft.counterparty) or save_entry(
                session, Counterparty, user_id, draft.counterparty
            )
            operation = operation.model_copy(update={"counterparty_id": shop.id})
    if isinstance(operation, Trade):
        if draft.transaction_id is not None:
            raise DomainError("An operation with securities cannot replace a transaction")
        result = trades.record(session, user_id, operation, external_id=draft.external_id)
    elif draft.transaction_id is not None:
        result = entries.change(session, user_id, draft.transaction_id, operation)
    else:
        result = entries.record(
            session, user_id, operation, source=SOURCE, external_id=draft.external_id
        )
    session.delete(draft)
    session.flush()
    return result


def confirm_all(session: Session, user_id: int, draft_ids: Sequence[int]) -> None:
    dates = {draft_id: _get(session, user_id, draft_id).date for draft_id in draft_ids}
    # Oldest first: what is sold has to be bought before.
    for draft_id in sorted(dates, key=lambda draft_id: (dates[draft_id], draft_id)):
        try:
            confirm(session, user_id, draft_id)
        except NotFoundError:
            raise
        except DomainError as error:
            raise DomainError(
                f"Nothing was recorded. Draft of {dates[draft_id]}: {error}"
            ) from error


def delete(session: Session, user_id: int, draft_id: int) -> None:
    session.delete(_get(session, user_id, draft_id))
    session.flush()


def _keep_unmentioned(
    session: Session, user_id: int, transaction_id: int, operation: Operation
) -> Operation:
    """A correction of the amount must not silently drop the shop, the note or the tags."""
    transaction = entries.get_changeable(session, user_id, transaction_id)
    pending = select(Draft.id).where(Draft.transaction_id == transaction_id)
    if (draft_id := session.scalar(pending)) is not None:
        raise DomainError(f"Draft {draft_id} already changes this transaction. Withdraw it first")
    recorded = {
        "counterparty_id": transaction.counterparty_id,
        "note": transaction.note,
        "tag_ids": [tag.id for tag in transaction.tags],
    }
    missing = {k: v for k, v in recorded.items() if k not in operation.model_fields_set}
    return operation.model_copy(update=missing)


def _get(session: Session, user_id: int, draft_id: int) -> Draft:
    draft = session.get(Draft, draft_id)
    if draft is None or draft.user_id != user_id:
        raise NotFoundError(f"Draft {draft_id} does not exist")
    return draft


def _stored_operation(draft: Draft) -> DraftOperation:
    try:
        return _operation.validate_json(draft.operation)
    except ValidationError as error:
        raise DomainError("This draft was made by another version of Skarb") from error


def _check(session: Session, user_id: int, operation: DraftOperation) -> TransactionData | None:
    if isinstance(operation, Trade):
        trades.validate(session, user_id, operation)
        return None
    data = build_transaction(session, user_id, operation)
    ledger.validate(session, user_id, data)
    return data


def _account_id(operation: DraftOperation) -> int:
    if isinstance(operation, Transfer):
        return operation.from_account_id
    return operation.account_id


def _is_known(session: Session, user_id: int, external_id: str) -> bool:
    recorded = select(Transaction.id).where(
        Transaction.user_id == user_id,
        Transaction.source == SOURCE,
        Transaction.external_id == external_id,
    )
    traded = select(SecurityEvent.id).where(
        SecurityEvent.user_id == user_id, SecurityEvent.external_id == external_id
    )
    proposed = select(Draft.id).where(Draft.user_id == user_id, Draft.external_id == external_id)
    return any(session.scalar(query) is not None for query in (recorded, traded, proposed))


def _find_counterparty(session: Session, user_id: int, name: str) -> Counterparty | None:
    rows = list_entries(session, Counterparty, user_id)
    return next((row for row in rows if row.name.casefold() == name.casefold()), None)


def _find_similar(session: Session, user_id: int, data: TransactionData) -> list[Transaction]:
    """Recorded transactions that moved the same amount on the same account at about that time."""
    found: dict[int, Transaction] = {}
    for posting in data.postings:
        query = (
            select(Transaction)
            .join(Posting, Posting.transaction_id == Transaction.id)
            .join(Account, Account.id == Posting.account_id)
            .where(
                Transaction.user_id == user_id,
                Transaction.source != CORRECTION_SOURCE,
                Transaction.date.between(data.date - SIMILAR_WITHIN, data.date + SIMILAR_WITHIN),
                Posting.account_id == posting.account_id,
                Posting.amount == posting.amount.minor,
                Account.type.in_(MONEY_ACCOUNT_TYPES),
            )
        )
        found |= {row.id: row for row in session.scalars(query)}
    return sorted(found.values(), key=lambda row: (abs(row.date - data.date), row.id))
