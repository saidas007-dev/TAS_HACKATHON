from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, datetime, timedelta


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
            return Month(self.year + 1, 1)
        return Month(self.year, self.month + 1)


def iter_months(start: Month, end: Month) -> list[Month]:
    out: list[Month] = []
    cur = start
    while (cur.year, cur.month) <= (end.year, end.month):
        out.append(cur)
        cur = cur.next()
    return out


def parse_yyyy_mm_dd(value: str) -> date:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError("Invalid YYYY-MM-DD") from exc


def parse_iso_datetime_to_date(value: str) -> date:
    normalized = value.replace("Z", "+00:00")
    return datetime.fromisoformat(normalized).date()


def each_day(start: date, end_inclusive: date) -> list[date]:
    days = (end_inclusive - start).days
    return [start + timedelta(days=i) for i in range(days + 1)]


def shift_year(d: date, years_back: int) -> date:
    target_year = d.year - years_back
    try:
        return d.replace(year=target_year)
    except ValueError:
        # Handle Feb 29 by pinning to Feb 28
        return d.replace(year=target_year, day=28)
