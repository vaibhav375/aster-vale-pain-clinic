"""Groq calls: token throttle, retries, one re-ask, disk cache. The SDK's own retries are off."""
import hashlib
import json
import os
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

import groq

from labeler.preprocess import estimate_tokens
from labeler.schema import parse_evidence, strict_schema

RATE_RETRIES, NET_BACKOFF, DEFAULT_RETRY_AFTER = 3, (2, 4), 5.0


class BudgetExceeded(Exception):
    """429 whose retry-after is longer than we are willing to wait (daily quota)."""


class LLMError(Exception):
    """413, repeated invalid output, or retries exhausted. Carries the tokens already spent."""

    def __init__(self, msg, usage=None, attempts=0):
        super().__init__(msg)
        self.usage, self.attempts = usage or {}, attempts


@dataclass
class CallResult:
    evidence: dict | None
    usage: dict = field(default_factory=dict)
    attempts: int = 0
    cached: bool = False
    finish_reason: str | None = None
    reask_error: str | None = None


class TokenThrottle:
    def __init__(self, tpm: int, clock=time.monotonic, sleep=time.sleep):
        self.tpm, self.clock, self.sleep, self.log = tpm, clock, sleep, deque()

    def wait(self, tokens: int) -> None:
        while True:
            now = self.clock()
            while self.log and now - self.log[0][0] >= 60:
                self.log.popleft()
            used = sum(n for _, n in self.log)
            if not self.log or used + tokens <= self.tpm:
                break
            self.sleep(60 - (now - self.log[0][0]) + 0.1)
        self.log.append((self.clock(), tokens))


def make_client(timeout_s: float = 60.0) -> groq.Groq:
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        raise SystemExit("GROQ_API_KEY is not set. Put it in .env and run: set -a; . ./.env; set +a")
    return groq.Groq(api_key=key, max_retries=0, timeout=timeout_s)


def check_model_available(client, model: str) -> None:
    ids = sorted(m.id for m in client.models.list().data)
    if model not in ids:
        raise SystemExit(f"Model {model!r} is not available to this key (no silent switch). Available: {', '.join(ids)}")


def response_format(mode: str, direct: bool) -> dict:
    if mode == "strict":
        return {"type": "json_schema", "json_schema": strict_schema(direct)}
    if mode == "json_object":
        return {"type": "json_object"}
    raise ValueError(f"unknown mode {mode!r}")


def cache_key(model: str, prompt_version: str, direct: bool, rec: dict) -> str:
    parts = [model, prompt_version, direct, rec["transcript_id"], rec["call_started_at"], rec["transcript"]]
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def _usage(u) -> dict:
    details = getattr(u, "prompt_tokens_details", None)
    return {"prompt_tokens": getattr(u, "prompt_tokens", 0) or 0,
            "cached_tokens": (getattr(details, "cached_tokens", 0) or 0) if details else 0,
            "completion_tokens": getattr(u, "completion_tokens", 0) or 0}


def _retry_after(e: groq.APIStatusError) -> float:
    try:
        return float(e.response.headers.get("retry-after"))
    except (TypeError, ValueError):
        return DEFAULT_RETRY_AFTER


def _failed_generation(e: groq.APIStatusError) -> str | None:
    """Groq's json_object mode rejects invalid JSON with a 400 that carries the model's text; treat it as bad output."""
    body = e.body if isinstance(e.body, dict) else {}
    err = body.get("error", body) if isinstance(body.get("error", body), dict) else {}
    if e.status_code == 400 and err.get("code") == "json_validate_failed":
        return str(err.get("failed_generation") or "")
    return None


def call_evidence(client, *, model, messages, direct, mode, max_completion_tokens, throttle, cache_dir: Path,
                  cache_key: str, max_wait_s: float = 120, sleep=time.sleep, reasoning_effort: str = "low",
                  seed: int = 42, parse=None) -> CallResult:
    """parse(raw) -> dict validates one answer (default: the evidence schema); a failure gets the one re-ask."""
    parse = parse or (lambda raw: parse_evidence(raw, direct).model_dump())
    path = Path(cache_dir) / f"{cache_key}.json"
    if path.exists():
        try:
            hit = json.loads(path.read_text())
            parse(json.dumps(hit["evidence"]))
            return CallResult(hit["evidence"], hit.get("usage", {}), 0, True, None)
        except (ValueError, KeyError):
            pass  # corrupt or stale cache entry: call again

    fmt = response_format(mode, direct)
    msgs = list(messages)
    usage = {"prompt_tokens": 0, "cached_tokens": 0, "completion_tokens": 0}
    attempts = rate_tries = net_tries = reasks = 0
    reask_error = None
    while True:
        throttle.wait(estimate_tokens("".join(m["content"] for m in msgs) + json.dumps(fmt)) + max_completion_tokens)
        attempts += 1
        try:
            resp = client.chat.completions.create(
                model=model, messages=msgs, temperature=0, top_p=1, seed=seed, reasoning_effort=reasoning_effort,
                max_completion_tokens=max_completion_tokens, response_format=fmt, stream=False)
        except groq.RateLimitError as e:
            wait = _retry_after(e)
            if wait > max_wait_s:
                raise BudgetExceeded(f"429, retry-after {wait:.0f}s") from None
            rate_tries += 1
            if rate_tries > RATE_RETRIES:
                raise LLMError("429 retries exhausted", usage, attempts) from None
            sleep(wait)
            continue
        except (groq.APITimeoutError, groq.APIConnectionError, groq.InternalServerError) as e:
            if net_tries >= len(NET_BACKOFF):
                raise LLMError(f"network/5xx retries exhausted: {type(e).__name__}", usage, attempts) from None
            sleep(NET_BACKOFF[net_tries])
            net_tries += 1
            continue
        except groq.APIStatusError as e:  # 413 and other 4xx: retrying will not help, except Groq's JSON check below
            failed = _failed_generation(e)
            if failed is None:
                raise LLMError(f"HTTP {e.status_code}: {str(e)[:300]}", usage, attempts) from None
            resp = None

        if resp is not None:
            for k, v in _usage(resp.usage).items():
                usage[k] += v
            choice = resp.choices[0]
            raw, finish = choice.message.content or "", choice.finish_reason
        else:
            raw, finish = failed, "json_validate_failed"
        try:
            if finish == "length":
                raise ValueError("output cut off at max_completion_tokens")
            ev = parse(raw)
        except ValueError as e:
            if reasks:
                raise LLMError(f"invalid output after re-ask: {str(e)[:200]}", usage, attempts) from None
            reasks += 1
            reask_error = str(e)[:300]
            msgs = msgs + [{"role": "assistant", "content": raw},
                           {"role": "user", "content": f"Invalid output: {str(e)[:300]}. Reply with valid JSON only."}]
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"evidence": ev, "usage": usage}))
        tmp.replace(path)
        return CallResult(ev, usage, attempts, False, finish, reask_error)
