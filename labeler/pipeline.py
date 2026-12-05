"""Per-call flow: prompt -> one evidence call -> rules -> validated record. Every input ID gets an output."""
import collections
import json
import re
import time
from dataclasses import dataclass
from pathlib import Path

from labeler.io import read_inputs, write_jsonl
from labeler.llm import (BudgetExceeded, LLMError, TokenThrottle, cache_key, call_evidence, check_model_available,
                         make_client)
from labeler.preprocess import parse_turns, render
from labeler.rules import ALLOWED_PAIRS, fallback_labels, label, validate_output
from labeler.schema import Evidence, parse_evidence
from labeler.when import iso, to_ist

DEFAULT_MODEL = "openai/gpt-oss-120b"
# USD per 1M (input, cached input, output), Groq docs 2026-12-05. 20b cached price is an estimate (50% of input).
PRICES = {"openai/gpt-oss-120b": (0.33, 0.17, 0.71), "openai/gpt-oss-20b": (0.17, 0.085, 0.36)}
PROMPTS = Path(__file__).parent / "prompts"
VERSION_RE = re.compile(r"^<!--\s*prompt-version:\s*(v[\w.]+)\s*-->\s*$")
CITES = ("invalid_cite", "refusal_cite", "blocker_cite", "appointment.cite", "callback.cite")
DIRECT_SPEC = ('\nDev comparison: also add key "direct_labels": {"disposition": str, "sub_disposition": str, '
               '"lead_quality": str, "next_call_at": ISO +05:30 time or "null"}, your own best labels using the '
               'workbook names (Appointment Scheduled / Follow-up Required / Not Interested / Invalid Lead / '
               'Unable to Assess; High / Medium / Low / Not Qualified / Not Assessable). sub_disposition is one of: '
               + ', '.join(s for subs in ALLOWED_PAIRS.values() for s in subs) + '.')


def load_prompt() -> tuple[str, str, str]:
    first, _, rest = (PROMPTS / "system.md").read_text(encoding="utf-8").partition("\n")
    m = VERSION_RE.match(first)
    if not m:
        raise ValueError("system.md must start with <!-- prompt-version: vN -->")
    return rest.strip(), (PROMPTS / "user.md").read_text(encoding="utf-8"), m.group(1)


def build_messages(rec: dict, system: str, user_tmpl: str) -> list[dict]:
    start = to_ist(rec["call_started_at"])
    user = user_tmpl.format(call_started_at=iso(start), weekday=start.strftime("%A"), timezone=rec["timezone"],
                            transcript=render(parse_turns(rec["transcript"]), max_tokens=3300))
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _norm(s: str) -> str:
    return " ".join(re.sub(r"[^0-9a-z]+", " ", s.lower()).split())


def verify_cites(ev: Evidence, turns) -> list[str]:
    by_turn = {t.turn: _norm(t.text) for t in turns}
    whole = " ".join(by_turn.values())
    bad = []
    for name in CITES:
        obj = ev
        for part in name.split("."):
            obj = getattr(obj, part)
        q = _norm(obj.quote)
        if q and q not in by_turn.get(obj.turn, "") and q not in whole:
            bad.append(name)
    return bad


@dataclass
class RunContext:
    client: object
    model: str
    direct: bool
    mode: str
    throttle: TokenThrottle
    cache_dir: str
    max_completion_tokens: int
    system: str = ""
    user_tmpl: str = ""
    prompt_version: str = ""
    reasoning_effort: str = "low"
    budget_exhausted: bool = False


