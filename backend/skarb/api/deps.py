"""Shared request dependencies."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import BackgroundTasks, Cookie, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from skarb import auth
from skarb.rates import today

SESSION_COOKIE = "skarb_session"


class ErrorMessage(BaseModel):
    detail: str


ERROR_RESPONSES: dict[int | str, dict[str, object]] = {
    400: {"model": ErrorMessage, "description": "The request breaks a rule"},
    401: {"model": ErrorMessage, "description": "Not logged in"},
    404: {"model": ErrorMessage, "description": "Not found"},
}


def get_session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine) as session, session.begin():
        yield session


# With "function" scope the commit happens before the response is sent, so a client never
# sees success for a failed commit, and its next request sees the change.
SessionDep = Annotated[Session, Depends(get_session, scope="function")]


def get_user_id(
    session: SessionDep,
    token: Annotated[str | None, Cookie(alias=SESSION_COOKIE, include_in_schema=False)] = None,
) -> int:
    user_id = auth.find_user_id(session, token) if token else None
    if user_id is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Log in first")
    return user_id


UserId = Annotated[int, Depends(get_user_id)]


def _refresh_quotes(request: Request, background: BackgroundTasks) -> None:
    """After the response, get the prices of what may be a new security."""
    if sync := request.app.state.quote_sync:
        background.add_task(sync.run, today())


REFRESH_QUOTES = [Depends(_refresh_quotes)]

REIMBURSED = "Include expenses that someone else pays back"
