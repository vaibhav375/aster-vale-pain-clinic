"""Workbook label rules: D1–D6 precedence, PAIR, SUB tie-breaks, LQ order, fallback, output checks."""
import re
from datetime import datetime, time, timedelta

from labeler.callback import next_call_at, valid_callback_time
from labeler.io import OUTPUT_FIELDS
from labeler.schema import Evidence
from labeler.when import IST, day_offset, iso, resolve_when

ALLOWED_PAIRS: dict[str, tuple[str, ...]] = {
    "Appointment Scheduled": ("Clinic Visit", "Online Consultation", "Rescheduled"),
    "Follow-up Required": ("Specific Callback", "Vague Deferral", "Family Discussion", "Cost Concern",
                           "Travel Constraint", "Current Treatment", "Treatment Concern",
                           "Information Requested", "Further Discussion"),
    "Not Interested": ("Explicit Refusal", "Do Not Contact"),
    "Invalid Lead": ("Wrong Contact", "No Pain Need", "Outside Service Area", "Policy Exclusion", "Test Enquiry"),
    "Unable to Assess": ("Incomplete Conversation",),
}
LEAD_QUALITIES = ("Not Qualified", "Not Assessable", "Low", "High", "Medium")
SUB_TIEBREAK = ("Family Discussion", "Cost Concern", "Travel Constraint", "Current Treatment", "Treatment Concern",
                "Specific Callback", "Information Requested", "Vague Deferral", "Further Discussion")
INVALID_TIEBREAK = ("Test Enquiry", "Wrong Contact", "No Pain Need", "Policy Exclusion", "Outside Service Area")
ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+05:30$")


def _title(code: str) -> str:
    return code.replace("_", " ").title()


def _has_slot_time(w) -> bool:
    """D3: a booking fixes a clock time or bounded window, not only a day ("I'll meet you on the 21st" is a visit intention)."""
    return w.hour >= 0 or w.part_of_day != "none" or (w.relative_amount >= 0 and w.relative_unit in ("minutes", "hours"))


def disposition(ev: Evidence) -> str:
    if ev.invalid_reasons:
        return "Invalid Lead"
    if ev.refusal != "none":
        return "Not Interested"
    if ev.appointment.confirmed and _has_slot_time(ev.consultation_when):
        return "Appointment Scheduled"
    if ev.meaningful_conversation:
        return "Follow-up Required"
    return "Unable to Assess"


def sub_disposition(disp: str, ev: Evidence, start: datetime) -> str:
    if disp == "Invalid Lead":
        found = {_title(r) for r in ev.invalid_reasons}
        return next(s for s in INVALID_TIEBREAK if s in found)
    if disp == "Not Interested":
        return "Do Not Contact" if ev.refusal == "do_not_contact" else "Explicit Refusal"
    if disp == "Appointment Scheduled":
        return {"rescheduled": "Rescheduled", "online_consultation": "Online Consultation"}.get(
            ev.appointment.mode, "Clinic Visit")
    if disp == "Unable to Assess":
        return "Incomplete Conversation"
    if ev.primary_blocker != "none" and ev.primary_blocker in ev.unresolved_blockers:
        return _title(ev.primary_blocker)
    if ev.unresolved_blockers:
        found = {_title(b) for b in ev.unresolved_blockers}
        return next(s for s in SUB_TIEBREAK if s in found)
    # SUB tie-break with no blocker: Specific Callback, Information Requested, Vague Deferral, Further Discussion
    if valid_callback_time(ev, start):
        return "Specific Callback"
    if ev.next_step == "information_requested":
        return "Information Requested"
    if ev.vague_postponement or ev.next_step == "vague_deferral":
        return "Vague Deferral"
    return "Further Discussion"


def lead_quality(disp: str, ev: Evidence, start: datetime) -> str:
    if disp == "Invalid Lead":
        return "Not Qualified"
    if disp == "Unable to Assess" or not ev.real_need or ev.willingness_unknown:  # need OR willingness not established
        return "Not Assessable"
    if (disp == "Not Interested" or ev.curiosity_only
            or (ev.deferral_over_30_days and disp != "Appointment Scheduled")):
        return "Low"
    # Day-level offset: resolve against the start of the call day (pre-flight ruling).
    day0 = datetime.combine(start.astimezone(IST).date(), time(0), tzinfo=IST)
    when = resolve_when(ev.consultation_when, day0)
    if (ev.real_need and (disp == "Appointment Scheduled" or ev.consultation_commitment)
            and when is not None and 0 <= day_offset(when, start) <= 6
            and not ev.unresolved_blockers):  # LQ High: no final unresolved blocker, booked or not
        return "High"
    return "Medium"


def label(ev: Evidence, start: datetime) -> dict:
    d = disposition(ev)
    return {"disposition": d, "sub_disposition": sub_disposition(d, ev, start),
            "lead_quality": lead_quality(d, ev, start), "next_call_at": next_call_at(d, ev, start)}


def fallback_labels(start: datetime) -> dict:
    d = start.astimezone(IST).date() + timedelta(3)
    return {"disposition": "Follow-up Required", "sub_disposition": "Travel Constraint", "lead_quality": "Medium",
            "next_call_at": iso(datetime.combine(d, time(11), tzinfo=IST))}


def validate_output(rec: dict) -> None:
    if tuple(rec) != OUTPUT_FIELDS:
        raise ValueError(f"keys {list(rec)} != {list(OUTPUT_FIELDS)}")
    disp, sub = rec["disposition"], rec["sub_disposition"]
    if disp not in ALLOWED_PAIRS:
        raise ValueError(f"unknown disposition {disp!r}")
    if sub not in ALLOWED_PAIRS[disp]:
        raise ValueError(f"invalid pair {disp!r} / {sub!r}")
    if rec["lead_quality"] not in LEAD_QUALITIES:
        raise ValueError(f"unknown lead_quality {rec['lead_quality']!r}")
    nca = rec["next_call_at"]
    if nca is not None and not (isinstance(nca, str) and ISO_RE.match(nca)):
        raise ValueError(f"bad next_call_at {nca!r}")
