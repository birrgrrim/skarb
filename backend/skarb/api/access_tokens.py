import datetime as dt

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, Field

from skarb import auth
from skarb.api.deps import ERROR_RESPONSES, SessionDep, UserId
from skarb.models import AccessToken

router = APIRouter(prefix="/access-tokens", tags=["access tokens"], responses=ERROR_RESPONSES)


class AccessTokenCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    can_draft: bool = Field(False, description="May propose operations, not only read")


class AccessTokenRights(BaseModel):
    model_config = ConfigDict(extra="forbid")

    can_draft: bool


class AccessTokenRead(BaseModel):
    id: int
    name: str
    created: dt.date
    can_draft: bool


class AccessTokenCreated(AccessTokenRead):
    key: str = Field(description="Shown only once")


def _read(row: AccessToken) -> AccessTokenRead:
    return AccessTokenRead(
        id=row.id, name=row.name, created=row.created_at.date(), can_draft=row.can_draft
    )


@router.get("")
def list_access_tokens(session: SessionDep, user_id: UserId) -> list[AccessTokenRead]:
    return [_read(row) for row in auth.list_access_tokens(session, user_id)]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_access_token(
    session: SessionDep, user_id: UserId, body: AccessTokenCreate
) -> AccessTokenCreated:
    row, key = auth.create_access_token(session, user_id, body.name, can_draft=body.can_draft)
    return AccessTokenCreated(**_read(row).model_dump(), key=key)


@router.put("/{token_id}/rights")
def set_access_token_rights(
    session: SessionDep, user_id: UserId, token_id: int, body: AccessTokenRights
) -> AccessTokenRead:
    return _read(auth.allow_drafts(session, user_id, token_id, body.can_draft))


@router.delete("/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_access_token(session: SessionDep, user_id: UserId, token_id: int) -> None:
    auth.revoke_access_token(session, user_id, token_id)
