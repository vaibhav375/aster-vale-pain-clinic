import pytest

from labeler.rules import fallback_labels, label, validate_output
from labeler.schema import Appointment
from labeler.when import to_ist
from tests.factories import CB, EV, NOCITE, W

START = to_ist("2026-11-09T14:00:00+05:30")
APPT = Appointment(confirmed=True, mode="clinic_visit", cite=NOCITE)


def L(ev): return label(ev, START)
def test_precedence_invalid_first():
    assert L(EV(invalid_reasons=["no_pain_need"], refusal="explicit_refusal", appointment=APPT)) == {"disposition": "Invalid Lead", "sub_disposition": "No Pain Need", "lead_quality": "Not Qualified", "next_call_at": None}
def test_invalid_tiebreak():      assert L(EV(invalid_reasons=["outside_service_area", "wrong_contact", "test_enquiry"]))["sub_disposition"] == "Test Enquiry"
def test_refusal():               assert L(EV(refusal="explicit_refusal")) == {"disposition": "Not Interested", "sub_disposition": "Explicit Refusal", "lead_quality": "Low", "next_call_at": None}
def test_ex5_do_not_contact():    assert L(EV(refusal="do_not_contact"))["sub_disposition"] == "Do Not Contact"
def test_ex3_ex6_appointment_high():
    assert L(EV(appointment=APPT, consultation_when=W(day_ref="tomorrow", hour=15))) == {"disposition": "Appointment Scheduled", "sub_disposition": "Clinic Visit", "lead_quality": "High", "next_call_at": None}
@pytest.mark.parametrize("days,lq", [(6, "High"), (7, "Medium")])   # EX6 boundary
def test_seven_day_boundary(days, lq): assert L(EV(appointment=APPT, consultation_when=W(relative_amount=days, relative_unit="days", hour=11)))["lead_quality"] == lq
def test_unable_to_assess():      assert L(EV(meaningful_conversation=False)) == {"disposition": "Unable to Assess", "sub_disposition": "Incomplete Conversation", "lead_quality": "Not Assessable", "next_call_at": None}
def test_blocker_tiebreak():      assert L(EV(unresolved_blockers=["treatment_concern", "family_discussion"]))["sub_disposition"] == "Family Discussion"
def test_primary_blocker_wins():  assert L(EV(unresolved_blockers=["treatment_concern", "family_discussion"], primary_blocker="treatment_concern"))["sub_disposition"] == "Treatment Concern"
def test_primary_must_be_unresolved(): assert L(EV(unresolved_blockers=["travel_constraint"], primary_blocker="cost_concern"))["sub_disposition"] == "Travel Constraint"
def test_specific_callback_needs_valid_time():
    assert L(EV(next_step="specific_callback"))["sub_disposition"] == "Further Discussion"
    assert L(EV(next_step="specific_callback", vague_postponement=True))["sub_disposition"] == "Vague Deferral"
    assert L(EV(next_step="further_discussion", vague_postponement=True))["sub_disposition"] == "Vague Deferral"   # SUB order
    assert L(EV(next_step="information_requested", vague_postponement=True))["sub_disposition"] == "Information Requested"
    assert L(EV(next_step="specific_callback", callback=CB(status="agreed", acknowledged=True, kind="callback", when=W(weekday="wed"))))["sub_disposition"] == "Specific Callback"
def test_not_assessable_need_unknown():   assert L(EV(real_need=False))["lead_quality"] == "Not Assessable"   # AVT-042 pattern
def test_not_assessable_willingness_unknown(): assert L(EV(willingness_unknown=True))["lead_quality"] == "Not Assessable"
def test_undecided_is_medium():            assert L(EV())["lead_quality"] == "Medium"
def test_refusal_with_established_need_is_low(): assert L(EV(refusal="explicit_refusal"))["lead_quality"] == "Low"   # AVT-010
def test_price_resolved_before_booking_is_high():   # LQ High: a price question resolved before commitment does not prevent High
    assert L(EV(appointment=APPT, consultation_when=W(day_ref="tomorrow", hour=2)))["lead_quality"] == "High"
def test_booking_with_open_blocker_is_medium():      # LQ High needs no final unresolved blocker, booked or not
    assert L(EV(appointment=APPT, unresolved_blockers=["cost_concern"], consultation_when=W(day_ref="tomorrow", hour=2)))["lead_quality"] == "Medium"
def test_curiosity_low():         assert L(EV(curiosity_only=True))["lead_quality"] == "Low"
def test_long_deferral_low():     assert L(EV(deferral_over_30_days=True))["lead_quality"] == "Low"          # AVT-006 pattern
def test_follow_up_commitment_high(): assert L(EV(consultation_commitment=True, consultation_when=W(day_ref="day_after")))["lead_quality"] == "High"
def test_ex6_family_blocker_medium(): assert L(EV(unresolved_blockers=["family_discussion"], consultation_commitment=True, consultation_when=W(day_ref="tomorrow")))["lead_quality"] == "Medium"
def test_default_medium():        assert L(EV())["lead_quality"] == "Medium"
def test_fallback():              assert fallback_labels(START) == {"disposition": "Follow-up Required", "sub_disposition": "Travel Constraint", "lead_quality": "Medium", "next_call_at": "2026-11-12T11:00:00+05:30"}
def test_validate_output_accepts(): validate_output({"transcript_id": "A", **fallback_labels(START)})


@pytest.mark.parametrize("mode,sub", [("rescheduled", "Rescheduled"), ("online_consultation", "Online Consultation")])
def test_appointment_modes(mode, sub):
    assert L(EV(appointment=Appointment(confirmed=True, mode=mode, cite=NOCITE), consultation_when=W(day_ref="tomorrow", hour=11)))["sub_disposition"] == sub


@pytest.mark.parametrize("patch", [{"extra": 1}, {"sub_disposition": "Travel Constraint", "disposition": "Appointment Scheduled"}, {"next_call_at": "2026-11-10T16:00+05:30"}, {"next_call_at": "null"}])
def test_validate_output_rejects(patch):
    with pytest.raises(ValueError):
        validate_output({"transcript_id": "A", **fallback_labels(START), **patch})


def test_same_day_consultation_after_11_is_high():  # pre-flight ruling: LQ offset is day-level
    late = to_ist("2026-11-09T15:00:00+05:30")
    assert label(EV(appointment=APPT, consultation_when=W(day_ref="today", hour=5)), late)["lead_quality"] == "High"


def test_valid_callback_is_specific_whatever_next_step_says():   # review: SUB ranks Specific Callback above the rest
    ev = EV(next_step="further_discussion", callback=CB(status="agreed", acknowledged=True, kind="callback", when=W(day_ref="tomorrow", hour=4)))
    assert L(ev)["sub_disposition"] == "Specific Callback" and L(ev)["next_call_at"] == "2026-11-10T16:00:00+05:30"


def test_vague_deferral_step_gets_the_vague_fallback():   # F7: a final vague postponement is +3 days
    assert L(EV(next_step="vague_deferral"))["next_call_at"] == "2026-11-12T11:00:00+05:30"
