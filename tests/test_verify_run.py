from labeler.rules import label
from labeler.schema import Cite
from labeler.when import to_ist
from tests.factories import CB, EV, W
from verify_run import verify

START = "2026-11-09T14:00:00+05:30"
REC = {"transcript_id": "T1", "call_started_at": START, "timezone": "Asia/Kolkata",
       "transcript": "Agent: Shall I call you tomorrow at 4?\nCustomer: Okay, call me tomorrow at 4.\nAgent: Done."}


def run(ev, pred=None, fallback=None):
    out = pred or {"transcript_id": "T1", **label(ev, to_ist(START))}
    row = {"transcript_id": "T1", "evidence": ev.model_dump(), "fallback_reason": fallback}
    return verify([out], [row], [REC])


def cb(quote, turn, **when):
    return EV(next_step="specific_callback", callback=CB(status="agreed", proposer="agent", acknowledged=True,
              kind="callback", cite=Cite(quote=quote, turn=turn), when=W(**when)))


def test_clean_run_has_no_findings():
    r = run(cb("Okay, call me tomorrow at 4.", 2, day_ref="tomorrow", hour=4))
    assert r == {"format_errors": [], "replay_mismatch": [], "fallbacks": [], "flags": {}}


def test_label_not_reproduced_by_rules_is_a_mismatch():
    ev = cb("Okay, call me tomorrow at 4.", 2, day_ref="tomorrow", hour=4)
    bad = {"transcript_id": "T1", **label(ev, to_ist(START)), "lead_quality": "High"}
    assert run(ev, pred=bad)["replay_mismatch"]


def test_invented_quote_is_flagged():
    assert "callback.cite: quote not in transcript" in run(cb("Call me on Friday.", 2, weekday="fri"))["flags"]["T1"]


def test_real_quote_at_wrong_turn_is_flagged():
    flags = run(cb("Done.", 1, day_ref="tomorrow"))["flags"]["T1"]
    assert any("not at turn 1" in f for f in flags)


def test_callback_time_not_in_text_is_flagged():
    flags = run(cb("Okay, call me tomorrow at 4.", 2, day_of_month=22))["flags"]["T1"]
    assert any("time words" in f for f in flags)


def test_fallbacks_are_listed():
    r = run(EV(), fallback="llm_error: invalid output after re-ask")
    assert r["fallbacks"] and not r["replay_mismatch"]


def test_derived_weekday_next_to_day_ref_is_not_flagged():   # AVT-035: "day after tomorrow" plus the matching weekday
    assert run(cb("Okay, call me tomorrow at 4.", 2, day_ref="tomorrow", weekday="tue", hour=4))["flags"] == {}


def test_this_evening_supports_today():   # AVT-044: "Call me this evening."
    rec = {**REC, "transcript": "Agent: Tomorrow or this evening?\nCustomer: Call me this evening.\nAgent: Okay."}
    ev = cb("Call me this evening.", 2, day_ref="today", part_of_day="evening")
    assert verify([{"transcript_id": "T1", **label(ev, to_ist(START))}],
                  [{"transcript_id": "T1", "evidence": ev.model_dump(), "fallback_reason": None}], [rec])["flags"] == {}


def test_lightly_trimmed_quote_is_not_flagged():   # model dropped "right now" from the customer's line
    rec = {**REC, "transcript": "Agent: When?\nCustomer: No, I can't come today because right now I'm going to the shop.\nAgent: Okay."}
    ev = EV(unresolved_blockers=["travel_constraint"], primary_blocker="travel_constraint",
            blocker_cite=Cite(quote="I can't come today because I'm going to the shop.", turn=2))
    r = verify([{"transcript_id": "T1", **label(ev, to_ist(START))}],
               [{"transcript_id": "T1", "evidence": ev.model_dump(), "fallback_reason": None}], [rec])
    assert r["flags"] == {}


def test_voted_evidence_that_the_samples_do_not_produce_is_a_mismatch():
    good = cb("Okay, call me tomorrow at 4.", 2, day_ref="tomorrow", hour=4)
    other = EV(next_step="vague_deferral", vague_postponement=True)
    row = {"transcript_id": "T1", "evidence": good.model_dump(), "fallback_reason": None,
           "samples": [other.model_dump(), other.model_dump(), good.model_dump()]}   # the vote is `other`, not `good`
    r = verify([{"transcript_id": "T1", **label(good, to_ist(START))}], [row], [REC])
    assert r["replay_mismatch"] and "vote" in r["replay_mismatch"][0]


def test_voted_evidence_matching_its_samples_passes():
    good = cb("Okay, call me tomorrow at 4.", 2, day_ref="tomorrow", hour=4)
    row = {"transcript_id": "T1", "evidence": good.model_dump(), "fallback_reason": None,
           "samples": [good.model_dump(), EV().model_dump(), good.model_dump()]}
    assert verify([{"transcript_id": "T1", **label(good, to_ist(START))}], [row], [REC])["replay_mismatch"] == []
