import datetime as dt

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from skarb.api.deps import ERROR_RESPONSES
from skarb.backup import backup_status

router = APIRouter(prefix="/backups", tags=["backups"], responses=ERROR_RESPONSES)


class Backups(BaseModel):
    last: dt.datetime | None
    last_offsite: dt.datetime | None = Field(description="The newest copy that left the machine")
    offsite_expected: bool
    stale: bool = Field(description="Something is older than 48 hours, or missing")


@router.get("")
def get_backups(request: Request) -> Backups:
    status = backup_status(request.app.state.settings)
    return Backups(
        last=status.last,
        last_offsite=status.last_offsite,
        offsite_expected=status.offsite_expected,
        stale=status.is_stale(dt.datetime.now(dt.UTC)),
    )
