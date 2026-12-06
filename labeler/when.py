"""Turn the model's date parts into an IST datetime (F4, F5, F6, F10, F11). The model never computes dates."""
import calendar
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from labeler.schema import When

IST = ZoneInfo("Asia/Kolkata")
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
PART_DEFAULT = {"morning": 10, "afternoon": 15, "evening": 18, "lunch": 13}
DEFAULT_HOUR = 11  # F10: a day with no time


def to_ist(ts: str) -> datetime:
    t = datetime.fromisoformat(ts)
    return t.replace(tzinfo=IST) if t.tzinfo is None else t.astimezone(IST)  # no offset: the clinic's own time


def iso(t: datetime) -> str:
    return t.astimezone(IST).isoformat(timespec="seconds")


def day_offset(t: datetime, start: datetime) -> int:
    return (t.astimezone(IST).date() - start.astimezone(IST).date()).days


def is_this_week_only(w: When) -> bool:
    return w.week_qualifier == "this" and w.weekday == "none"


def _clock(w: When) -> tuple[int, int] | None:
    """F5 hour rules; None when no time of day was stated."""
    minute = w.minute if 0 <= w.minute <= 59 else 0
    h = w.hour
    if 0 <= h <= 23:
        if w.am_pm == "am":
            h = h % 12
        elif w.am_pm == "pm":
            h = h % 12 + 12
        elif w.part_of_day in ("afternoon", "evening", "lunch"):
            h = h + 12 if h < 12 else h
        elif w.part_of_day == "morning":
            pass
        elif 1 <= h <= 7:
            h += 12
        return h, minute
    if w.part_of_day != "none":
        return PART_DEFAULT[w.part_of_day], 0
    return None


def _at(d: date, hm: tuple[int, int]) -> datetime:
    return datetime.combine(d, time(*hm), tzinfo=IST)


def _add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def _first_after(dates, hm, start):
    return next((t for t in (_at(d, hm) for d in dates) if t > start), None)


def resolve_when(w: When, start: datetime) -> datetime | None:
    start = start.astimezone(IST)
    today = start.date()
    if w.relative_amount >= 0 and w.relative_unit in ("minutes", "hours"):
        t = start + timedelta(**{w.relative_unit: w.relative_amount})
        return t if t > start else None

    clock = _clock(w)
    hm = clock or (DEFAULT_HOUR, 0)
    if w.relative_amount >= 0 and w.relative_unit in ("days", "weeks", "months"):
        d = (_add_months(today, w.relative_amount) if w.relative_unit == "months"
             else today + timedelta(**{w.relative_unit: w.relative_amount}))
    elif w.day_ref != "none":
        d = {"today": today, "tomorrow": today + timedelta(1), "day_after": today + timedelta(2),
             "next_month": _add_months(today.replace(day=1), 1)}[w.day_ref]
    elif 1 <= w.day_of_month <= 31:  # a stated date beats a weekday or "next week" said with it
        if 1 <= w.month <= 12:
            cands = (date(y, w.month, w.day_of_month) for y in (today.year, today.year + 1)
                     if w.day_of_month <= calendar.monthrange(y, w.month)[1])
        else:
            months = (_add_months(today.replace(day=1), k) for k in range(13))
            cands = (m.replace(day=w.day_of_month) for m in months
                     if w.day_of_month <= calendar.monthrange(m.year, m.month)[1])
        cands = list(cands)
        if today in cands and _at(today, hm) <= start:
            return None  # F6: today's date with a past time is rejected, not moved to next month or year
        return _first_after(cands, hm, start)
    elif w.weekday != "none":
        wd = WEEKDAYS.index(w.weekday)
        if w.week_qualifier == "next":
            d = today + timedelta(7 - today.weekday() + wd)
        elif w.week_qualifier == "this":
            days = (today + timedelta(k) for k in range(14))
            return _first_after((x for x in days if x.weekday() == wd), hm, start)
        else:
            d = today + timedelta((wd - today.weekday()) % 7 or 7)
    elif w.week_qualifier == "next":
        d = today + timedelta(7 - today.weekday())
    elif w.week_qualifier == "this":
        return None  # "this week" alone is vague
    elif clock:
        return _first_after((today, today + timedelta(1)), clock, start)
    else:
        return None
    t = _at(d, hm)
    return t if t > start else None  # F6: a past commitment is rejected, never repaired
