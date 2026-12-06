import json

import groq

from labeler.schema import Cite
from labeler.vote import vote_evidence
from tests.factories import CB, EV, W
from tests.test_pipeline import go
from tests.test_llm import http_error


def test_one_sample_is_returned_unchanged():
    e = EV(unresolved_blockers=["travel_constraint"], primary_blocker="travel_constraint")
    assert vote_evidence([e]) == e


def test_scalar_fields_take_the_majority():
    s = [EV(meaningful_conversation=False), EV(meaningful_conversation=True), EV(meaningful_conversation=True)]
    assert vote_evidence(s).meaningful_conversation is True


def test_a_tie_keeps_the_earliest_sample():
    s = [EV(next_step="vague_deferral"), EV(next_step="further_discussion")]
    assert vote_evidence(s).next_step == "vague_deferral"


def test_list_items_need_more_than_half_of_the_samples():
    s = [EV(unresolved_blockers=["family_discussion", "travel_constraint"]),
         EV(unresolved_blockers=["travel_constraint"]),
         EV(unresolved_blockers=["travel_constraint", "cost_concern"])]
    assert vote_evidence(s).unresolved_blockers == ["travel_constraint"]


def test_callback_is_voted_as_one_unit_with_a_real_cite():
    fri = CB(status="agreed", acknowledged=True, cite=Cite(quote="call me Friday", turn=9), when=W(weekday="fri"))
    sat = CB(status="agreed", acknowledged=True, cite=Cite(quote="Saturday then", turn=12), when=W(weekday="sat"))
    v = vote_evidence([EV(callback=sat), EV(callback=fri), EV(callback=fri.model_copy(
        update={"cite": Cite(quote="Friday is fine", turn=10)}))])
    assert v.callback.when.weekday == "fri" and v.callback.cite.quote == "call me Friday"   # first sample with the winner


def test_blocker_cite_comes_from_a_sample_with_the_winning_primary():
    a = EV(unresolved_blockers=["cost_concern"], primary_blocker="cost_concern", blocker_cite=Cite(quote="too costly", turn=4))
    b = EV(unresolved_blockers=["travel_constraint"], primary_blocker="travel_constraint", blocker_cite=Cite(quote="too far", turn=7))
    v = vote_evidence([a, b, b.model_copy()])
    assert (v.primary_blocker, v.blocker_cite.quote) == ("travel_constraint", "too far")


OK = (EV().model_dump_json(), "stop")
NOT_MEANINGFUL = (EV(meaningful_conversation=False).model_dump_json(), "stop")


def test_run_with_samples_votes_and_logs_every_sample(tmp_path):
    # pass 1 for T1..T3, then the extra samples; T1's first sample is the odd one out
    client, summary, out, log = go(tmp_path, [NOT_MEANINGFUL, OK, OK] + [OK] * 6, samples=3)
    assert out[0]["disposition"] != "Unable to Assess"
    assert [len(r["samples"]) for r in log] == [3, 3, 3]
    assert summary["samples"] == 3 and summary["api_calls"] == 9
    assert {c["seed"] for c in client.calls} == {42, 43, 44}


def test_quota_during_extra_samples_keeps_first_pass_labels(tmp_path):
    client, summary, out, log = go(tmp_path, [OK, OK, OK, OK, http_error(groq.RateLimitError, 429, "3600")], samples=3)
    assert summary["fallbacks"] == {} and len(out) == 3
    assert [len(r["samples"]) for r in log] == [2, 1, 1]
    assert summary["extra_samples_stopped"] == "daily_quota"


def test_extra_samples_use_their_own_cache_entries(tmp_path):
    go(tmp_path, [OK] * 6, samples=2)
    client, summary, _, _ = go(tmp_path, [], samples=2)
    assert summary["api_calls"] == 0 and summary["cache_hits"] == 6
