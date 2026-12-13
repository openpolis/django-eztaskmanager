"""Calendar arithmetic for periodic tasks.

A periodic task runs at ``anchor + k * rate * period``, for k = 0, 1, 2, ...,
where ``anchor`` is the task's initial scheduling.

- ``minute`` and ``hour`` periods are counted in absolute time: "every 2 hours"
  is always 7200 seconds, across daylight saving time changes too.
- ``day``, ``week`` and ``month`` periods are counted on the wall clock of the
  given time zone (Django's ``TIME_ZONE``): a daily task at 07:15 runs at 07:15
  local time in winter and in summer.
- ``month`` keeps the day of the anchor, clamped to the last day of shorter
  months: a task anchored on the 31st runs on Feb 28 (or 29), Apr 30, ...,
  and on the 31st again when the month has one.

The next occurrence is always computed from the anchor, never from the time a
run happened, so the schedule does not drift.
"""
import calendar
import datetime
import math
from typing import Optional
from zoneinfo import ZoneInfo

UTC = datetime.timezone.utc

MINUTE = "minute"
HOUR = "hour"
DAY = "day"
WEEK = "week"
MONTH = "month"

PERIODS = (MINUTE, HOUR, DAY, WEEK, MONTH)

# key under which the recurrence is stored in the RQ job's meta
META_KEY = "eztaskmanager_recurrence"


def _localize(naive: datetime.datetime, tz: datetime.tzinfo) -> datetime.datetime:
    """Attach ``tz`` to a wall-clock time and return it in UTC.

    A time in the gap of a DST change (02:30 on the spring day in Europe/Rome)
    is moved forward by the gap; an ambiguous time (02:30 on the autumn day)
    takes its first occurrence.
    """
    aware = naive.replace(tzinfo=tz, fold=0)
    return aware.astimezone(UTC)


def _add_months(naive: datetime.datetime, months: int, day: int) -> datetime.datetime:
    """Add months to a wall-clock time, with ``day`` clamped to the month length."""
    month_index = naive.month - 1 + months
    year = naive.year + month_index // 12
    month = month_index % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    return naive.replace(year=year, month=month, day=min(day, last_day))


def next_occurrence(
    anchor: datetime.datetime,
    period: str,
    rate: int,
    after: datetime.datetime,
    tz: Optional[datetime.tzinfo] = None,
) -> datetime.datetime:
    """Return the first occurrence of the series strictly after ``after``, in UTC.

    Args:
        anchor: aware datetime of the first occurrence (the task's scheduling).
        period: one of ``minute``, ``hour``, ``day``, ``week``, ``month``.
        rate: how many periods between two occurrences (>= 1).
        after: aware datetime; the result is strictly later.
        tz: time zone of the wall clock for day, week and month periods.
            Defaults to UTC.
    """
    if period not in PERIODS:
        raise ValueError(f"Unknown repetition period: {period!r}")
    if not rate or rate < 1:
        raise ValueError(f"Repetition rate must be a positive integer, got {rate!r}")
    if anchor.tzinfo is None or after.tzinfo is None:
        raise ValueError("anchor and after must be aware datetimes")
    tz = tz or UTC

    if anchor > after:
        return anchor.astimezone(UTC)

    if period in (MINUTE, HOUR):
        step = datetime.timedelta(seconds=rate * (60 if period == MINUTE else 3600))
        k = math.floor((after - anchor) / step) + 1
        return (anchor + k * step).astimezone(UTC)

    local_anchor = anchor.astimezone(tz).replace(tzinfo=None)
    local_after = after.astimezone(tz).replace(tzinfo=None)

    if period in (DAY, WEEK):
        step_days = rate * (1 if period == DAY else 7)
        # start one step before the estimate, then walk forward
        k = max(0, (local_after.date() - local_anchor.date()).days // step_days - 1)
        while True:
            candidate = _localize(local_anchor + datetime.timedelta(days=k * step_days), tz)
            if candidate > after:
                return candidate
            k += 1

    # MONTH
    months_between = (local_after.year - local_anchor.year) * 12 + local_after.month - local_anchor.month
    k = max(0, months_between // rate - 1)
    while True:
        candidate = _localize(_add_months(local_anchor, k * rate, local_anchor.day), tz)
        if candidate > after:
            return candidate
        k += 1


def recurrence_meta(anchor: datetime.datetime, period: str, rate: int, tz_name: str) -> dict:
    """Serialize a recurrence for the RQ job's meta."""
    return {
        "anchor": anchor.astimezone(UTC).isoformat(),
        "period": period,
        "rate": int(rate),
        "tz": tz_name,
    }


def next_from_meta(meta: dict, after: datetime.datetime) -> datetime.datetime:
    """Compute the next occurrence from a recurrence stored in a job's meta."""
    return next_occurrence(
        anchor=datetime.datetime.fromisoformat(meta["anchor"]),
        period=meta["period"],
        rate=meta["rate"],
        after=after,
        tz=ZoneInfo(meta["tz"]),
    )
