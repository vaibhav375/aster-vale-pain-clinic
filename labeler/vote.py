"""Majority vote over several evidence samples for one call (self-consistency). No labels are involved:
the voted evidence goes through the same Python rules as a single sample would.

- Plain fields (bools and single codes): the most common value; a tie keeps the earliest sample's value.
- Lists (blockers, invalid reasons): an item stays only if more than half of the samples list it.
- Grouped facts (appointment, callback, consultation day): voted as one unit, so a callback's day and time
  always come from the same sample. Its cite is taken from the first sample that has the winning unit.
- Cites for a voted code (blocker, refusal, invalid reason) come from the first sample that agrees with the vote,
  so every cite is a real quote some sample made.
"""
import json
from collections import Counter

from labeler.schema import Evidence

SCALARS = ("refusal", "meaningful_conversation", "primary_blocker", "next_step", "real_need", "readiness_assessable",
           "curiosity_only", "deferral_over_30_days", "consultation_commitment", "vague_postponement")
LISTS = ("invalid_reasons", "unresolved_blockers")
UNITS = ("appointment", "callback", "consultation_when")
CITE_FOR = {"blocker_cite": "primary_blocker", "refusal_cite": "refusal", "invalid_cite": "invalid_reasons"}


def _mode(values: list):
    counts = Counter(values)
    top = max(counts.values())
    return next(v for v in values if counts[v] == top)  # earliest sample wins a tie


def _key(unit) -> str:
    d = unit if isinstance(unit, dict) else dict(unit)
    return json.dumps({k: v for k, v in d.items() if k != "cite"}, sort_keys=True)


def vote_evidence(samples: list[Evidence]) -> Evidence:
    if len(samples) == 1:
        return samples[0]
    dumps = [s.model_dump() for s in samples]
    out = dict(dumps[0])
    for f in SCALARS:
        out[f] = _mode([d[f] for d in dumps])
    for f in LISTS:
        seen = [x for d in dumps for x in d[f]]
        out[f] = [x for x in dict.fromkeys(seen) if sum(x in d[f] for d in dumps) * 2 > len(dumps)]
    for f in UNITS:
        win = _mode([_key(d[f]) for d in dumps])
        out[f] = next(d[f] for d in dumps if _key(d[f]) == win)
    for cite, src in CITE_FOR.items():
        out[cite] = next((d[cite] for d in dumps if d[src] == out[src]), dumps[0][cite])
    return Evidence.model_validate(out)
