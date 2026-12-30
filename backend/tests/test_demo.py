import datetime as dt
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from skarb import net_worth, taxes
from skarb.accounts import list_accounts
from skarb.categories import Language
from skarb.config import Settings
from skarb.demo import create_demo, demo_settings, fill, start_of_books
from skarb.drafts import list_drafts
from skarb.models import AccountType, FxRate, Posting, Transaction
from skarb.users import ensure_owner


def add_rates(session: Session, today: dt.date, rate: str) -> None:
    day = start_of_books(today) - dt.timedelta(days=10)
    while day <= today:
        session.add(FxRate(currency="USD", date=day, rate=Decimal(rate)))
        day += dt.timedelta(days=1)
    session.flush()


@pytest.mark.parametrize(
    ("language", "date", "rate"),
    [("en", "2026-12-30", "43.5"), ("uk", "2026-09-01", "40"), ("en", "2026-11-17", "49")],
)
def test_a_believable_household(
    session: Session, monkeypatch: pytest.MonkeyPatch, language: Language, date: str, rate: str
) -> None:
    today = dt.date.fromisoformat(date)
    for module in ("rates", "debts", "net_worth", "trades", "investments"):
        monkeypatch.setattr(f"skarb.{module}.today", lambda: today)
    add_rates(session, today, rate)

    fill(session, language, today)

    user = ensure_owner(session)
    kinds = {a.id: (a.type, a.name) for a in list_accounts(session, user, include_archived=False)}
    running: defaultdict[int, int] = defaultdict(int)
    rows = session.execute(
        select(Transaction.date, Posting.account_id, Posting.amount)
        .join(Posting, Posting.transaction_id == Transaction.id)
        .order_by(Transaction.date, Transaction.id)
    )
    for day, account, amount in rows:
        assert day <= today
        running[account] += amount
        if account in kinds and kinds[account][0] is AccountType.ASSET:
            assert running[account] >= 0, f"{kinds[account][1]} is overdrawn on {day}"

    # Only what is not due yet is still unpaid.
    for quarter in taxes.year_report(session, user, today.year, today).quarters:
        for due in quarter.dues:
            assert due.remaining == 0 or due.deadline >= today

    worth = net_worth.report(session, user, today.replace(day=1), today)
    assert worth is not None
    assert worth.closing > 0
    drafts = list_drafts(session, user)
    assert len(drafts) == 4
    assert not any(draft.problem for draft in drafts)


def test_never_touches_other_books(settings: Settings, tmp_path: Path) -> None:
    settings.data_dir.mkdir()
    precious = settings.data_dir / "skarb.db"
    precious.write_text("real")
    with pytest.raises(ValueError, match="not a demo"):
        create_demo(settings, "en", dt.date(2026, 12, 30))
    assert precious.read_text() == "real"


def test_ignores_the_configured_directory(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("SKARB_DATA_DIR", str(tmp_path))
    assert demo_settings("en").data_dir.parts[-2:] == ("demo-data", "en")
