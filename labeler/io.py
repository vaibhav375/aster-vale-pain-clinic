"""JSONL input/output. Only the four input fields ever leave this module."""
import json
import os
import tempfile
from datetime import datetime

INPUT_FIELDS = ("transcript_id", "call_started_at", "timezone", "transcript")
OUTPUT_FIELDS = ("transcript_id", "disposition", "sub_disposition", "lead_quality", "next_call_at")


def read_inputs(path: str) -> list[dict]:
    rows, seen = [], set()
    with open(path, encoding="utf-8-sig") as f:  # a BOM from spreadsheet exports is not an error
        for n, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                raw = json.loads(line)
            except json.JSONDecodeError as e:
                raise ValueError(f"line {n}: invalid JSON ({e.msg})") from None
            missing = [k for k in INPUT_FIELDS if k not in raw]
            if missing:
                raise ValueError(f"line {n}: missing field(s) {missing}")
            try:
                datetime.fromisoformat(raw["call_started_at"])
            except (TypeError, ValueError):
                raise ValueError(f"line {n}: unparseable call_started_at {raw['call_started_at']!r}") from None
            if raw["transcript"] is None:
                raw["transcript"] = ""  # a missing transcript is an empty call, not a crash
            elif not isinstance(raw["transcript"], str):
                raise ValueError(f"line {n}: transcript must be text")
            tid = raw["transcript_id"]
            if tid in seen:
                raise ValueError(f"line {n}: duplicate transcript_id {tid!r}")
            seen.add(tid)
            rows.append({k: raw[k] for k in INPUT_FIELDS})
    return rows


def write_jsonl(path: str, rows: list[dict]) -> None:
    d = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise
