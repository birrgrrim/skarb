import datetime as dt

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, Field

from skarb import auth
from skarb.api.deps import ERROR_RESPONSES, SessionDep, UserId

router = APIRouter(prefix="/access-tokens", tags=["access tokens"], responses=ERROR_RESPONSES)


class AccessTokenCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)


class AccessTokenRead(BaseModel):
    id: int
    name: str
    created: dt.date


class AccessTokenCreated(AccessTokenRead):
    key: str = Field(description="Shown only once")


@router.get("")
def list_access_tokens(session: SessionDep, user_id: UserId) -> list[AccessTokenRead]:
    return [
        AccessTokenRead(id=row.id, name=row.name, created=row.created_at.date())
        for row in auth.list_access_tokens(session, user_id)
    ]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_access_token(
    session: SessionDep, user_id: UserId, body: AccessTokenCreate
) -> AccessTokenCreated:
    row, key = auth.create_access_token(session, user_id, body.name)
    return AccessTokenCreated(id=row.id, name=row.name, created=row.created_at.date(), key=key)


@router.delete("/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_access_token(session: SessionDep, user_id: UserId, token_id: int) -> None:
    auth.revoke_access_token(session, user_id, token_id)
