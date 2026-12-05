import json

from evaluate import baselines, check_predictions, compare_direct, make_split, score
from tests.factories import EV

G = [{"transcript_id": "A", "disposition": "Follow-up Required", "sub_disposition": "Cost Concern", "lead_quality": "Medium", "next_call_at": "2026-11-12T11:00:00+05:30"},
     {"transcript_id": "B", "disposition": "Appointment Scheduled", "sub_disposition": "Clinic Visit", "lead_quality": "High", "next_call_at": None}]
def test_perfect():               s = score(G, G); assert s["weighted_70"] == 70.0 and s["exact_match"] == 1.0
def test_sub_needs_parent():
    p = [dict(G[0], disposition="Not Interested"), G[1]]
    assert score(p, G)["sub_disposition"] == 0.5
def test_missing_duplicate_extra():
    s = score([G[0], G[0], dict(G[1], transcript_id="Z")], G)
    assert s["duplicate"] == ["A"] and s["missing"] == ["B"] and s["extra"] == ["Z"] and s["disposition"] == 0.0
def test_string_null_is_wrong():  assert score([G[0], dict(G[1], next_call_at="null")], G)["next_call_at"] == 0.5
def test_split_on_real_gold():
    gold = [json.loads(l) for l in open("data/labeled.jsonl")]
    sp = make_split(gold)
    assert len(sp["dev"]) == 35 and len(sp["holdout"]) == 15 and not set(sp["dev"]) & set(sp["holdout"])
    assert make_split(gold) == sp
def test_baselines_on_real_gold():
    b = baselines([json.loads(l) for l in open("data/labeled.jsonl")])
    assert (b["always_follow_up"], b["always_travel_constraint"], b["always_medium"], b["lead_from_disposition"]) == (0.72, 0.28, 0.66, 0.94)


def test_check_predictions_reports_bad_and_missing():
    errs = check_predictions([dict(G[0], next_call_at="null")], ["A", "B"])
    assert any("next_call_at" in e for e in errs) and any("missing" in e and "B" in e for e in errs)


def test_compare_direct_recomputes_rules_from_evidence():
    gold = [dict(G[0], call_started_at="2026-11-09T14:00:00+05:30", sub_disposition="Further Discussion",
                 next_call_at="2026-11-10T11:00:00+05:30")]
    row = {"transcript_id": "A", "evidence": EV().model_dump(),
           "direct_labels": {"disposition": "Not Interested", "sub_disposition": "Explicit Refusal",
                             "lead_quality": "Low", "next_call_at": "null"}}
    c = compare_direct([row], gold)
    assert c["disposition"] == {"rules": 1.0, "direct": 0.0, "n": 1}
    assert c["next_call_at"] == {"rules": 1.0, "direct": 0.0, "n": 1}


def test_compare_direct_accepts_logged_evidence_with_direct_labels():
    gold = [dict(G[0], call_started_at="2026-11-09T14:00:00+05:30", sub_disposition="Further Discussion",
                 next_call_at="2026-11-10T11:00:00+05:30")]
    dl = {"disposition": "Follow-up Required", "sub_disposition": "Further Discussion", "lead_quality": "Medium", "next_call_at": "null"}
    row = {"transcript_id": "A", "evidence": {**EV().model_dump(), "direct_labels": dl}, "direct_labels": dl}
    assert compare_direct([row], gold)["disposition"]["rules"] == 1.0
