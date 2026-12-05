"""Neutral evidence builders: override only what a test cares about."""
from labeler.schema import Appointment, Callback, Cite, Evidence, When

NOCITE = Cite(quote="", turn=-1)


def W(**kw) -> When:
    base = dict(day_ref="none", weekday="none", week_qualifier="none", day_of_month=-1, month=-1,
                hour=-1, minute=-1, am_pm="none", part_of_day="none", relative_amount=-1, relative_unit="none")
    return When(**{**base, **kw})


def CB(**kw) -> Callback:
    base = dict(status="none", proposer="none", acknowledged=False, kind="none", conditional=False,
                after_unresolved_event=False, cite=NOCITE, when=W())
    return Callback(**{**base, **kw})


def EV(**kw) -> Evidence:
    base = dict(
        invalid_reasons=[], invalid_cite=NOCITE, refusal="none", refusal_cite=NOCITE,
        meaningful_conversation=True,
        appointment=Appointment(confirmed=False, mode="clinic_visit", cite=NOCITE),
        unresolved_blockers=[], primary_blocker="none", blocker_cite=NOCITE,
        next_step="further_discussion", real_need=True, readiness_assessable=True,
        curiosity_only=False, deferral_over_30_days=False, consultation_commitment=False,
        consultation_when=W(), callback=CB(), vague_postponement=False,
    )
    return Evidence(**{**base, **kw})
