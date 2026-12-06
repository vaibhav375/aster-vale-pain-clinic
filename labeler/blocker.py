"""Second pass for D4/SUB: when two or more blockers are still open after the vote, a short focused call reads the
transcript with only those candidates and the workbook's definitions, and names the customer's final main one.
A majority of its samples must agree on one candidate; a tie, a split or a failed call keeps the rule's pick
(called main, else raised last, else workbook order)."""
import json
from collections import Counter
from pathlib import Path

from labeler.preprocess import parse_turns, render
from labeler.schema import Evidence

PROMPT = Path(__file__).parent / "prompts" / "blocker.md"
DEFS = {  # the workbook's SUB wording, plus the boundaries the evidence prompt already uses
    "family_discussion": "a family member's discussion, approval or decision about the treatment, cost or visit is the "
                         "final main unresolved next step (\"I'll discuss at home\", \"will ask my son\"). A family member "
                         "who is away, busy at work or needed as a companion is travel_constraint, not this.",
    "cost_concern": "affordability, payment or insurance uncertainty is the final main unresolved blocker (asking the "
                    "price alone is not).",
    "travel_constraint": "travel, temporary absence of the patient or a companion, distance, transport, work or clinic "
                         "timing prevents commitment; service is still potentially feasible.",
    "current_treatment": "the prospect is waiting to finish or assess another current treatment, medicine, procedure or "
                         "its follow-up before deciding.",
    "treatment_concern": "unresolved questions or mistrust about the treatment, procedure, clinician suitability, "
                         "injections or outcome prevent commitment, including wanting to research or compare procedures, "
                         "or the doctor first reviewing reports.",
}


def load() -> tuple[str, str]:
    first, _, rest = PROMPT.read_text(encoding="utf-8").partition("\n")
    return rest.strip(), first.split("prompt-version:")[1].strip(" ->")


def candidates(ev: Evidence, samples: list[dict]) -> list[list]:
    """[blocker, turn] for each open blocker; the turn is the one most samples give for it (-1 if none)."""
    turns = {}
    for s in samples:
        for r in s.get("reasons") or []:
            if isinstance(r, dict) and r.get("blocker") in ev.unresolved_blockers:
                turns.setdefault(r["blocker"], []).append(r.get("turn", -1))
    return [[b, Counter(turns.get(b, [-1])).most_common(1)[0][0]] for b in ev.unresolved_blockers]


def messages(rec: dict, cands: list[list], system: str) -> list[dict]:
    defs = "\n".join(f"- {c} (customer last raised it at turn {t}): {DEFS[c]}" for c, t in cands)
    user = f"Candidates:\n{defs}\n\nTranscript:\n{render(parse_turns(rec['transcript']), max_tokens=3300)}"
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def parser(cands: list[list]):
    allowed = {c for c, _ in cands} | {"tie"}

    def parse(raw: str) -> dict:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as e:
            raise ValueError(f"invalid JSON: {e.msg}") from None
        if not isinstance(data, dict) or data.get("main") not in allowed:
            raise ValueError(f"main must be one of {sorted(allowed)}")
        return {"main": data["main"], "turn": data.get("turn", -1), "quote": str(data.get("quote", ""))[:300]}
    return parse


def decide(answers: list[str], k: int) -> str | None:
    """The candidate more than half of the k samples name; None for a tie, a split or missing answers."""
    if not answers:
        return None
    win, n = Counter(answers).most_common(1)[0]
    return win if win != "tie" and n * 2 > k else None


def apply(ev: Evidence, bp: dict | None) -> Evidence:
    """The voted evidence with the pass's choice as primary blocker (same function for the run and for replay)."""
    main = (bp or {}).get("main")
    return ev.model_copy(update={"primary_blocker": main}) if main in ev.unresolved_blockers else ev
