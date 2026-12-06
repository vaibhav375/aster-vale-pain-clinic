import json

import groq

from labeler import pipeline
from labeler.io import OUTPUT_FIELDS, write_jsonl
from labeler.pipeline import build_messages, load_prompt, run
from labeler.preprocess import estimate_tokens
from labeler.rules import validate_output
from labeler.schema import Cite, DirectLabels, EvidenceWithDirect
from tests.factories import EV
from tests.test_llm import FakeClient, http_error

RECS = [{"transcript_id": f"T{i}", "call_started_at": "2026-11-09T14:00:00+05:30", "timezone": "Asia/Kolkata",
         "transcript": f"Agent: Hello, this is Aster Vale.\nCustomer: I have knee pain {i}."} for i in range(1, 4)]
OK = (EV().model_dump_json(), "stop")


def go(tmp_path, script, **kw):
    write_jsonl(str(tmp_path / "in.jsonl"), RECS)
    client = FakeClient(script)
    summary = run(str(tmp_path / "in.jsonl"), str(tmp_path / "out.jsonl"), client=client,
                  cache_dir=str(tmp_path / "cache"), tpm=10**9, **kw)
    out = [json.loads(l) for l in open(tmp_path / "out.jsonl")]
    log = [json.loads(l) for l in open(tmp_path / "out.log.jsonl")]
    return client, summary, out, log


def test_run_writes_exact_keys_in_order(tmp_path):
    _, summary, out, _ = go(tmp_path, [OK] * 3)
    assert [r["transcript_id"] for r in out] == ["T1", "T2", "T3"]
    for r in out:
        assert tuple(r) == OUTPUT_FIELDS
        validate_output(r)
    assert summary["records"] == 3 and summary["api_calls"] == 3


def test_daily_quota_mid_run_writes_all_records(tmp_path):
    client, summary, out, log = go(tmp_path, [OK, http_error(groq.RateLimitError, 429, "3600")])
    assert len(out) == 3 and len(client.calls) == 2
    assert [r["fallback_reason"] for r in log] == [None, "daily_quota", "daily_quota"]
    assert summary["fallbacks"] == {"daily_quota": 2}


def test_bad_cites_are_logged_not_fatal(tmp_path):
    bad = EV(refusal_cite=Cite(quote="never said this", turn=999)).model_dump_json()
    _, _, out, log = go(tmp_path, [(bad, "stop")] + [OK] * 2)
    validate_output(out[0])
    assert log[0]["unverified_cites"] == ["refusal_cite"] and log[1]["unverified_cites"] == []


def test_unexpected_error_becomes_fallback(tmp_path, monkeypatch):
    real, n = pipeline.label, {"i": 0}

    def flaky(ev, start):
        n["i"] += 1
        if n["i"] == 2:
            raise RuntimeError("boom")
        return real(ev, start)

    monkeypatch.setattr(pipeline, "label", flaky)
    _, _, out, log = go(tmp_path, [OK] * 3)
    assert log[1]["fallback_reason"].startswith("error:") and log[0]["fallback_reason"] is None
    assert out[1]["sub_disposition"] == "Travel Constraint" and out[1]["next_call_at"] == "2026-11-12T11:00:00+05:30"


def test_user_message_has_header_and_numbered_turns():
    sys_, tmpl, ver = load_prompt()
    m = build_messages(RECS[0], sys_, tmpl)
    assert "2026-11-09T14:00:00+05:30 (Monday)" in m[1]["content"] and "[1] A:" in m[1]["content"] and ver.startswith("v")


def test_system_prompt_size():
    # carries the JSON output spec in json_object mode; v8+ adds the blocker timeline (2100 + 3300-token transcript fits one request)
    assert estimate_tokens(load_prompt()[0]) <= 2100


def test_direct_flag_logs_direct_labels(tmp_path):
    dl = DirectLabels(disposition="Follow-up Required", sub_disposition="Further Discussion", lead_quality="Medium",
                      next_call_at="null")
    body = EvidenceWithDirect(**EV().model_dump(), direct_labels=dl).model_dump_json()
    _, _, out, log = go(tmp_path, [(body, "stop")] * 3, direct=True)
    assert log[0]["direct_labels"]["sub_disposition"] == "Further Discussion"
    validate_output(out[0])


def test_cache_hits_skip_api_on_rerun(tmp_path):
    go(tmp_path, [OK] * 3)
    client, summary, _, log = go(tmp_path, [])
    assert len(client.calls) == 0 and summary["cache_hits"] == 3 and all(r["cached"] for r in log)


def test_json_object_direct_run_asks_for_direct_labels(tmp_path):
    dl = DirectLabels(disposition="Follow-up Required", sub_disposition="Further Discussion", lead_quality="Medium",
                      next_call_at="null")
    body = EvidenceWithDirect(**EV().model_dump(), direct_labels=dl).model_dump_json()
    client, _, _, log = go(tmp_path, [(body, "stop")] * 3, direct=True, mode="json_object")
    assert '"direct_labels"' in client.calls[0]["messages"][0]["content"]
    assert client.calls[0]["response_format"] == {"type": "json_object"} and log[0]["direct_labels"]


