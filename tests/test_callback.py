import pytest

from labeler.callback import next_call_at, valid_callback_time
from labeler.when import to_ist
from tests.factories import CB, EV, W

START = to_ist("2026-11-09T14:00:00+05:30")
FU = "Follow-up Required"
ok = dict(status="agreed", acknowledged=True, kind="callback")
def test_ex1_specific():          assert next_call_at(FU, EV(callback=CB(proposer="customer", when=W(day_ref="tomorrow", hour=4), **ok)), START) == "2026-11-10T16:00:00+05:30"
def test_ex2_vague():             assert next_call_at(FU, EV(vague_postponement=True), START) == "2026-11-12T11:00:00+05:30"
def test_ex3_appointment_no_cb(): assert next_call_at("Appointment Scheduled", EV(), START) is None
def test_ex4_routine_agent_call():assert next_call_at(FU, EV(), START) == "2026-11-10T11:00:00+05:30"
@pytest.mark.parametrize("d", ["Not Interested", "Invalid Lead", "Unable to Assess"])
def test_f2_suppression(d):       assert next_call_at(d, EV(callback=CB(when=W(day_ref="tomorrow"), **ok)), START) is None   # EX5
def test_unacknowledged_rejected():   # AVT-041
    assert next_call_at(FU, EV(callback=CB(status="agreed", proposer="agent", kind="callback", when=W(weekday="wed"))), to_ist("2026-10-18T10:33:50+05:30")) == "2026-10-19T11:00:00+05:30"
def test_visit_plan_is_not_callback():  # AVT-050
    assert next_call_at(FU, EV(callback=CB(status="agreed", acknowledged=True, kind="visit_plan", when=W(day_of_month=21))), to_ist("2026-10-16T09:34:38+05:30")) == "2026-10-17T11:00:00+05:30"
def test_conditional_ignored():   assert next_call_at(FU, EV(callback=CB(conditional=True, when=W(day_ref="tomorrow"), **ok)), START) == "2026-11-10T11:00:00+05:30"
def test_cancelled_is_vague():    assert next_call_at(FU, EV(callback=CB(status="cancelled", acknowledged=True, kind="callback", when=W(day_ref="tomorrow"))), START) == "2026-11-12T11:00:00+05:30"
def test_after_event_is_vague():  assert next_call_at(FU, EV(callback=CB(after_unresolved_event=True, when=W(week_qualifier="next"), **ok)), START) == "2026-11-12T11:00:00+05:30"
def test_after_event_with_explicit_date_is_specific():   # AVT-023: "I'll contact you again on the 22nd" / "Okay"
    assert next_call_at(FU, EV(callback=CB(after_unresolved_event=True, when=W(day_of_month=22), **ok)), START) == "2026-11-22T11:00:00+05:30"
def test_customer_callback_with_no_day_is_vague():   # F7: AVT-020 customer "I'll call you after that."
    assert next_call_at(FU, EV(callback=CB(proposer="customer", **ok)), START) == "2026-11-12T11:00:00+05:30"
def test_agent_promise_with_no_day_is_not_vague():   # F7/EX4: "I'll also give you a call back" alone is +1
    assert next_call_at(FU, EV(callback=CB(proposer="agent", **ok)), START) == "2026-11-10T11:00:00+05:30"
def test_conditional_callback_with_no_day_is_not_vague():
    assert next_call_at(FU, EV(callback=CB(conditional=True, **ok)), START) == "2026-11-10T11:00:00+05:30"
def test_this_week_is_vague():    assert next_call_at(FU, EV(callback=CB(when=W(week_qualifier="this"), **ok)), START) == "2026-11-12T11:00:00+05:30"
def test_past_time_not_repaired():assert next_call_at(FU, EV(callback=CB(when=W(day_ref="today", hour=10), **ok)), START) == "2026-11-10T11:00:00+05:30"
def test_f12_confirmation_call_with_appointment():
    assert next_call_at("Appointment Scheduled", EV(callback=CB(when=W(day_ref="tomorrow"), **ok)), START) == "2026-11-10T11:00:00+05:30"
def test_appointment_vague_is_null(): assert next_call_at("Appointment Scheduled", EV(vague_postponement=True), START) is None
def test_amended_uses_final():    assert next_call_at(FU, EV(callback=CB(status="amended", acknowledged=True, kind="callback", when=W(day_ref="day_after"))), START) == "2026-11-11T11:00:00+05:30"
def test_relative_minutes_avt047():
    assert next_call_at(FU, EV(callback=CB(proposer="agent", when=W(relative_amount=15, relative_unit="minutes"), **ok)), to_ist("2026-10-15T14:11:01+05:30")) == "2026-10-15T14:26:01+05:30"


def test_valid_callback_time_needs_acknowledged_callback_kind():
    assert valid_callback_time(EV(callback=CB(when=W(day_ref="tomorrow"), **ok)), START) is not None
    assert valid_callback_time(EV(callback=CB(status="agreed", kind="callback", when=W(day_ref="tomorrow"))), START) is None
