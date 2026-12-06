"""Workbook conformance: one test per clause the code enforces, named by its rule ID on the Label Rules tab.
Clauses that need reading the transcript (what counts as a refusal, a booking, a blocker) are the model's job and are
listed in ERROR_ANALYSIS.md; everything that turns that evidence into labels and times is checked here.
Reference call: Monday 2026-11-09 14:00 IST, as in EX1–EX6."""
import pytest

from labeler.rules import ALLOWED_PAIRS, label, validate_output
from labeler.schema import Appointment
from labeler.when import resolve_when, to_ist
from tests.factories import CB, EV, NOCITE, W

START = to_ist("2026-11-09T14:00:00+05:30")
OK = dict(status="agreed", acknowledged=True, kind="callback")
APPT = Appointment(confirmed=True, mode="clinic_visit", cite=NOCITE)
BOOKED = dict(appointment=APPT, consultation_when=W(day_ref="tomorrow", hour=15))


def L(**kw):
    out = label(EV(**kw), START)
    validate_output({"transcript_id": "X", **out})
    return out


def T(**kw):
    t = resolve_when(W(**kw), START)
    return t.isoformat(timespec="seconds") if t else None


# P2 / output contract
def test_P2_null_is_json_null():                 assert L(refusal="explicit_refusal")["next_call_at"] is None
def test_P2_iso_with_seconds_and_offset():       assert L()["next_call_at"] == "2026-11-10T11:00:00+05:30"


# PAIR
@pytest.mark.parametrize("disp,subs", ALLOWED_PAIRS.items())
def test_PAIR_only_listed_children(disp, subs):
    for other in {s for v in ALLOWED_PAIRS.values() for s in v} - set(subs):
        with pytest.raises(ValueError):
            validate_output({"transcript_id": "X", "disposition": disp, "sub_disposition": other,
                             "lead_quality": "Medium", "next_call_at": None})


# D1–D6 outcome precedence
def test_D6_invalid_before_refusal():             assert L(invalid_reasons=["wrong_contact"], refusal="explicit_refusal")["disposition"] == "Invalid Lead"
def test_D6_refusal_before_appointment():         assert L(refusal="explicit_refusal", **BOOKED)["disposition"] == "Not Interested"
def test_D6_appointment_before_follow_up():       assert L(unresolved_blockers=["cost_concern"], **BOOKED)["disposition"] == "Appointment Scheduled"
def test_D6_follow_up_before_unable_to_assess():  assert L(meaningful_conversation=True)["disposition"] == "Follow-up Required"
def test_D5_no_meaningful_dialogue():             assert L(meaningful_conversation=False)["disposition"] == "Unable to Assess"
def test_D3_rescheduled_beats_modality():         assert L(appointment=Appointment(confirmed=True, mode="rescheduled", cite=NOCITE), consultation_when=W(day_ref="tomorrow", hour=15))["sub_disposition"] == "Rescheduled"
def test_D3_online_consultation():                assert L(appointment=Appointment(confirmed=True, mode="online_consultation", cite=NOCITE), consultation_when=W(day_ref="tomorrow", hour=15))["sub_disposition"] == "Online Consultation"
def test_D3_booking_needs_a_day_and_a_time():     assert L(appointment=APPT, consultation_when=W(day_of_month=21))["disposition"] == "Follow-up Required"   # "I'll meet you on the 21st"
def test_D3_window_counts_as_time():              assert L(appointment=APPT, consultation_when=W(day_ref="tomorrow", part_of_day="morning"))["disposition"] == "Appointment Scheduled"
def test_D4_callback_time_kept_when_blocker_owns_sub():
    out = L(unresolved_blockers=["cost_concern"], callback=CB(when=W(day_ref="tomorrow", hour=4), **OK))
    assert (out["sub_disposition"], out["next_call_at"]) == ("Cost Concern", "2026-11-10T16:00:00+05:30")


