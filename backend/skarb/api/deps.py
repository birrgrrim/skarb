"""Shared request dependencies."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session


class ErrorMessage(BaseModel):
    detail: str


ERROR_RESPONSES: dict[int | str, dict[str, object]] = {
    400: {"model": ErrorMessage, "description": "The request breaks a rule"},
    404: {"model": ErrorMessage, "description": "Not found"},
}


def get_session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine) as session, session.begin():
        yield session


def get_user_id(request: Request) -> int:
    user_id: int = request.app.state.owner_id
    return user_id


# With "function" scope the commit happens before the response is sent, so a client never
# sees success for a failed commit, and its next request sees the change.
SessionDep = Annotated[Session, Depends(get_session, scope="function")]
UserId = Annotated[int, Depends(get_user_id)]
