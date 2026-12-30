import datetime as dt

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, Field

from skarb import drafts
from skarb.api.deps import ERROR_RESPONSES, REFRESH_QUOTES, SessionDep, UserId
from skarb.api.investments import InvestmentEvent, read_event
from skarb.api.transactions import PostingRead, TransactionRead, read_posting, read_transaction
from skarb.drafts import DraftOperation
from skarb.models import Transaction
from skarb.trades import Trade

router = APIRouter(prefix="/drafts", tags=["drafts"], responses=ERROR_RESPONSES)


class DraftRead(BaseModel):
    id: int
    author: str = Field(description="Name of the access key")
    date: dt.date
    counterparty_id: int | None
    counterparty: str = Field(description="A new name, not in the directory yet")
    note: str
    tag_ids: list[int]
    postings: list[PostingRead] = Field(description="What would be recorded")
    question: str = Field(description="What the assistant is not sure about")
    problem: str | None = Field(description="Why it cannot be recorded")
    replaces: TransactionRead | None = Field(
        description="What is recorded now, if this is a correction"
    )
    similar: list[TransactionRead] = Field(description="Recorded already, possibly the same")
    trade: Trade | None = Field(description="An operation with a security, instead of postings")
    similar_trades: list[InvestmentEvent]


class DraftSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ids: list[int] = Field(min_length=1, max_length=drafts.MAX_PENDING)


def _read(view: drafts.DraftView) -> DraftRead:
    draft, data = view.draft, view.data
    return DraftRead(
        id=draft.id,
        author=draft.author,
        date=draft.date,
        counterparty_id=data.counterparty_id if data else None,
        counterparty=draft.counterparty,
        note=data.note if data else "",
        tag_ids=list(data.tag_ids) if data else [],
        postings=[
            read_posting(p.account_id, p.amount, p.base_amount, p.person_id) for p in data.postings
        ]
        if data
        else [],
        question=draft.question,
        problem=view.problem,
        replaces=read_transaction(view.current) if view.current else None,
        similar=[read_transaction(row) for row in view.similar],
        trade=view.trade,
        similar_trades=[read_event(row) for row in view.similar_trades],
    )


@router.get("")
def list_drafts(session: SessionDep, user_id: UserId) -> list[DraftRead]:
    return [_read(view) for view in drafts.list_drafts(session, user_id)]


@router.post("/confirm", status_code=status.HTTP_204_NO_CONTENT, dependencies=REFRESH_QUOTES)
def confirm_drafts(session: SessionDep, user_id: UserId, body: DraftSelection) -> None:
    """Record several drafts as proposed: all of them or none."""
    drafts.confirm_all(session, user_id, body.ids)


@router.post("/{draft_id}/confirm", dependencies=REFRESH_QUOTES)
def confirm_draft(
    session: SessionDep, user_id: UserId, draft_id: int, body: DraftOperation
) -> TransactionRead | InvestmentEvent:
    """Record a draft the way the owner edited it."""
    result = drafts.confirm(session, user_id, draft_id, body)
    return read_transaction(result) if isinstance(result, Transaction) else read_event(result)


@router.delete("/{draft_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_draft(session: SessionDep, user_id: UserId, draft_id: int) -> None:
    drafts.delete(session, user_id, draft_id)