# SUB
def test_SUB_blocker_order():                     assert L(unresolved_blockers=["treatment_concern", "current_treatment", "travel_constraint", "cost_concern"])["sub_disposition"] == "Cost Concern"
def test_SUB_explicit_primary_beats_order():      assert L(unresolved_blockers=["family_discussion", "treatment_concern"], primary_blocker="treatment_concern")["sub_disposition"] == "Treatment Concern"
def test_SUB_blocker_beats_callback():            assert L(unresolved_blockers=["travel_constraint"], callback=CB(when=W(day_ref="tomorrow"), **OK))["sub_disposition"] == "Travel Constraint"
def test_SUB_specific_callback_needs_day_or_time(): assert L(callback=CB(when=W(day_ref="tomorrow"), **OK))["sub_disposition"] == "Specific Callback"
def test_SUB_specific_callback_needs_acknowledgement(): assert L(callback=CB(status="agreed", acknowledged=False, kind="callback", when=W(day_ref="tomorrow")))["sub_disposition"] == "Further Discussion"
def test_SUB_info_before_vague():                 assert L(next_step="information_requested", vague_postponement=True)["sub_disposition"] == "Information Requested"
def test_SUB_vague_before_further():              assert L(vague_postponement=True)["sub_disposition"] == "Vague Deferral"
def test_SUB_further_discussion_default():        assert L()["sub_disposition"] == "Further Discussion"
def test_SUB_do_not_contact_beats_refusal():      assert L(refusal="do_not_contact")["sub_disposition"] == "Do Not Contact"
def test_SUB_invalid_order():                     assert L(invalid_reasons=["outside_service_area", "policy_exclusion", "no_pain_need", "wrong_contact"])["sub_disposition"] == "Wrong Contact"
def test_SUB_test_enquiry_first():                assert L(invalid_reasons=["no_pain_need", "test_enquiry"])["sub_disposition"] == "Test Enquiry"
def test_SUB_unable_to_assess_child():            assert L(meaningful_conversation=False)["sub_disposition"] == "Incomplete Conversation"


# LQ
def test_LQ_not_qualified_for_invalid():          assert L(invalid_reasons=["test_enquiry"])["lead_quality"] == "Not Qualified"
def test_LQ_not_assessable_for_unable():          assert L(meaningful_conversation=False)["lead_quality"] == "Not Assessable"
def test_LQ_not_assessable_need_unknown():        assert L(real_need=False)["lead_quality"] == "Not Assessable"
def test_LQ_not_assessable_willingness_unknown(): assert L(willingness_unknown=True)["lead_quality"] == "Not Assessable"
def test_LQ_order_not_assessable_before_low():    assert L(real_need=False, curiosity_only=True)["lead_quality"] == "Not Assessable"
def test_LQ_low_refusal():                        assert L(refusal="explicit_refusal")["lead_quality"] == "Low"
def test_LQ_low_curiosity():                      assert L(curiosity_only=True)["lead_quality"] == "Low"
def test_LQ_low_deferral_over_30_days():          assert L(deferral_over_30_days=True)["lead_quality"] == "Low"
def test_LQ_long_deferral_with_booking_not_low(): assert L(deferral_over_30_days=True, **BOOKED)["lead_quality"] == "High"
def test_LQ_high_day_offsets_0_to_6():            assert L(consultation_commitment=True, consultation_when=W(relative_amount=6, relative_unit="days"))["lead_quality"] == "High"
def test_LQ_offset_7_is_medium():                 assert L(appointment=APPT, consultation_when=W(relative_amount=7, relative_unit="days", hour=11))["lead_quality"] == "Medium"
def test_LQ_high_needs_no_open_blocker():         assert L(unresolved_blockers=["travel_constraint"], **BOOKED)["lead_quality"] == "Medium"
def test_LQ_callback_alone_is_not_commitment():   assert L(callback=CB(when=W(day_ref="tomorrow"), **OK))["lead_quality"] == "Medium"
def test_LQ_high_needs_real_need():               assert L(real_need=False, **BOOKED)["lead_quality"] == "Not Assessable"
def test_LQ_medium_default():                     assert L()["lead_quality"] == "Medium"


