"""Check a finished run for bad output and unsupported (hallucinated) evidence. Uses no API calls and no gold labels.

  verify_run.py runs/final.jsonl [--log runs/final.log.jsonl] [--input data/input_50.jsonl]

Hard failures (exit 1): output format or IDs wrong; a label that the rules do not reproduce from the logged evidence;
logged evidence that a fresh majority vote over the logged samples does not reproduce.
Review flags (exit 0): fallbacks; a cited quote that is not in the transcript or not at its turn; a label-driving claim
(booking, callback time, main blocker) with no quote; a callback time whose day or hour words are not near its quote.
"""
import argparse
import collections
import json
import re
import sys
from pathlib import Path

from evaluate import check_predictions, load_jsonl
from labeler.callback import valid_callback_time
from labeler.io import read_inputs
from labeler.preprocess import parse_turns
from labeler.rules import label
from labeler import blocker
from labeler.schema import Evidence, parse_evidence
from labeler.vote import vote_evidence
from labeler.when import to_ist

CITES = ("appointment.cite", "blocker_cite", "callback.cite")
DAY_WORDS = {"today": ("today", "aaj", "this evening", "this morning", "this afternoon", "tonight", "now"), "tomorrow": ("tomorrow", "kal"), "day_after": ("day after", "parso"),
             "next_month": ("month",)}
WEEKDAY_WORDS = {"mon": "monday", "tue": "tuesday", "wed": "wednesday", "thu": "thursday", "fri": "friday",
                 "sat": "saturday", "sun": "sunday"}
NUM_WORDS = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
             "seventeen eighteen nineteen twenty").split()


def norm(s: str) -> str:
    return " ".join(re.sub(r"[^0-9a-z]+", " ", s.lower()).split())


def _get(ev: Evidence, dotted: str):
    for part in dotted.split("."):
        ev = getattr(ev, part)
    return ev


def _covered(quote: str, text: str) -> bool:
    """Verbatim, or a lightly trimmed quote: at least 80% of its words occur in the text."""
    if quote in text:
        return True
    words, have = quote.split(), collections.Counter(text.split())
    hit = sum(min(n, have[w]) for w, n in collections.Counter(words).items())
    return len(words) >= 4 and hit >= 0.8 * len(words)


def cite_problems(ev: Evidence, turns) -> list[str]:
    by_turn = {t.turn: norm(t.text) for t in turns}
    out = []
    for name in CITES:
        c = _get(ev, name)
        q = norm(c.quote)
        if not q:
            continue
        if any(_covered(q, by_turn.get(c.turn + d, "")) for d in (-1, 0, 1)):
            continue
        if any(_covered(q, text) for text in by_turn.values()):
            out.append(f"{name}: quote is real but not at turn {c.turn}")
        else:
            out.append(f"{name}: quote not in transcript")
    return out


def _num(n: int) -> list[str]:
    return [str(n)] + ([NUM_WORDS[n]] if 0 <= n < len(NUM_WORDS) else [])


def time_words(when) -> list[list[str]]:
    """Each inner list is one stated time part; at least one of its spellings should be in the text."""
    # Only the date part the resolver uses (its order: relative, day_ref, weekday, day of month); extra parts are ignored.
    parts = []
    if when.relative_unit != "none":
        parts.append(_num(when.relative_amount) if when.relative_amount >= 0 else ["a", "an", "few"])
    elif when.day_ref != "none":
        parts.append(list(DAY_WORDS[when.day_ref]))
    elif when.weekday != "none":
        parts.append([WEEKDAY_WORDS[when.weekday], when.weekday])
    elif when.day_of_month > 0:
        parts.append(_num(when.day_of_month))
    if when.hour >= 0:
        parts.append(_num(when.hour))
    return parts


def time_supported(ev: Evidence, turns) -> bool:
    turn = ev.callback.cite.turn
    near = " " + " ".join(norm(t.text) for t in turns if turn - 3 <= t.turn <= turn + 1) + " "
    return all(any(re.search(rf"(?<![0-9a-z]){re.escape(w)}(st|nd|rd|th|s)?(?![0-9a-z])", near) for w in spellings)
               for spellings in time_words(ev.callback.when))


def verify(preds: list[dict], log_rows: list[dict], recs: list[dict]) -> dict:
    by_id = {r["transcript_id"]: r for r in recs}
    log_by = {r["transcript_id"]: r for r in log_rows}
    report = {"format_errors": check_predictions(preds, list(by_id)), "replay_mismatch": [], "fallbacks": [],
              "flags": {}}
    for p in preds:
        tid = p.get("transcript_id")
        row, rec = log_by.get(tid), by_id.get(tid)
        if not (row and rec):
            continue
        if row.get("fallback_reason"):
            report["fallbacks"].append(f"{tid}: {row['fallback_reason'][:120]}")
            continue
        start, turns = to_ist(rec["call_started_at"]), parse_turns(rec["transcript"])
        ev = Evidence.model_validate({k: v for k, v in row["evidence"].items() if k != "direct_labels"})
        want = {"transcript_id": tid, **label(blocker.apply(ev, row.get("blocker_pass")), start)}
        if want != p:
            report["replay_mismatch"].append(f"{tid}: output {p} != rules {want}")
        if len(row.get("samples") or []) > 1:
            voted = vote_evidence([parse_evidence(json.dumps({k: v for k, v in x.items() if k != "direct_labels"}), False)
                                  for x in row["samples"]])
            if voted != ev:
                report["replay_mismatch"].append(f"{tid}: logged evidence != vote over its {len(row['samples'])} samples")
        flags = cite_problems(ev, turns)
        if p["disposition"] == "Appointment Scheduled" and not ev.appointment.cite.quote:
            flags.append("booking with no quote")
        if p["sub_disposition"].lower().replace(" ", "_") == ev.primary_blocker and not ev.blocker_cite.quote:
            flags.append("main blocker with no quote")
        if valid_callback_time(ev, start) and p["next_call_at"]:
            if not ev.callback.cite.quote:
                flags.append("callback time with no quote")
            elif not time_supported(ev, turns):
                flags.append(f"callback time words not near turn {ev.callback.cite.turn}")
        if flags:
            report["flags"][tid] = flags
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pred")
    ap.add_argument("--log")
    ap.add_argument("--input", default="data/input_50.jsonl")
    a = ap.parse_args(argv)
    p = Path(a.pred)
    log = a.log or str(p.with_name(p.stem + ".log.jsonl"))
    r = verify(load_jsonl(a.pred), load_jsonl(log), read_inputs(a.input))
    print(f"{a.pred}: {len(r['format_errors'])} format errors, {len(r['replay_mismatch'])} replay mismatches, "
          f"{len(r['fallbacks'])} fallbacks, {len(r['flags'])} records flagged for review")
    for k in ("format_errors", "replay_mismatch", "fallbacks"):
        for line in r[k]:
            print(f"  {k}: {line}")
    for tid, fl in sorted(r["flags"].items()):
        print(f"  review {tid}: {'; '.join(fl)}")
    return 1 if r["format_errors"] or r["replay_mismatch"] else 0


if __name__ == "__main__":
    sys.exit(main())
