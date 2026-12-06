import json

import pytest

from labeler.schema import parse_evidence, strict_schema
from tests.factories import EV


def walk(node):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from walk(v)


def test_strict_schema_is_groq_strict_ready():
    s = strict_schema(direct=False)["schema"]
    text = json.dumps(s)
    assert "$defs" not in text and "$ref" not in text and '"title"' not in text
    for d in walk(s):
        if d.get("type") == "object":
            assert d["additionalProperties"] is False and set(d["required"]) == set(d["properties"])


def test_direct_schema_adds_direct_labels():
    assert "direct_labels" in strict_schema(direct=True)["schema"]["properties"]
    assert "direct_labels" not in strict_schema(direct=False)["schema"]["properties"]


def test_parse_evidence_roundtrip():
    ev = EV(unresolved_blockers=["cost_concern"])
    assert parse_evidence(ev.model_dump_json(), direct=False) == ev


def test_parse_evidence_rejects_bad_enum():
    bad = EV().model_dump()
    bad["refusal"] = "maybe"
    with pytest.raises(ValueError):
        parse_evidence(json.dumps(bad), direct=False)


def test_parse_evidence_fills_omitted_keys_with_neutral_values():
    ev = parse_evidence('{"next_step": "vague_deferral", "real_need": true, "callback": {"status": "agreed", "when": {"hour": 4}}}', direct=False)
    assert ev.next_step == "vague_deferral" and ev.real_need is True
    assert ev.meaningful_conversation is False and ev.invalid_reasons == [] and ev.refusal == "none"
    assert ev.callback.status == "agreed" and ev.callback.when.hour == 4 and ev.callback.when.day_ref == "none"
    assert ev.consultation_when.minute == -1 and ev.callback.cite.quote == ""


def test_parse_evidence_null_means_neutral():
    ev = parse_evidence('{"refusal": null, "blocker_cite": null, "next_step": "further_discussion"}', direct=False)
    assert ev.refusal == "none" and ev.blocker_cite.turn == -1


def test_parse_evidence_still_requires_direct_labels_when_direct():
    with pytest.raises(ValueError):
        parse_evidence('{"next_step": "further_discussion"}', direct=True)


def test_parse_evidence_rejects_empty_object():
    with pytest.raises(ValueError):
        parse_evidence("{}", direct=False)


def test_direct_labels_accept_json_null_next_call_at():
    body = {**EV().model_dump(), "direct_labels": {"disposition": "Follow-up Required", "sub_disposition": "Further Discussion",
                                                   "lead_quality": "Medium", "next_call_at": None}}
    assert parse_evidence(json.dumps(body), direct=True).direct_labels.next_call_at is None


def test_stray_cite_keys_are_dropped_not_fatal():   # AVT-027/040 round 2: an invented "next_step_cite" cost a re-ask or a fallback
    ev = parse_evidence('{"next_step": "specific_callback", "next_step_cite": {"quote": "x", "turn": 3}}', direct=False)
    assert ev.next_step == "specific_callback"


def test_other_unknown_keys_still_fail():
    with pytest.raises(ValueError):
        parse_evidence('{"next_step": "further_discussion", "appointment_confirmed": true}', direct=False)


def test_cite_turn_given_as_list_is_unwrapped():   # AVT-028 v5 probe: "turn": [65] cost a re-ask
    ev = parse_evidence('{"next_step": "further_discussion", "blocker_cite": {"quote": "x", "turn": [65]},'
                        ' "callback": {"cite": {"quote": "y", "turn": []}}}', direct=False)
    assert ev.blocker_cite.turn == 65 and ev.callback.cite.turn == -1


def test_enum_spelling_drift_is_normalised():   # review: "sunday" failed the record twice and forced a fallback
    ev = parse_evidence('{"meaningful_conversation": true, "consultation_when": {"weekday": "Sunday"}, '
                        '"callback": {"status": "Agreed", "when": {"weekday": "wednesday"}}}', direct=False)
    assert ev.consultation_when.weekday == "sun" and ev.callback.status == "agreed" and ev.callback.when.weekday == "wed"


from labeler.schema import blockers_from_reasons  # noqa: E402


def R(b, turn, status="open", main=False):
    return {"blocker": b, "turn": turn, "status": status, "called_main": main}


def test_the_open_reason_raised_last_is_primary():   # AVT-034/043: "far" early, "I'll talk at home" at the end
    assert blockers_from_reasons([R("travel_constraint", 40), R("family_discussion", 55)]) == (
        ["travel_constraint", "family_discussion"], "family_discussion")


def test_answered_and_dropped_reasons_are_not_blockers():
    assert blockers_from_reasons([R("cost_concern", 30, "answered"), R("travel_constraint", 50, "dropped")]) == ([], "none")


def test_a_reason_called_main_beats_a_later_one():
    assert blockers_from_reasons([R("cost_concern", 20, main=True), R("family_discussion", 60)])[1] == "cost_concern"


def test_equal_turns_use_the_workbook_order():   # Family, Cost, Travel, Current Treatment, Treatment Concern
    assert blockers_from_reasons([R("travel_constraint", 50), R("cost_concern", 50)])[1] == "cost_concern"


def test_a_blocker_raised_twice_uses_its_last_turn():
    assert blockers_from_reasons([R("travel_constraint", 10), R("cost_concern", 30), R("travel_constraint", 60)])[1] == "travel_constraint"


def test_parse_derives_blocker_fields_from_reasons():
    raw = json.dumps({"meaningful_conversation": True,
                      "reasons": [{"blocker": "travel_constraint", "turn": 12}, {"blocker": "family_discussion", "turn": 40}],
                      "unresolved_blockers": ["cost_concern"], "primary_blocker": "cost_concern"})
    ev = parse_evidence(raw, False)
    assert (ev.unresolved_blockers, ev.primary_blocker) == (["travel_constraint", "family_discussion"], "family_discussion")
    assert ev.reasons[0].status == "open" and ev.reasons[0].called_main is False   # omitted keys mean open / false


def test_parse_without_reasons_keeps_the_old_blocker_fields():   # v7-and-earlier cache entries
    raw = json.dumps({"unresolved_blockers": ["cost_concern"], "primary_blocker": "cost_concern"})
    ev = parse_evidence(raw, False)
    assert (ev.unresolved_blockers, ev.primary_blocker, ev.reasons) == (["cost_concern"], "cost_concern", [])