# F1–F12 next_call_at
def test_F1_reads_call_time_in_ist():             assert label(EV(callback=CB(when=W(day_ref="tomorrow", hour=4), **OK)), to_ist("2026-11-09T08:30:00Z"))["next_call_at"] == "2026-11-10T16:00:00+05:30"
@pytest.mark.parametrize("kw", [dict(invalid_reasons=["wrong_contact"]), dict(refusal="explicit_refusal"), dict(meaningful_conversation=False)])
def test_F2_suppression(kw):                      assert L(callback=CB(when=W(day_ref="tomorrow"), **OK), **kw)["next_call_at"] is None
def test_F3_unacknowledged_is_ignored():          assert L(callback=CB(status="agreed", acknowledged=False, kind="callback", when=W(day_ref="tomorrow", hour=4)))["next_call_at"] == "2026-11-10T11:00:00+05:30"
def test_F3_amendment_replaces():                 assert L(callback=CB(status="amended", acknowledged=True, kind="callback", when=W(day_ref="day_after", hour=5)))["next_call_at"] == "2026-11-11T17:00:00+05:30"
@pytest.mark.parametrize("kind", ["visit_plan", "info_send"])
def test_F3_slot_or_info_is_not_callback(kind):   assert L(callback=CB(status="agreed", acknowledged=True, kind=kind, when=W(day_ref="tomorrow", hour=4)))["next_call_at"] == "2026-11-10T11:00:00+05:30"
def test_F3_callback_coexists_with_appointment(): assert L(callback=CB(when=W(day_ref="tomorrow", hour=10), **OK), **BOOKED)["next_call_at"] == "2026-11-10T10:00:00+05:30"
@pytest.mark.parametrize("kw,exp", [
    (dict(day_ref="tomorrow"), "2026-11-10T11:00:00+05:30"), (dict(day_ref="day_after"), "2026-11-11T11:00:00+05:30"),
    (dict(relative_amount=4, relative_unit="days"), "2026-11-13T11:00:00+05:30"),
    (dict(weekday="mon"), "2026-11-16T11:00:00+05:30"),                                   # strictly future
    (dict(weekday="mon", week_qualifier="this", hour=4), "2026-11-09T16:00:00+05:30"),    # today, future time
    (dict(weekday="tue", week_qualifier="next"), "2026-11-17T11:00:00+05:30"),            # following Mon–Sun week
    (dict(week_qualifier="next"), "2026-11-16T11:00:00+05:30"), (dict(week_qualifier="this"), None)])
def test_F4_relative_days(kw, exp):               assert T(**kw) == exp
@pytest.mark.parametrize("kw,exp", [
    (dict(hour=4), "2026-11-09T16:00:00+05:30"), (dict(hour=10), "2026-11-10T10:00:00+05:30"),   # time only: today if future
    (dict(day_ref="tomorrow", hour=7), "2026-11-10T19:00:00+05:30"), (dict(day_ref="tomorrow", hour=8), "2026-11-10T08:00:00+05:30"),
    (dict(day_ref="tomorrow", hour=12), "2026-11-10T12:00:00+05:30"), (dict(day_ref="tomorrow", hour=8, am_pm="pm"), "2026-11-10T20:00:00+05:30"),
    (dict(day_ref="tomorrow", part_of_day="morning"), "2026-11-10T10:00:00+05:30"), (dict(day_ref="tomorrow", part_of_day="afternoon"), "2026-11-10T15:00:00+05:30"),
    (dict(day_ref="tomorrow", part_of_day="evening"), "2026-11-10T18:00:00+05:30"), (dict(day_ref="tomorrow", part_of_day="lunch"), "2026-11-10T13:00:00+05:30")])
