"""XNYS calendar for supported US equities; demo observations retain a daily clock."""

from datetime import datetime, timedelta, timezone
from functools import lru_cache

import exchange_calendars as xcals


@lru_cache(maxsize=16)
def calendar(year):
    return xcals.get_calendar("XNYS", start=f"{year - 2}-01-01", end=f"{year + 1}-12-31")


def bounds(day):
    cal = calendar(int(day[:4]))
    if not cal.is_session(day):
        return None
    return int(cal.session_open(day).timestamp()), int(cal.session_close(day).timestamp())


def completed_session(at):
    day = datetime.fromtimestamp(at, timezone.utc).date()
    for offset in range(15):
        label = (day - timedelta(days=offset)).isoformat()
        limits = bounds(label)
        if limits and limits[1] <= at:
            return label
    return None


def session_days(first, last):
    cal = xcals.get_calendar("XNYS", start=first, end=last)
    return [d.date().isoformat() for d in cal.sessions_in_range(first, last)]
