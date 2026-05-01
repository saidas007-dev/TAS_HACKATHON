from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
import calendar


@dataclass(frozen=True)
class Month:
    year: int
    month: int

    @classmethod
    def parse(cls, value: str) -> "Month":
        try:
            dt = datetime.strptime(value, "%Y-%m")
            return cls(year=dt.year, month=dt.month)
        except ValueError as exc:
            raise ValueError("Invalid YYYY-MM") from exc

    def __str__(self) -> str:
        return f"{self.year:04d}-{self.month:02d}"

    def first_day(self) -> date:
        return date(self.year, self.month, 1)

    def last_day(self) -> date:
        last = calendar.monthrange(self.year, self.month)[1]
        return date(self.year, self.month, last)

    def next(self) -> "Month":
        if self.month == 12:
            return Month(year=self.year + 1, month=1)
        return Month(year=self.year, month=self.month + 1)


def iter_months(start: Month, end: Month) -> list[Month]:
    months: list[Month] = []
    cur = start
    while (cur.year, cur.month) <= (end.year, end.month):
        months.append(cur)
        cur = cur.next()
    return months


def parse_yyyy_mm_dd(value: str) -> date:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError("Invalid YYYY-MM-DD") from exc


def parse_iso_datetime_to_date(value: str) -> date:
    # Central API uses ISO timestamps with a trailing 'Z'
    normalized = value.replace("Z", "+00:00")
    return datetime.fromisoformat(normalized).date()


def date_range_days(start: date, end_exclusive: date) -> int:
    return (end_exclusive - start).days


def add_days(d: date, days: int) -> date:
    return d + timedelta(days=days)
