"""next_call_at (F1–F3, F7–F9, F12)."""
from datetime import datetime, time, timedelta

from labeler.schema import Evidence
from labeler.when import IST, is_this_week_only, iso, resolve_when

NO_CALL = ("Invalid Lead", "Not Interested", "Unable to Assess")  # F2


def _committed(cb) -> bool:
    return cb.status in ("agreed", "amended") and cb.acknowledged


def _event_open(cb) -> bool:
    """F10/F12: an undated event makes the time vague, unless an explicit day was agreed anyway ("on the 22nd")."""
    w = cb.when
    return cb.after_unresolved_event and w.day_of_month < 1 and w.day_ref == "none" and w.relative_unit == "none"


def valid_callback_time(ev: Evidence, start: datetime) -> datetime | None:
    cb = ev.callback
    if not (_committed(cb) and cb.kind == "callback"):
        return None
    if cb.conditional or _event_open(cb) or is_this_week_only(cb.when):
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
    # F7: the customer's own acknowledged "call me later" with no day is a vague postponement; an agent's unscheduled
    # promise to call is not (EX4). F10/F12: a callback tied to an undated event is vague.
    no_day = all(v in ("none", -1) for v in cb.when.model_dump().values())
    vague = (ev.vague_postponement or ev.next_step == "vague_deferral" or cb.status == "cancelled"
             or (_committed(cb) and (_event_open(cb) or is_this_week_only(cb.when)
                                     or (cb.kind == "callback" and not cb.conditional and no_day and cb.proposer == "customer"))))
    return _days_at_11(start, 3 if vague else 1)
