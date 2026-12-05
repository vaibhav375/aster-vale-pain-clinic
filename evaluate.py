"""Score predictions against the 50 gold calls, make the dev/holdout split, check output files.

  evaluate.py PRED [--ids all|dev|holdout] [--log PRED.log.jsonl]
  evaluate.py --make-split
  evaluate.py --print-ids dev|holdout [--first N] [--skip K]
  evaluate.py --check PRED --input data/input_50.jsonl
"""
import argparse
import collections
import json
import random
import sys

from labeler.io import read_inputs
from labeler.rules import label, validate_output
from labeler.schema import Evidence
from labeler.when import to_ist

GOLD, SPLIT = "data/labeled.jsonl", "data/split.json"
FIELDS = ("disposition", "sub_disposition", "lead_quality", "next_call_at")
WEIGHTS = {"disposition": 15, "sub_disposition": 20, "lead_quality": 15, "next_call_at": 20}


def load_jsonl(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def _hits(p: dict, g: dict) -> dict:
    d = p.get("disposition") == g["disposition"]
    return {"disposition": d,
            "sub_disposition": d and p.get("sub_disposition") == g["sub_disposition"],  # needs the right parent
            "lead_quality": p.get("lead_quality") == g["lead_quality"],
            "next_call_at": p.get("next_call_at") == g["next_call_at"]}


def score(preds: list[dict], gold: list[dict]) -> dict:
    counts = collections.Counter(p.get("transcript_id") for p in preds)
    gold_ids = {g["transcript_id"] for g in gold}
    by_id = {p["transcript_id"]: p for p in preds if counts[p.get("transcript_id")] == 1}
    tot = collections.Counter()
    for g in gold:
        p = by_id.get(g["transcript_id"])
        h = _hits(p, g) if p else dict.fromkeys(FIELDS, False)
        tot.update(k for k, v in h.items() if v)
        tot["exact_match"] += all(h.values())
    n = len(gold)
    s = {k: round(tot[k] / n, 4) for k in (*FIELDS, "exact_match")}
    s["weighted_70"] = round(sum(WEIGHTS[k] * tot[k] / n for k in FIELDS), 2)
    s.update(n=n,
             missing=sorted(gold_ids - set(counts)),
             duplicate=sorted(i for i, c in counts.items() if c > 1),
             extra=sorted(set(counts) - gold_ids))
    return s


def baselines(gold: list[dict]) -> dict:
    n = len(gold)
    lq = {"Appointment Scheduled": "High", "Follow-up Required": "Medium", "Not Interested": "Low",
          "Invalid Lead": "Not Qualified", "Unable to Assess": "Not Assessable"}
    return {
        "always_follow_up": round(sum(g["disposition"] == "Follow-up Required" for g in gold) / n, 4),
        "always_travel_constraint": round(sum(g["sub_disposition"] == "Travel Constraint" for g in gold) / n, 4),
        "always_medium": round(sum(g["lead_quality"] == "Medium" for g in gold) / n, 4),
        "lead_from_disposition": round(sum(lq[g["disposition"]] == g["lead_quality"] for g in gold) / n, 4),
    }


def make_split(gold: list[dict], seed: int = 7, holdout: int = 15) -> dict:
    strata = collections.defaultdict(list)
    for g in gold:
        strata[g["disposition"]].append(g["transcript_id"])
    quota = {k: holdout * len(v) / len(gold) for k, v in strata.items()}
    take = {k: int(q) for k, q in quota.items()}
    for k in sorted(quota, key=lambda k: (-(quota[k] - take[k]), k))[: holdout - sum(take.values())]:
        take[k] += 1  # largest remainder
    rng = random.Random(seed)
    hold = set()
    for k in sorted(strata):
        hold |= set(rng.sample(sorted(strata[k]), take[k]))
    ids = [g["transcript_id"] for g in gold]
    return {"dev": sorted(i for i in ids if i not in hold), "holdout": sorted(hold)}


def check_predictions(preds: list[dict], input_ids: list[str]) -> list[str]:
    errs = []
    for i, p in enumerate(preds, 1):
        try:
            validate_output(p)
        except ValueError as e:
            errs.append(f"record {i} ({p.get('transcript_id')}): {e}")
    counts = collections.Counter(p.get("transcript_id") for p in preds)
    want = set(input_ids)
    errs += [f"missing id {i}" for i in sorted(want - set(counts))]
    errs += [f"duplicate id {i}" for i, c in sorted(counts.items()) if c > 1]
    errs += [f"extra id {i}" for i in sorted(set(counts) - want, key=str)]
    return errs


def compare_direct(log_rows: list[dict], gold: list[dict]) -> dict:
    g_by = {g["transcript_id"]: g for g in gold}
    hits = {f: collections.Counter() for f in FIELDS}
    n = 0
    for r in log_rows:
        g = g_by.get(r.get("transcript_id"))
        if not (g and r.get("evidence") and r.get("direct_labels")):
            continue
        n += 1
        ev = {k: v for k, v in r["evidence"].items() if k != "direct_labels"}
        rules = label(Evidence.model_validate(ev), to_ist(g["call_started_at"]))
        direct = dict(r["direct_labels"])
        direct["next_call_at"] = None if direct["next_call_at"] in ("null", "", None) else direct["next_call_at"]
        for name, pred in (("rules", rules), ("direct", direct)):
            for f, ok in _hits(pred, g).items():
                hits[f][name] += ok
    return {f: {"rules": round(hits[f]["rules"] / n, 4) if n else 0.0,
                "direct": round(hits[f]["direct"] / n, 4) if n else 0.0, "n": n} for f in FIELDS}


def _subset(rows, ids):
    return [r for r in rows if r["transcript_id"] in ids]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pred", nargs="?")
    ap.add_argument("--ids", choices=("all", "dev", "holdout"), default="all")
    ap.add_argument("--log")
    ap.add_argument("--make-split", action="store_true")
    ap.add_argument("--print-ids", choices=("dev", "holdout"))
    ap.add_argument("--first", type=int)
    ap.add_argument("--skip", type=int, default=0)
    ap.add_argument("--check")
    ap.add_argument("--input", default="data/input_50.jsonl")
    a = ap.parse_args(argv)

    if a.make_split:
        sp = make_split(load_jsonl(GOLD))
        with open(SPLIT, "w") as f:
            json.dump(sp, f, indent=1)
        print(f"{SPLIT}: {len(sp['dev'])} dev, {len(sp['holdout'])} holdout")
        return 0
    if a.print_ids:
        ids = json.load(open(SPLIT))[a.print_ids][a.skip:]
        print(",".join(ids[: a.first] if a.first else ids))
        return 0
    if a.check:
        errs = check_predictions(load_jsonl(a.check), [r["transcript_id"] for r in read_inputs(a.input)])
        print("\n".join(errs) or f"{a.check}: OK")
        return 1 if errs else 0
    if not a.pred:
        ap.error("PRED is required")

    gold = load_jsonl(GOLD)
    if a.ids != "all":
        gold = _subset(gold, set(json.load(open(SPLIT))[a.ids]))
    ids = {g["transcript_id"] for g in gold}
    s = score(_subset(load_jsonl(a.pred), ids), gold)
    print(f"{a.pred} on {a.ids} (n={s['n']})")
    for k in (*FIELDS, "exact_match", "weighted_70"):
        print(f"  {k:<16} {s[k]}")
    print("  baselines       ", baselines(gold))
    for k in ("missing", "duplicate", "extra"):
        if s[k]:
            print(f"  {k}: {s[k]}")
    if a.log:
        print("  rules vs direct ", compare_direct(_subset(load_jsonl(a.log), ids), gold))
    return 0


if __name__ == "__main__":
    sys.exit(main())