def test_plain_run_has_no_direct_spec(tmp_path):
    client, _, _, _ = go(tmp_path, [OK] * 3, mode="json_object")
    assert '"direct_labels"' not in client.calls[0]["messages"][0]["content"]


def test_mode_change_does_not_reuse_cache(tmp_path):
    go(tmp_path, [OK] * 3, mode="strict")
    client, _, _, _ = go(tmp_path, [OK] * 3, mode="json_object")
    assert len(client.calls) == 3


def test_failed_call_still_counts_its_tokens(tmp_path):
    client, summary, _, log = go(tmp_path, [("{bad", "stop"), ("{bad", "stop"), OK, OK])
    assert log[0]["fallback_reason"].startswith("llm_error") and log[0]["attempts"] == 2
    assert log[0]["usage"]["prompt_tokens"] == 200 and summary["prompt_tokens"] == 400


def test_reask_reason_is_logged(tmp_path):
    _, _, _, log = go(tmp_path, [("{bad", "stop"), OK, OK, OK])
    assert log[0]["attempts"] == 2 and "line 1" in log[0]["reask_error"] and log[1]["reask_error"] is None



def test_default_mode_is_json_object(monkeypatch):
    import inspect
    import label_calls
    from labeler.pipeline import run
    seen = {}
    monkeypatch.setattr(label_calls, "run", lambda *a, **kw: seen.update(kw) or {})
    label_calls.main(["in.jsonl", "out.jsonl"])
    assert seen["mode"] == "json_object" and seen["reasoning_effort"] == "medium" and seen["max_completion_tokens"] == 2500
    assert inspect.signature(run).parameters["mode"].default == "json_object"


def test_reasoning_effort_reaches_the_api_and_the_cache_key(tmp_path):
    client, _, _, _ = go(tmp_path, [OK] * 3, reasoning_effort="low")
    assert {c["reasoning_effort"] for c in client.calls} == {"low"}
    client, _, _, _ = go(tmp_path, [OK] * 3)  # default effort: cache from the low run must not be reused
    assert len(client.calls) == 3 and {c["reasoning_effort"] for c in client.calls} == {"medium"}


def test_summary_projects_counted_tokens(tmp_path):
    _, summary, _, _ = go(tmp_path, [OK] * 3)
    assert summary["projected_counted_per_50"] == (100 - 40 + 20) * 50  # cached tokens do not count toward Groq limits


TWO_OPEN = json.dumps({**EV().model_dump(), "reasons": [
    {"blocker": "travel_constraint", "turn": 1, "status": "open", "called_main": False},
    {"blocker": "family_discussion", "turn": 2, "status": "open", "called_main": False}]})


def B(main):
    return json.dumps({"main": main, "turn": 1, "quote": "I knee pain"}), "stop"


def test_blocker_pass_off_keeps_the_rule_pick(tmp_path):
    _, summary, out, log = go(tmp_path, [(TWO_OPEN, "stop"), OK, OK])
    assert out[0]["sub_disposition"] == "Family Discussion" and "blocker_pass" not in log[0]  # raised last


def test_blocker_pass_majority_overrides_the_rule_pick(tmp_path):
    client, summary, out, log = go(tmp_path, [(TWO_OPEN, "stop"), OK, OK] + [B("travel_constraint")] * 2
                                   + [B("family_discussion")], blocker_samples=3)
    assert out[0]["sub_disposition"] == "Travel Constraint" and log[0]["blocker_pass"]["main"] == "travel_constraint"
    assert summary["blocker_pass_records"] == 1 and len(client.calls) == 6
    assert "Candidates:" in client.calls[3]["messages"][1]["content"]


def test_blocker_pass_tie_or_split_keeps_the_rule_pick(tmp_path):
    _, _, out, log = go(tmp_path, [(TWO_OPEN, "stop"), OK, OK, B("tie"), B("travel_constraint"),
                                   B("family_discussion")], blocker_samples=3)
    assert out[0]["sub_disposition"] == "Family Discussion" and log[0]["blocker_pass"]["main"] is None


def test_blocker_pass_answer_outside_the_candidates_is_reasked(tmp_path):
    client, _, out, _ = go(tmp_path, [(TWO_OPEN, "stop"), OK, OK, B("cost_concern")] + [B("travel_constraint")] * 3,
                           blocker_samples=3)
    assert out[0]["sub_disposition"] == "Travel Constraint" and len(client.calls) == 7


def test_blocker_pass_failed_sample_does_not_lose_the_record(tmp_path):
    _, _, out, log = go(tmp_path, [(TWO_OPEN, "stop"), OK, OK, http_error(groq.BadRequestError, 413),
                                   B("travel_constraint"), B("travel_constraint")], blocker_samples=3)
    assert out[0]["sub_disposition"] == "Travel Constraint" and len(log[0]["blocker_pass"]["answers"]) == 2


def test_blocker_pass_replays_in_verify_run(tmp_path):
    import verify_run
    _, _, out, log = go(tmp_path, [(TWO_OPEN, "stop"), OK, OK] + [B("travel_constraint")] * 3, blocker_samples=3)
    assert verify_run.verify(out, log, RECS)["replay_mismatch"] == []
