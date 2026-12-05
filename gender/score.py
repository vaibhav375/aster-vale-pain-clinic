"""Combine cues into a capped score (Female positive), with handoff segments and abstention."""
import re

from gender.cues import address_cues, kin_cues, name_cues
from labeler.preprocess import parse_turns

WEIGHTS = {"kin": 3.0, "name": 2.5, "address_many": 2.0, "address_few": 1.0, "address_many_n": 3,
           "strong_share": 0.8}
THRESHOLDS = {"high": 3.0, "medium": 1.5, "low": 0.75}
HANDOVER_AFTER = re.compile(r"\b(giv(?:e|ing) (?:the )?phone to|you (?:can )?talk to my (?:husband|wife|son|daughter))\b", re.I)
HANDOVER_AT = re.compile(r"\bI(?: am|'m) (?:his|her|\w+'s) \w+(?: \w+)? speaking\b", re.I)


def _boundaries(turns, addr) -> set[int]:
    """Turn numbers where a new segment starts."""
    b = set()
    for t in turns:
        if t.speaker == "customer":
            if HANDOVER_AT.search(t.text):
                b.add(t.turn)
            if HANDOVER_AFTER.search(t.text):
                b.add(t.turn + 1)
    form = addr[0].gender if addr else None
    for a, nxt in zip(addr, addr[1:]):
        if a.gender != form and nxt.gender == a.gender:  # the new form holds for 2 cues
            b.add(a.turn)
            form = a.gender
    return b


def _sign(g: str) -> int:
    return 1 if g == "F" else -1


def score_call(transcript: str) -> dict:
    turns = parse_turns(transcript)
    addr = address_cues(turns)
    cues = addr + kin_cues(turns) + name_cues(turns)
    starts = sorted({1, *_boundaries(turns, addr)})
    segs = [(s, e - 1) for s, e in zip(starts, starts[1:] + [10**9])]
    words = [sum(len(t.text.split()) for t in turns if t.speaker == "customer" and s <= t.turn <= e) for s, e in segs]
    lo, hi = segs[max(range(len(segs)), key=words.__getitem__)]
    cues = [c for c in cues if lo <= c.turn <= hi]
    mixed = sum(w > 0 for w in words) > 1

    kin = max(-WEIGHTS["kin"], min(WEIGHTS["kin"], sum(_sign(c.gender) * WEIGHTS["kin"] for c in cues if c.kind == "kin")))
    name = max(-WEIGHTS["name"], min(WEIGHTS["name"],
               sum(_sign(c.gender) * WEIGHTS["name"] * c.certainty for c in cues if c.kind == "name")))
    a = [c for c in cues if c.kind == "address"]
    share_f = sum(c.gender == "F" for c in a) / len(a) if a else 0.5
    w = WEIGHTS["address_many"] if len(a) >= WEIGHTS["address_many_n"] else WEIGHTS["address_few"]
    address = w * (2 * share_f - 1) if a else 0.0
    score = round(kin + name + address, 3)

    strong_addr = len(a) >= WEIGHTS["address_many_n"] and max(share_f, 1 - share_f) >= WEIGHTS["strong_share"]
    evidence = [{"turn": c.turn, "speaker": c.speaker, "text": c.text[:160], "cue": c.kind} for c in cues]
    out = {"caller_gender": "Unknown", "confidence": "none", "mixed_call": mixed, "score": score, "evidence": evidence}
    if kin and strong_addr and (kin > 0) != (share_f > 0.5):
        return {**out, "reason": "conflicting cues"}
    mag = abs(score)
    if mag < THRESHOLDS["low"]:
        return {**out, "reason": "weak cues" if cues else "no gender cue"}
    conf = "high" if mag >= THRESHOLDS["high"] else "medium" if mag >= THRESHOLDS["medium"] else "low"
    kinds = sorted({c.kind for c in cues})
    return {**out, "caller_gender": "Female" if score > 0 else "Male", "confidence": conf,
            "reason": f"{'+'.join(kinds)} cues, score {score:+.2f}"}
