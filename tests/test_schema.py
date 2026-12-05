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
