"""Evaluation only: Task 2 accuracy against an independent reference, with all cues and with cue types switched off.

  .venv/bin/python eval_gender.py gender/checked_reference.jsonl   # blind annotator + the 3 calls read by hand
  .venv/bin/python eval_gender.py gender/llm_reference.jsonl       # blind annotator alone
"""
import json
import math
import sys
from collections import Counter

import gender.score as gs
from labeler.io import read_inputs

CUES = ("address_cues", "kin_cues", "name_cues")
ABLATIONS = [("all cues", ()), ("no agent address", ("address_cues",)), ("no kin", ("kin_cues",)),
             ("no name", ("name_cues",)), ("agent address only", ("kin_cues", "name_cues")),
             ("kin only", ("address_cues", "name_cues")), ("name only", ("address_cues", "kin_cues"))]


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for k successes in n."""
    if not n:
        return 0.0, 0.0
    p, d = k / n, 1 + z * z / n
    c, h = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return round(c - h, 3), round(c + h, 3)


def kappa(pairs: list[tuple[str, str]]) -> float:
    """Cohen's kappa between two label lists."""
    n = len(pairs)
    po = sum(a == b for a, b in pairs) / n
    ca, cb = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / n / n
    return round((po - pe) / (1 - pe), 3) if pe < 1 else 1.0


def predict(recs: list[dict], off: tuple = ()) -> dict:
    orig = {k: getattr(gs, k) for k in CUES}
    try:
        for k in off:
            setattr(gs, k, lambda turns: [])
        return {r["transcript_id"]: gs.score_call(r["transcript"])["caller_gender"] for r in recs}
    finally:
        for k, f in orig.items():
            setattr(gs, k, f)


def main(argv=None) -> int:
    path = (sys.argv[1:] if argv is None else argv)[0]
    recs = list(read_inputs("data/input_50.jsonl"))
    ref = {json.loads(l)["transcript_id"]: json.loads(l)["gender"] for l in open(path, encoding="utf-8")}
    known = [t for t in ref if ref[t] != "Unknown"]
    print(f"reference: {len(known)} calls with a label, Unknown: {[t for t in ref if ref[t] == 'Unknown']}")
    for name, off in ABLATIONS:
        p = predict(recs, off)
        labelled = [t for t in known if p[t] != "Unknown"]
        right = sum(p[t] == ref[t] for t in labelled)
        wrong = [t for t in labelled if p[t] != ref[t]]
        print(f"{name:19s} coverage {len(labelled)}/{len(known)}  accuracy when it answers {right}/{len(labelled)} "
              f"95% CI {wilson(right, len(labelled))}  kappa {kappa([(p[t], ref[t]) for t in known])}"
              + (f"  wrong: {wrong}" if wrong else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
