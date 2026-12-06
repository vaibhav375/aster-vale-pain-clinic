"""Evaluation only, not part of the Task 2 predictor: a blind second annotator for caller gender.

gpt-oss-120b reads each numbered transcript, without the scorer's output or cue lists, and names the main caller's gender
as presented in the conversation. Three samples (seeds 42-44) are majority-voted. The Task 2 predictor
(caller_gender.py, gender/) never calls this or any other model.

  set -a; . ./.env; set +a
  .venv/bin/python eval_gender_llm.py data/input_50.jsonl gender/llm_reference.jsonl
"""
import json
import os
import sys
import time
from collections import Counter

import groq

from labeler.io import read_inputs, write_jsonl
from labeler.preprocess import parse_turns, render

MODEL, SEEDS = "openai/gpt-oss-120b", (42, 43, 44)
SYSTEM = (
    "You read one translated phone call between an Indian pain clinic's agent and a caller on the customer side. "
    "Speaker labels may be wrong; infer who is who from the dialogue. Decide the gender of the main caller: the person on "
    "the customer side who speaks most. Use only how the conversation presents them: how the agent or others address "
    "or refer to them, how they refer to themselves and their relatives, and their name. Do not guess from the topic, "
    "the symptoms or the patient's gender. If the call gives no such evidence, answer Unknown.\n"
    'Return JSON only: {"gender": "Male" | "Female" | "Unknown", "evidence": [up to 3 objects {"turn": int, '
    '"quote": verbatim, max 15 words}]}'
)


def ask(client, transcript: str, seed: int) -> dict:
    msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": render(parse_turns(transcript))}]
    for attempt in range(6):
        try:
            r = client.chat.completions.create(model=MODEL, messages=msgs, temperature=0, top_p=1, seed=seed,
                                               reasoning_effort="medium", max_completion_tokens=2500,
                                               response_format={"type": "json_object"})
            out = json.loads(r.choices[0].message.content or "{}")
            if out.get("gender") in ("Male", "Female", "Unknown"):
                return {**out, "usage": r.usage.prompt_tokens + r.usage.completion_tokens}
        except groq.RateLimitError:
            time.sleep(20)
        except (groq.APIError, json.JSONDecodeError):
            time.sleep(2 * (attempt + 1))
    return {"gender": "Unknown", "evidence": [], "error": True, "usage": 0}


def main(argv=None) -> int:
    inp, out = (sys.argv[1:] if argv is None else argv)[:2]
    client = groq.Groq(api_key=os.environ["GROQ_API_KEY"], max_retries=0, timeout=60)
    rows, tokens = [], 0
    for rec in read_inputs(inp):
        samples = [ask(client, rec["transcript"], s) for s in SEEDS]
        tokens += sum(s["usage"] for s in samples)
        votes = Counter(s["gender"] for s in samples)
        gender, n = votes.most_common(1)[0]
        if n == 1:  # three different answers
            gender = "Unknown"
        rows.append({"transcript_id": rec["transcript_id"], "gender": gender, "votes": dict(votes),
                     "evidence": next(s["evidence"] for s in samples if s["gender"] == gender) if n > 1 else [],
                     "errors": sum(bool(s.get("error")) for s in samples)})
        print(rec["transcript_id"], gender, dict(votes), flush=True)
    write_jsonl(out, rows)
    print(f"{out}: {len(rows)} records, {tokens} tokens")
    return 0


if __name__ == "__main__":
    sys.exit(main())