def label_record(rec: dict, ctx: RunContext) -> tuple[dict, dict]:
    t0, tid = time.monotonic(), rec["transcript_id"]
    start = to_ist(rec["call_started_at"])
    row = {"transcript_id": tid, "evidence": None, "direct_labels": None, "usage": {}, "attempts": 0,
           "cached": False, "unverified_cites": [], "fallback_reason": None, "reask_error": None}
    out = None
    try:
        if ctx.budget_exhausted:
            raise BudgetExceeded("daily quota reached earlier in this run")
        res = call_evidence(ctx.client, model=ctx.model, messages=build_messages(rec, ctx.system, ctx.user_tmpl),
                            direct=ctx.direct, mode=ctx.mode, max_completion_tokens=ctx.max_completion_tokens,
                            throttle=ctx.throttle, cache_dir=Path(ctx.cache_dir), reasoning_effort=ctx.reasoning_effort,
                            cache_key=cache_key(ctx.model, f"{ctx.prompt_version}/{ctx.mode}/{ctx.reasoning_effort}", ctx.direct, rec))
        row.update(evidence=res.evidence, usage=res.usage, attempts=res.attempts, cached=res.cached,
                   reask_error=res.reask_error)
        ev = parse_evidence(json.dumps(res.evidence), ctx.direct)
        if ctx.direct:
            row["direct_labels"] = ev.direct_labels.model_dump()
            ev = Evidence.model_validate(ev.model_dump(exclude={"direct_labels"}))
        row["unverified_cites"] = verify_cites(ev, parse_turns(rec["transcript"]))
        out = {"transcript_id": tid, **label(ev, start)}
        validate_output(out)
    except BudgetExceeded:
        ctx.budget_exhausted = True
        row["fallback_reason"] = "daily_quota"
    except LLMError as e:
        row.update(usage=e.usage, attempts=e.attempts, fallback_reason=f"llm_error: {e}")
    except Exception as e:  # never lose a record
        row["fallback_reason"] = f"error: {type(e).__name__}: {e}"
    if row["fallback_reason"]:
        out = {"transcript_id": tid, **fallback_labels(start)}
    row["seconds"] = round(time.monotonic() - t0, 2)
    return out, row


def run(input_path, output_path, *, client=None, model=DEFAULT_MODEL, direct=False, ids=None, limit=None,
        cache_dir=".cache/groq", tpm=8000, max_completion_tokens=2500, mode="json_object", reasoning_effort="medium") -> dict:
    t0 = time.monotonic()
    recs = [r for r in read_inputs(input_path) if ids is None or r["transcript_id"] in set(ids)][:limit]
    if client is None:
        client = make_client()
        check_model_available(client, model)
    system, user_tmpl, version = load_prompt()
    if direct and mode == "json_object":
        system += DIRECT_SPEC  # strict mode carries it in the schema
    ctx = RunContext(client, model, direct, mode, TokenThrottle(tpm), cache_dir, max_completion_tokens,
                     system, user_tmpl, version, reasoning_effort=reasoning_effort)
    outs, rows = [], []
    for rec in recs:
        out, row = label_record(rec, ctx)
        outs.append(out)
        rows.append(row)
    write_jsonl(output_path, outs)
    p = Path(output_path)
    write_jsonl(str(p.with_name(p.stem + ".log.jsonl")), rows)

    api = [r for r in rows if r["attempts"] and not r["cached"]]
    tok = collections.Counter()
    for r in api:
        tok.update(r["usage"])
    used = [r["usage"] for r in rows if r["usage"]]
    per_call = sum(u["prompt_tokens"] + u["completion_tokens"] for u in used) / len(used) if used else 0
    counted = sum(u["prompt_tokens"] - u["cached_tokens"] + u["completion_tokens"] for u in used) / len(used) if used else 0
    pin, pcached, pout = PRICES.get(model, (0, 0, 0))
    cost = ((tok["prompt_tokens"] - tok["cached_tokens"]) * pin + tok["cached_tokens"] * pcached
            + tok["completion_tokens"] * pout) / 1e6
    summary = {
        "model": model, "prompt_version": version, "mode": mode, "reasoning_effort": reasoning_effort, "direct": direct, "records": len(rows),
        "api_calls": sum(r["attempts"] for r in rows if not r["cached"]),
        "cache_hits": sum(r["cached"] for r in rows),
        "fallbacks": dict(collections.Counter(r["fallback_reason"].split(":")[0] for r in rows if r["fallback_reason"])),
        "prompt_tokens": tok["prompt_tokens"], "cached_tokens": tok["cached_tokens"],
        "completion_tokens": tok["completion_tokens"], "est_cost_usd": round(cost, 4),
        "runtime_s": round(time.monotonic() - t0, 1), "projected_uncached_per_50": round(per_call * 50),
        "projected_counted_per_50": round(counted * 50),  # Groq: cached tokens do not count toward rate limits
    }
    if ctx.budget_exhausted:
        print("Daily quota reached: re-run the same command later to finish (finished records are cached).")
    return summary
