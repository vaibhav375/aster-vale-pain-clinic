"""next_call_at (F1–F3, F7–F9, F12)."""
from datetime import datetime, time, timedelta

from labeler.schema import Evidence
from labeler.when import IST, is_this_week_only, iso, resolve_when

NO_CALL = ("Invalid Lead", "Not Interested", "Unable to Assess")  # F2


def _committed(cb) -> bool:
    return cb.status in ("agreed", "amended") and cb.acknowledged


def valid_callback_time(ev: Evidence, start: datetime) -> datetime | None:
    cb = ev.callback
    if not (_committed(cb) and cb.kind == "callback"):
        return None
    if cb.conditional or cb.after_unresolved_event or is_this_week_only(cb.when):
        return None
    return resolve_when(cb.when, start)


def _days_at_11(start: datetime, days: int) -> str:
    d = start.astimezone(IST).date() + timedelta(days)
    return iso(datetime.combine(d, time(11), tzinfo=IST))


def next_call_at(disposition: str, ev: Evidence, start: datetime) -> str | None:
    if disposition in NO_CALL:
        return None
    t = valid_callback_time(ev, start)
    if t:
        return iso(t)
    if disposition == "Appointment Scheduled":
        return None
    cb = ev.callback
    vague = (ev.vague_postponement or cb.status == "cancelled"
             or (_committed(cb) and (cb.after_unresolved_event or is_this_week_only(cb.when))))
    return _days_at_11(start, 3 if vague else 1)
