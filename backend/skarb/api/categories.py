from typing import Annotated, Literal

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict

from skarb import categories
from skarb.api.deps import ERROR_RESPONSES, SessionDep, UserId
from skarb.models import Account, AccountType

router = APIRouter(prefix="/categories", tags=["categories"], responses=ERROR_RESPONSES)

type CategoryType = Literal["income", "expense"]


class CategoryDefaults(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language: Literal["en", "uk"]


class CategoryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: CategoryType
    name: str
    parent_id: int | None = None


class CategoryUpdate(BaseModel):
    """Only the fields that are present are changed. A null parent means the top level."""

    model_config = ConfigDict(extra="forbid")

    name: str = ""
    parent_id: int | None = None


class CategoryMerge(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_id: int


class CategoryRead(BaseModel):
    id: int
    type: AccountType
    name: str
    parent_id: int | None
    archived: bool


def _read(category: Account) -> CategoryRead:
    return CategoryRead(
        id=category.id,
        type=category.type,
        name=category.name,
        parent_id=category.parent_id,
        archived=category.archived_at is not None,
    )


@router.get("")
def list_categories(
    session: SessionDep, user_id: UserId, include_archived: Annotated[bool, Query()] = False
) -> list[CategoryRead]:
    rows = categories.list_categories(session, user_id, include_archived=include_archived)
    return [_read(row) for row in rows]


@router.post("/defaults", status_code=status.HTTP_201_CREATED)
def create_default_categories(
    session: SessionDep, user_id: UserId, body: CategoryDefaults
) -> list[CategoryRead]:
    categories.create_default_categories(session, user_id, body.language)
    return [_read(row) for row in categories.list_categories(session, user_id)]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_category(session: SessionDep, user_id: UserId, body: CategoryCreate) -> CategoryRead:
    kind = AccountType(body.type)
    return _read(categories.create_category(session, user_id, kind, body.name, body.parent_id))


@router.patch("/{category_id}")
def update_category(
    session: SessionDep, user_id: UserId, category_id: int, body: CategoryUpdate
) -> CategoryRead:
    category = categories.get_category(session, user_id, category_id)
    if "parent_id" in body.model_fields_set:
        category = categories.move_category(session, user_id, category_id, body.parent_id)
    if "name" in body.model_fields_set:
        category = categories.rename_category(session, user_id, category_id, body.name)
    return _read(category)


@router.post("/{category_id}/merge")
def merge_category(
    session: SessionDep, user_id: UserId, category_id: int, body: CategoryMerge
) -> CategoryRead:
    """Move all history to the target category and delete this one."""
    return _read(categories.merge_category(session, user_id, category_id, body.target_id))


@router.post("/{category_id}/archive")
def archive_category(session: SessionDep, user_id: UserId, category_id: int) -> CategoryRead:
    return _read(categories.archive_category(session, user_id, category_id))


@router.post("/{category_id}/restore")
def restore_category(session: SessionDep, user_id: UserId, category_id: int) -> CategoryRead:
    return _read(categories.restore_category(session, user_id, category_id))
