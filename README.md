# Aster Vale Pain Clinic: call labelling (Task 1) and caller gender (Task 2)

## Setup

Python 3.12.

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env    # then put your Groq key after GROQ_API_KEY=
```

The runner reads only the `GROQ_API_KEY` environment variable. `.env` is git-ignored and is not part of the submission.

## Task 1: label calls

```bash
set -a; . ./.env; set +a
.venv/bin/python label_calls.py data/input_50.jsonl predictions.jsonl
```

> **On a free Groq key, 50 calls can need slightly more than one day's 200K-token quota.** If the summary says
> "Daily quota reached", run the same command again once the quota frees up (Groq's window is a rolling 24 hours).
> Finished calls are cached, so the second run only labels the calls that got fallbacks.
>
> **On a paid (Developer tier) key**, add `--tpm 200000`: the 8K tokens/min default is the free-tier limit and only paces
> requests, so raising it changes speed, not labels. The submitted run finished this way.

Input: JSONL with `transcript_id`, `call_started_at`, `timezone`, `transcript`. Output: one line per input, in input order, with exactly
`transcript_id`, `disposition`, `sub_disposition`, `lead_quality`, `next_call_at`. A side log (`predictions.log.jsonl`) holds the
evidence, token usage, re-asks and any fallback reason for every call, and a summary prints at the end.

### How it works

One Groq call per transcript extracts **evidence**, not labels: fixed-choice answers (was a slot confirmed, every reason the customer
gave with its turn and whether it is still open, was a callback acknowledged, the time parts the speakers said) with short verbatim quotes and turn numbers.
Each call is sampled 5 times (seeds 42–46) and the evidence is majority-voted field by field before any rule runs; single runs
changed labels on 13 of 50 calls between identical runs, voted runs on 5 (see `ERROR_ANALYSIS.md`).
Python picks the final stated main unresolved blocker from those reasons (the one the customer calls main, else the open one
raised last, else the workbook order) and then applies the workbook rules: D6 outcome precedence, the allowed parent/child pairs, the tie-break orders, the lead-quality
order and F1–F12 for `next_call_at`, computed from `call_started_at` in `Asia/Kolkata`. The model never computes a date.

| File | What it does |
|---|---|
| `labeler/prompts/system.md`, `user.md` | The full prompt, with its few-shot examples and version string (v11) |
| `labeler/preprocess.py` | Turn parsing, numbered `[n] A:/C:` lines, repeated-line removal, middle trim for very long calls |
| `labeler/schema.py` | Evidence schema (Pydantic, unknown keys rejected); omitted keys mean none/false |
| `labeler/llm.py` | Groq call, token throttle, retries, one re-ask, disk cache |
| `labeler/vote.py` | Majority vote over the evidence samples of one call |
| `labeler/rules.py`, `callback.py`, `when.py` | All label logic, deterministic and unit-tested |
| `labeler/pipeline.py` | Runs the batch; never drops a record |

### Settings

- Model `openai/gpt-oss-120b` (checked against the key's model list at start; no silent switch).
- `temperature=0`, `top_p=1`, `seed=42` (+1 per extra sample), `--samples 5`, `reasoning_effort="medium"`, `max_completion_tokens=2500`, `response_format={"type": "json_object"}`.
- Throttle: rolling 60-second window under 8,000 tokens/min (`--tpm`), counting the reserved completion tokens.
- Retries: 429 waits `retry-after` up to 120 s, at most 3 times; a longer wait means the daily quota is spent. 5xx, timeouts and
  connection errors retry after 2 s and 4 s. 413 and other 4xx fail at once. HTTP timeout 60 s; the SDK's own retries are off.
- Parsing: invalid JSON, a schema violation or a cut-off answer gets one re-ask with the error. If that fails too, the record gets
  the fallback `Follow-up Required / Travel Constraint / Medium / +3 days 11:00` (the most common labels) and the reason is logged.
- Cache: `.cache/groq/`, keyed on model, prompt version, mode, reasoning effort and the record. Re-running the same command reuses
  every finished call.

### Runtime and the free-tier quota

About 45–60 minutes for 50 calls on a free key, set by the 8K tokens/min limit. One run of 50 calls uses about 175K–210K tokens
counted against the 200K tokens/day limit (Groq does not count cached prompt tokens). If the daily quota runs out mid-run, the
remaining records get fallbacks, the runner says so, and re-running the same command later fills them in from where it stopped.
`--reasoning-effort low` uses about 165K tokens but scored much worse on dev calls (see `ERROR_ANALYSIS.md`).

`--samples N` (default 5): the first sample of every call runs first, then the extra ones. If the daily quota runs out during the
extra samples, the runner stops sampling and votes with what it has, so a free key gives roughly single-sample labels; no record
falls back unless its first sample failed. On a paid key a 5-sample v11 run costs about $0.44 (about 1.27M tokens, 547K of the prompt tokens cached); with `--tpm 40000` and three runs sharing one key it took 48 minutes.
`--samples 1` gives the old single-sample behaviour.

Other flags: `--ids A,B` (subset), `--limit N`, `--model`, `--mode strict` (Groq strict JSON schema; about 1K more input tokens per call),
`--cache-dir`, `--direct-labels` (dev only: also asks the model for the four labels, for comparison).

### Checking a run

```bash
.venv/bin/python verify_run.py predictions.jsonl     # no API calls, no gold labels
.venv/bin/python evaluate.py predictions.jsonl --ids all    # scores against data/labeled.jsonl
```

`predictions.log.jsonl` (the run's evidence, samples and token usage) is shipped next to `predictions.jsonl`, so the check runs
without a key. `verify_run.py` fails if the output format or IDs are wrong, or if any label is not reproduced by the rules from the logged
evidence. It lists for review: fallbacks, quotes that are not in the transcript or not at their turn, a booking, main blocker or
callback time with no quote, and callback times whose day or hour words are not near their quote.
`evaluate.py` reports per-field accuracy, exact match, the weighted score out of 70 and simple baselines; `--ids dev|holdout`
scores the fixed split in `data/split.json`. The 15 holdout calls were untouched until the v5 run was scored; later changes
were made after reading their misses, so the holdout score is optimistic (see `ERROR_ANALYSIS.md`).

Tests: `.venv/bin/python -m pytest -q`.

## Task 2: caller gender (no transformer model)

```bash
.venv/bin/python caller_gender.py data/input_50.jsonl gender_predictions.jsonl
```

Rules over the transcript text: how the agent addresses the caller (sir/ma'am, Mr/Mrs, ji), the caller's self-references to kin,
and the caller's stated name, looked up in a 23,844-name Indian electoral-roll table (CC0), then a hand list, then a small
letter-pattern Naive Bayes model for unseen names. Cues are weighted and capped, a call handed to another person is scored on
the segment where the main caller speaks most, and weak or conflicting evidence returns `Unknown` instead of a guess.
See `GENDER_REPORT.md` for method and limits. Its 50/50 figure is agreement with reference labels drafted from the same
kinds of cues (11 of them checked by hand), so it shows consistency, not independent accuracy; the name model's own held-out check
(names it never saw in training) is the independent number.

## Results

See `ERROR_ANALYSIS.md` for per-field accuracy on all 50 calls, dev and holdout, failure patterns, every change made and token use.