def test_F5_time_defaults(kw, exp):               assert T(**kw) == exp
def test_F6_month_day_next_occurrence():          assert T(day_of_month=5, month=11) == "2027-11-05T11:00:00+05:30"
def test_F6_past_same_day_time_rejected():        assert T(day_ref="today", hour=10) is None
def test_F6_past_commitment_not_repaired():       assert L(callback=CB(when=W(day_ref="today", hour=10), **OK))["next_call_at"] == "2026-11-10T11:00:00+05:30"
def test_F7_vague_is_plus_3_at_11():              assert L(vague_postponement=True, unresolved_blockers=["family_discussion"])["next_call_at"] == "2026-11-12T11:00:00+05:30"
def test_F7_agent_promise_alone_not_vague():      assert L(callback=CB(proposer="agent", **OK))["next_call_at"] == "2026-11-10T11:00:00+05:30"
def test_F8_follow_up_default_plus_1():           assert L()["next_call_at"] == "2026-11-10T11:00:00+05:30"
def test_F8_appointment_without_callback_null():  assert L(**BOOKED)["next_call_at"] is None
def test_F9_cancelled_callback_is_vague():        assert L(callback=CB(status="cancelled", acknowledged=True, kind="callback", when=W(day_ref="tomorrow")))["next_call_at"] == "2026-11-12T11:00:00+05:30"
def test_F9_do_not_contact_wins():                assert L(refusal="do_not_contact", callback=CB(when=W(day_ref="tomorrow"), **OK))["next_call_at"] is None
def test_F10_minutes_keep_seconds():              assert label(EV(callback=CB(when=W(relative_amount=15, relative_unit="minutes"), **OK)), to_ist("2026-11-09T14:11:01+05:30"))["next_call_at"] == "2026-11-09T14:26:01+05:30"
def test_F10_unbounded_after_event_is_vague():    assert L(callback=CB(after_unresolved_event=True, **OK))["next_call_at"] == "2026-11-12T11:00:00+05:30"
def test_F11_one_month_clamped():                 assert resolve_when(W(relative_amount=1, relative_unit="months"), to_ist("2026-01-31T10:00:00+05:30")).isoformat(timespec="seconds") == "2026-02-28T11:00:00+05:30"
def test_F11_bare_next_month_first_day():         assert T(day_ref="next_month") == "2026-12-01T11:00:00+05:30"
def test_F12_conditional_is_not_commitment():     assert L(callback=CB(conditional=True, when=W(day_ref="tomorrow"), **OK))["next_call_at"] == "2026-11-10T11:00:00+05:30"
def test_F12_next_week_after_event_is_vague():    assert L(callback=CB(after_unresolved_event=True, when=W(week_qualifier="next"), **OK))["next_call_at"] == "2026-11-12T11:00:00+05:30"
def test_F12_confirmation_call_with_booking():    assert L(callback=CB(when=W(day_ref="tomorrow"), **OK), **BOOKED)["next_call_at"] == "2026-11-10T11:00:00+05:30"


# EX1–EX6
def test_EX1():  assert L(callback=CB(proposer="customer", when=W(day_ref="tomorrow", hour=4), **OK))["next_call_at"] == "2026-11-10T16:00:00+05:30"
def test_EX2():  assert L(vague_postponement=True)["next_call_at"] == "2026-11-12T11:00:00+05:30"
def test_EX3():  assert L(**BOOKED) == {"disposition": "Appointment Scheduled", "sub_disposition": "Clinic Visit", "lead_quality": "High", "next_call_at": None}
def test_EX4():  assert L(callback=CB(proposer="agent", **OK))["next_call_at"] == "2026-11-10T11:00:00+05:30"
def test_EX5():  assert L(refusal="do_not_contact", callback=CB(when=W(day_ref="tomorrow"), **OK)) == {"disposition": "Not Interested", "sub_disposition": "Do Not Contact", "lead_quality": "Low", "next_call_at": None}
def test_EX6_family_blocker_medium(): assert L(unresolved_blockers=["family_discussion"], consultation_commitment=True, consultation_when=W(day_ref="tomorrow"))["lead_quality"] == "Medium"
def test_EX6_seven_days_later_medium(): assert L(appointment=APPT, consultation_when=W(relative_amount=7, relative_unit="days", hour=15))["lead_quality"] == "Medium"
