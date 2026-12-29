"""Reading broker statements."""

import datetime as dt
import hashlib
import re
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from io import BytesIO
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from skarb.errors import DomainError
from skarb.models import SecurityEventKind as Kind
from skarb.models import SecurityKind

INZHUR_HEADER = ("Дата", "Тип операції", "Вид цінного паперу", "Дебет", "Кредит")
# IDs in the charts of Inzhur. The offer page of a fund has it as "assetId".
INZHUR_FUNDS = {"Inzhur Energy": 13, "Inzhur REIT": 21, "Inzhur MilTech": 48}
INZHUR_OPERATIONS = {
    "Поповнення брокерського рахунку": Kind.DEPOSIT,
    "Нарахування дивідендів": Kind.DIVIDEND,
    "Виплата дивідендів": Kind.PAYOUT,
    "Нарахування купону": Kind.COUPON,
    "Сплата податку": Kind.TAX,
}
INZHUR_TRADES = {"Купівля": Kind.BUY, "Продаж": Kind.SELL, "Подарунок": Kind.GIFT}
TRADE = re.compile(r"(\w+) ([\d\s]+) (?:сертифікат|облігаці)\w*")
BOND = re.compile(r"ОВДП (UA\d{10})")


@dataclass(frozen=True)
class StatementSecurity:
    name: str
    kind: SecurityKind
    quote_code: str | None


@dataclass(frozen=True)
class StatementEvent:
    time: dt.datetime
    kind: Kind
    security: StatementSecurity | None
    quantity: Decimal
    # Change of the cash, in UAH.
    amount: Decimal
    external_id: str


def read_inzhur(content: bytes) -> list[StatementEvent]:
    """The account statement in XLSX. A row that is not understood fails the whole file."""
    try:
        sheet = load_workbook(BytesIO(content), read_only=True, data_only=True).worksheets[0]
        rows = [tuple(row[:5]) for row in sheet.iter_rows(values_only=True) if any(row)]
    except (BadZipFile, InvalidFileException, KeyError, IndexError, ValueError) as error:
        raise DomainError("This is not an XLSX file") from error
    if not rows or rows[0] != INZHUR_HEADER:
        raise DomainError("This is not an Inzhur account statement")

    seen: Counter[str] = Counter()
    events = []
    for number, (time, operation, name, money_in, money_out) in enumerate(rows[1:], start=2):
        if not isinstance(time, dt.datetime) or not isinstance(operation, str):
            raise DomainError(f"Row {number} of the statement is not understood")
        kind, quantity = _operation(operation, number)
        amount = _amount(money_in) - _amount(money_out)
        has_security = kind is not Kind.DEPOSIT
        key = f"{time.isoformat()}|{operation}|{name}|{amount}"
        # Two equal rows in one file are two operations.
        seen[key] += 1
        events.append(
            StatementEvent(
                time=time,
                kind=kind,
                security=_security(str(name)) if has_security else None,
                quantity=quantity,
                amount=amount,
                external_id=hashlib.sha256(f"{key}|{seen[key]}".encode()).hexdigest()[:32],
            )
        )
    return events


def _operation(text: str, row: int) -> tuple[Kind, Decimal]:
    text = " ".join(text.split())
    if text in INZHUR_OPERATIONS:
        return INZHUR_OPERATIONS[text], Decimal()
    if (match := TRADE.fullmatch(text)) and match[1] in INZHUR_TRADES:
        kind = INZHUR_TRADES[match[1]]
        quantity = Decimal(match[2].replace(" ", ""))
        return kind, -quantity if kind is Kind.SELL else quantity
    raise DomainError(f"Row {row} of the statement has an unknown operation: {text}")


def _security(name: str) -> StatementSecurity:
    if match := BOND.fullmatch(name):
        return StatementSecurity(name, SecurityKind.BOND, f"nbu:{match[1]}")
    fund = INZHUR_FUNDS.get(name)
    return StatementSecurity(name, SecurityKind.FUND, f"inzhur:{fund}" if fund else None)


def _amount(value: object) -> Decimal:
    # The file stores numbers as floats. Their shortest form is what the statement shows.
    return Decimal(str(value or 0)).quantize(Decimal("0.01"))
