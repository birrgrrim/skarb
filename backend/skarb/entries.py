"""Recording, changing and deleting everyday operations.

Unlike the bare ledger, this keeps balance checks true after every change.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from skarb import balances, ledger
from skarb.errors import DomainError
from skarb.models import BalanceCheck, Transaction
from skarb.operations import Operation, build_transaction


def record(
    session: Session,
    user_id: int,
    operation: Operation,
    *,
    source: str = "manual",
    external_id: str | None = None,
) -> Transaction:
    data = build_transaction(session, user_id, operation)
    transaction = ledger.create_transaction(
        session, user_id, data, source=source, external_id=external_id
    )
    balances.refresh_corrections(session, user_id, _accounts(transaction))
    return transaction


def get_changeable(session: Session, user_id: int, transaction_id: int) -> Transaction:
    transaction = ledger.get_transaction(session, user_id, transaction_id)
    if transaction.source == balances.CORRECTION_SOURCE:
        raise DomainError("This is a balance correction. Change the balance of the account instead")
    return transaction


def change(
    session: Session, user_id: int, transaction_id: int, operation: Operation
) -> Transaction:
    transaction = get_changeable(session, user_id, transaction_id)
    before = _accounts(transaction)
    data = build_transaction(session, user_id, operation)
    transaction = ledger.update_transaction(session, user_id, transaction_id, data)
    balances.refresh_corrections(session, user_id, before | _accounts(transaction))
    return transaction


def remove(session: Session, user_id: int, transaction_id: int) -> None:
    """Deleting a balance correction deletes the check behind it."""
    transaction = ledger.get_transaction(session, user_id, transaction_id)
    check = session.scalar(select(BalanceCheck).where(BalanceCheck.correction_id == transaction.id))
    if check is not None:
        balances.delete_check(session, user_id, check.account_id, check.date)
        return
    accounts = _accounts(transaction)
    ledger.delete_transaction(session, user_id, transaction_id)
    balances.refresh_corrections(session, user_id, accounts)


def _accounts(transaction: Transaction) -> set[int]:
    return {posting.account_id for posting in transaction.postings}
