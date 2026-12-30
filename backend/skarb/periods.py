"""Months, as the reports count them."""

import datetime as dt


def shift_month(date: dt.date, by: int) -> dt.date:
    """The same day of another month. The day must exist in it."""
    index = date.year * 12 + date.month - 1 + by
    return date.replace(year=index // 12, month=index % 12 + 1)


def last_months(last: dt.date, count: int) -> list[dt.date]:
    """First days of the months up to the one with `last`."""
    first = last.replace(day=1)
    return [shift_month(first, by) for by in range(1 - count, 1)]
