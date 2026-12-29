"""The same four endpoints for each simple named list."""

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict

from skarb import directory
from skarb.api.deps import ERROR_RESPONSES, SessionDep, UserId
from skarb.models import Counterparty, Person, Tag


class EntryWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str


class EntryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


def _router[T: (Person, Counterparty, Tag)](
    model: type[T], singular: str, plural: str
) -> APIRouter:
    router = APIRouter(prefix=f"/{plural}", tags=[plural], responses=ERROR_RESPONSES)

    @router.get("", name=f"list_{plural}")
    def list_entries(session: SessionDep, user_id: UserId) -> list[EntryRead]:
        rows = directory.list_entries(session, model, user_id)
        return [EntryRead.model_validate(row) for row in rows]

    @router.post("", name=f"create_{singular}", status_code=status.HTTP_201_CREATED)
    def create_entry(session: SessionDep, user_id: UserId, body: EntryWrite) -> EntryRead:
        return EntryRead.model_validate(directory.save_entry(session, model, user_id, body.name))

    @router.put("/{entry_id}", name=f"rename_{singular}")
    def rename_entry(
        session: SessionDep, user_id: UserId, entry_id: int, body: EntryWrite
    ) -> EntryRead:
        entry = directory.save_entry(session, model, user_id, body.name, entry_id)
        return EntryRead.model_validate(entry)

    @router.delete("/{entry_id}", name=f"delete_{singular}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_entry(session: SessionDep, user_id: UserId, entry_id: int) -> None:
        directory.delete_entry(session, model, user_id, entry_id)

    return router


people_router = _router(Person, "person", "people")
counterparties_router = _router(Counterparty, "counterparty", "counterparties")
tags_router = _router(Tag, "tag", "tags")
