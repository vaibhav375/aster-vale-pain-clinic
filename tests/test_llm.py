from types import SimpleNamespace as NS

import groq
import httpx
import pytest

from labeler.llm import BudgetExceeded, LLMError, TokenThrottle, call_evidence, response_format
from tests.factories import EV

VALID = EV().model_dump_json()
MSGS = [{"role": "system", "content": "sys"}, {"role": "user", "content": "call"}]


def http_error(cls, status, retry_after=None):
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    return cls("err", response=httpx.Response(status, headers={"retry-after": retry_after} if retry_after else {}, request=req), body=None)


class FakeClient:
    """Returns (content, finish_reason) tuples in order; raises exceptions placed in the script."""
    def __init__(self, script):
        self.script, self.calls = list(script), []
        self.chat = NS(completions=NS(create=self._create))

    def _create(self, **kw):
        self.calls.append(kw)
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        content, finish = item
        usage = NS(prompt_tokens=100, completion_tokens=20, prompt_tokens_details=NS(cached_tokens=40))
        return NS(choices=[NS(message=NS(content=content), finish_reason=finish)], usage=usage)


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def advance(self, s):
        self.t += s


def run(client, tmp_path, key="k", sleep=lambda s: None):
    return call_evidence(client, model="m", messages=MSGS, direct=False, mode="strict", max_completion_tokens=1000,
                         throttle=TokenThrottle(10**9), cache_dir=tmp_path, cache_key=key, sleep=sleep)


def test_success_then_cache_hit(tmp_path):
    c = FakeClient([(VALID, "stop")])
    first = run(c, tmp_path)
    second = run(c, tmp_path)
    assert len(c.calls) == 1 and not first.cached and second.cached
    assert first.usage == {"prompt_tokens": 100, "cached_tokens": 40, "completion_tokens": 20}
    assert second.evidence == first.evidence


def test_429_short_wait_retries(tmp_path):
    slept = []
    r = run(FakeClient([http_error(groq.RateLimitError, 429, "1"), (VALID, "stop")]), tmp_path, sleep=slept.append)
    assert r.attempts == 2 and slept == [1.0]


def test_429_long_wait_raises_budget(tmp_path):
    with pytest.raises(BudgetExceeded):
        run(FakeClient([http_error(groq.RateLimitError, 429, "3600")]), tmp_path)


def test_413_no_retry(tmp_path):
    c = FakeClient([http_error(groq.APIStatusError, 413), (VALID, "stop")])
    with pytest.raises(LLMError):
        run(c, tmp_path)
    assert len(c.calls) == 1


def test_5xx_retries_twice_then_fails(tmp_path):
    slept = []
    c = FakeClient([http_error(groq.InternalServerError, 503)] * 3)
    with pytest.raises(LLMError):
        run(c, tmp_path, sleep=slept.append)
    assert len(c.calls) == 3 and slept == [2, 4]


def test_invalid_json_reasks_once(tmp_path):
    c = FakeClient([("{bad", "stop"), (VALID, "stop")])
    r = run(c, tmp_path)
    assert r.attempts == 2
    last = c.calls[1]["messages"]
    assert last[-2] == {"role": "assistant", "content": "{bad"}
    assert last[-1]["role"] == "user" and last[-1]["content"].startswith("Invalid output:")


def test_length_twice_fails(tmp_path):
    with pytest.raises(LLMError):
        run(FakeClient([(VALID[:50], "length"), (VALID[:50], "length")]), tmp_path)


def test_request_settings(tmp_path):
    c = FakeClient([(VALID, "stop")])
    run(c, tmp_path)
    kw = c.calls[0]
    assert (kw["temperature"], kw["top_p"], kw["seed"], kw["reasoning_effort"], kw["stream"]) == (0, 1, 42, "low", False)
    assert kw["max_completion_tokens"] == 1000 and kw["response_format"]["type"] == "json_schema"


def test_throttle_waits_for_window():
    t, slept = FakeClock(), []
    th = TokenThrottle(8000, clock=t.now, sleep=lambda s: (slept.append(s), t.advance(s)))
    th.wait(5000)
    th.wait(5000)
    assert slept and abs(sum(slept) - 60) < 1


def test_response_format_modes():
    assert response_format("json_object", False) == {"type": "json_object"}
    assert response_format("strict", False)["json_schema"]["strict"] is True


def json_validate_failed(generation):
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    body = {"message": "Failed to generate JSON", "type": "invalid_request_error", "code": "json_validate_failed",
            "failed_generation": generation}
    return groq.BadRequestError("json_validate_failed", response=httpx.Response(400, request=req), body=body)


def test_groq_json_validation_400_gets_the_reask(tmp_path):   # review: Groq rejects bad JSON server-side with a 400
    c = FakeClient([json_validate_failed('{"next_step": '), (VALID, "stop")])
    res = run(c, tmp_path)
    assert res.evidence and len(c.calls) == 2 and res.reask_error
    assert c.calls[1]["messages"][-2] == {"role": "assistant", "content": '{"next_step": '}


def test_other_400s_still_fail_at_once(tmp_path):
    c = FakeClient([http_error(groq.BadRequestError, 400)])
    with pytest.raises(LLMError):
        run(c, tmp_path)
    assert len(c.calls) == 1
