import pytest

from labeler.io import read_inputs, write_jsonl

GOOD = '{"transcript_id":"A","call_started_at":"2026-11-09T14:00:00+05:30","timezone":"Asia/Kolkata","transcript":"Agent: Hi"}'


def test_read_inputs_drops_gold_fields(tmp_path):
    p = tmp_path / "in.jsonl"
    p.write_text('{"transcript_id":"A","call_started_at":"2026-11-09T14:00:00+05:30","timezone":"Asia/Kolkata","transcript":"Agent: Hi","disposition":"X"}\n')
    assert read_inputs(str(p)) == [{"transcript_id": "A", "call_started_at": "2026-11-09T14:00:00+05:30", "timezone": "Asia/Kolkata", "transcript": "Agent: Hi"}]


@pytest.mark.parametrize("line,msg", [
    ('{"transcript_id":"A"}', "missing"),
    ('not json', "line 1"),
    ('{"transcript_id":"A","call_started_at":"yesterday","timezone":"Asia/Kolkata","transcript":""}', "call_started_at"),
    ('{"transcript_id":"A","call_started_at":"2026-11-09T14:00:00+05:30","timezone":"Asia/Kolkata","transcript":5}', "text"),
])
def test_read_inputs_rejects_bad_lines(tmp_path, line, msg):
    p = tmp_path / "in.jsonl"
    p.write_text(line + "\n")
    with pytest.raises(ValueError, match=msg):
        read_inputs(str(p))


def test_read_inputs_rejects_duplicate_ids(tmp_path):
    p = tmp_path / "in.jsonl"
    p.write_text(GOOD + "\n" + GOOD + "\n")
    with pytest.raises(ValueError, match="duplicate"):
        read_inputs(str(p))


def test_write_jsonl_null_is_json_null(tmp_path):
    write_jsonl(str(tmp_path / "o.jsonl"), [{"transcript_id": "A", "next_call_at": None}])
    assert '"next_call_at": null' in (tmp_path / "o.jsonl").read_text()


def test_utf8_bom_is_accepted(tmp_path):   # review: spreadsheet exports add a BOM; it aborted the whole run
    p = tmp_path / "in.jsonl"
    p.write_bytes(b"\xef\xbb\xbf" + b'{"transcript_id": "A", "call_started_at": "2026-11-09T14:00:00+05:30", "timezone": "Asia/Kolkata", "transcript": "x"}\n')
    assert read_inputs(str(p))[0]["transcript_id"] == "A"


def test_null_transcript_is_an_empty_call(tmp_path):
    p = tmp_path / "in.jsonl"
    p.write_text('{"transcript_id":"A","call_started_at":"2026-11-09T14:00:00+05:30","timezone":"Asia/Kolkata","transcript":null}\n')
    assert read_inputs(str(p))[0]["transcript"] == ""
