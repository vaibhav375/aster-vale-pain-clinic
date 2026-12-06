# Aster Vale Pain Clinic: call labelling (Task 1) and caller gender (Task 2)

## Quick start

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
export GROQ_API_KEY=...        # or: cp .env.example .env, fill it in, then: set -a; . ./.env; set +a
.venv/bin/python label_calls.py data/input_50.jsonl predictions.jsonl --tpm 200000   # Task 1, paid key: ~30-40 min, ~$0.46
.venv/bin/python caller_gender.py data/input_50.jsonl gender_predictions.jsonl      # Task 2, no key, no model
.venv/bin/python verify_run.py predictions.jsonl && .venv/bin/python evaluate.py predictions.jsonl --ids all
```

**Free Groq key (200K tokens/day):** add `--samples 1 --blocker-samples 0` and drop `--tpm`. That fits one day's quota
and takes about 45–60 minutes. Expect about 2 points less (re-voting the saved samples: 61.1 with one sample, 62.7 with
five, before the second pass) and more variation between runs. With the defaults the run still
finishes: extra samples and the second pass stop when the quota runs out, and finished calls are cached for a re-run.

Submitted run: **62.8 / 70** on the 50 labelled calls (details in Results and `ERROR_ANALYSIS.md`).

## Setup

Python 3.12. Dependencies are pinned in `requirements.txt`: `groq==1.7.0`, `pydantic==2.14.4`, `pytest==9.2.0`; Task 2 and
the data converter use the standard library only.

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env    # then put your Groq key after GROQ_API_KEY=
```

`data/labeled.jsonl` and `data/input_50.jsonl` come from the workbook's "50 Labeled Calls" tab. To rebuild them (multiline
transcripts kept, the sheet's literal `null` turned into JSON null, input file limited to the four input fields):

```bash
.venv/bin/python make_data.py "FDE Hiring Assignment — Aster Vale Pain Clinic — Candidate.xlsx"
```

The runner reads only the `GROQ_API_KEY` environment variable. `.env` is git-ignored and is not part of the submission.

## Task 1: label calls

```bash
set -a; . ./.env; set +a
.venv/bin/python label_calls.py data/input_50.jsonl predictions.jsonl
```

> **Paid (Developer tier) key:** add `--tpm 200000`. The 8K tokens/min default is the free-tier limit and only paces
> requests, so raising it changes speed, not labels. The submitted run used `--tpm 40000` while sharing the key with two other runs.
>
> **Free key:** add `--samples 1 --blocker-samples 0` (see Runtime below). If the summary still says "Daily quota reached",
> run the same command again once the quota frees up (Groq's window is a rolling 24 hours). Finished calls are cached, so
> the second run only labels the calls that got fallbacks.

Input: JSONL with `transcript_id`, `call_started_at`, `timezone`, `transcript`. Output: one line per input, in input order, with exactly
`transcript_id`, `disposition`, `sub_disposition`, `lead_quality`, `next_call_at`. A side log (`predictions.log.jsonl`) holds the
evidence, token usage, re-asks and any fallback reason for every call, and a summary prints at the end.

### How it works

One Groq call per transcript extracts **evidence**, not labels: fixed-choice answers (was a slot confirmed, every reason the customer
gave with its turn and whether it is still open, was a callback acknowledged, the time parts the speakers said) with short verbatim quotes and turn numbers.
Each call is sampled 5 times (seeds 42–46) and the evidence is majority-voted field by field before any rule runs; single runs
changed labels on 13 of 50 calls between identical runs, voted runs on 5 (see `ITERATION_LOG.md`).
Python picks the final stated main unresolved blocker from those reasons (the one the customer calls main, else the open one
raised last, else the workbook order). When two or more blockers are still open on a Follow-up call (7 of 50 calls), a short
second call (`labeler/blocker.py`, 3 samples) reads the transcript with only those candidates and the workbook's definitions and
names the customer's final main one. A majority must agree, else the rule's pick stands. Python then applies the workbook rules: D6 outcome precedence, the allowed parent/child pairs, the tie-break orders, the lead-quality
order and F1–F12 for `next_call_at`, computed from `call_started_at` in `Asia/Kolkata`. The model never computes a date.

| File | What it does |
|---|---|
| `labeler/prompts/system.md`, `user.md` | The full prompt, with its few-shot examples and version string (v11) |
| `labeler/preprocess.py` | Turn parsing, numbered `[n] A:/C:` lines, repeated-line removal, middle trim for very long calls |
| `labeler/schema.py` | Evidence schema (Pydantic, unknown keys rejected); omitted keys mean none/false |
| `labeler/llm.py` | Groq call, token throttle, retries, one re-ask, disk cache |
| `labeler/vote.py` | Majority vote over the evidence samples of one call |
| `labeler/blocker.py`, `prompts/blocker.md` | The second pass that picks the main blocker among 2+ open ones |
| `labeler/rules.py`, `callback.py`, `when.py` | All label logic, deterministic and unit-tested |
| `labeler/pipeline.py` | Runs the batch; never drops a record |

### Settings

- Model `openai/gpt-oss-120b` (checked against the key's model list at start; no silent switch).
- `temperature=0`, `top_p=1`, `seed=42` (+1 per extra sample), `--samples 5`, `--blocker-samples 3`, `reasoning_effort="medium"`, `max_completion_tokens=2500`, `response_format={"type": "json_object"}`.
- Throttle: rolling 60-second window under 8,000 tokens/min (`--tpm`), counting the reserved completion tokens.
- Retries: 429 waits `retry-after` up to 120 s, at most 3 times; a longer wait means the daily quota is spent. 5xx, timeouts and
  connection errors retry after 2 s and 4 s. 413 and other 4xx fail at once. HTTP timeout 60 s; the SDK's own retries are off.
- Parsing: invalid JSON, a schema violation or a cut-off answer gets one re-ask with the error. If that fails too, the record gets
  the fallback `Follow-up Required / Travel Constraint / Medium / +3 days 11:00` (the most common labels) and the reason is logged.
- Cache: `.cache/groq/`, keyed on model, prompt version, mode, reasoning effort, sample and the record (the second pass also on its candidates). Re-running the same command reuses
  every finished call.

### Runtime and the free-tier quota

With `--samples 1 --blocker-samples 0`, about 45–60 minutes for 50 calls on a free key, set by the 8K tokens/min limit. That run uses about 175K–210K tokens
counted against the 200K tokens/day limit (Groq does not count cached prompt tokens). If the daily quota runs out mid-run, the
remaining records get fallbacks, the runner says so, and re-running the same command later fills them in from where it stopped.
`--reasoning-effort low` uses about 165K tokens but scored much worse on dev calls (see `ITERATION_LOG.md`).

`--samples N` (default 5): the first sample of every call runs first, then the extra ones. If the daily quota runs out during the
extra samples, the runner stops sampling and votes with what it has, and the second pass keeps the rule's pick, so a free key
with the defaults gives roughly single-sample labels; no record falls back unless its first sample failed. On a paid key the submitted run cost about $0.46: $0.44 for the 5 evidence samples (about 1.27M tokens, 547K of the prompt
tokens cached) and $0.02 for the second pass (21 calls, 65K tokens). With `--tpm 40000` and three runs sharing one key it took 48 minutes.
`--blocker-samples 0` turns the second pass off.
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

Tests: `.venv/bin/python -m pytest -q` (333 tests, including one per workbook rule clause).

## Task 2: caller gender (no transformer model)

```bash
.venv/bin/python caller_gender.py data/input_50.jsonl gender_predictions.jsonl
```

Rules over the transcript text: how the agent addresses the caller (sir/ma'am, Mr/Mrs, ji), the caller's self-references to kin,
and the caller's stated name, looked up in a 23,844-name Indian electoral-roll table (CC0), then a hand list, then a small
letter-pattern Naive Bayes model for unseen names. Cues are weighted and capped, a call handed to another person is scored on
the segment where the main caller speaks most, and weak or conflicting evidence returns `Unknown` instead of a guess.
**Measured accuracy:** 47 of 48 against a blind second annotator (κ 0.95); 50 of 50 once the 3 calls it could not settle
were read by hand (95% CI 93–100%). Without the agent's sir/ma'am, half the calls come back Unknown and the rest stay correct.
The check uses `eval_gender_llm.py` (an LLM annotator, evaluation only; the predictor never calls a model) and
`eval_gender.py`. See `GENDER_REPORT.md` for method, results and limits.

## Results

Task 1, submitted run, all 50 calls: disposition 0.98, sub-disposition 0.80, lead quality 0.94, next_call_at 0.90, whole-record
exact match 0.74, weighted 62.8 / 70 (holdout 59.67). `ERROR_ANALYSIS.md` has accuracy by split, failure patterns, changes made,
runtime, tokens and cost; `ITERATION_LOG.md` has every measurement in order.

## Workbook requirements and where they are met

| Requirement (Assignment tab) | Where |
|---|---|
| Open model on Groq; exact model ID recorded | `openai/gpt-oss-120b` (Settings); checked against the key at start, no silent switch; in every run summary |
| Own prompt and small reproducible runner; no per-record hardcoding, external search, source systems or manual correction | `label_calls.py`, `labeler/`; no transcript IDs in code; `predictions.jsonl` is the runner's output, replayed by `verify_run.py` |
| Input contract: only `transcript_id`, `call_started_at`, `timezone`, `transcript`; gold never an input | `labeler/pipeline.py` (`build_messages`); `data/input_50.jsonl` holds only those fields |
| Output contract: exactly five keys, valid pair, ISO time with seconds and +05:30 or JSON null | `labeler/rules.py` (`validate_output`) on every record; `verify_run.py` |
| Prompt ownership: full prompt templates, examples from training data, pre/postprocessing, deterministic logic; no label lookup | `labeler/prompts/`, `preprocess.py`, `vote.py`, `rules.py`, `callback.py`, `when.py` |
| README: one command from input JSONL to prediction JSONL; `GROQ_API_KEY` from the environment | Task 1 and Setup above |
| Dependency versions, model ID, temperature and generation settings, retries, JSON parsing, timeouts | Setup and Settings above |
| Develop and test on the labelled 50; local validation subset | `data/split.json` (35 dev, 15 holdout); `evaluate.py --ids dev\|holdout` |
| Per-field accuracy, whole-record exact match, main failure patterns, changes made | `ERROR_ANALYSIS.md` sections 1–3 |
| Concise error analysis with runtime, token usage and estimated cost | `ERROR_ANALYSIS.md` section 4 |
| Predictions for all 50 records, JSONL, one object per line | `predictions.jsonl` (50 lines, input order; its run log is `predictions.log.jsonl`) |
| Exclude API keys and secrets | `.env` is git-ignored; `package.sh` refuses a zip containing a key-like string or `.env` |
| Data: export preserving multiline text; literal null becomes JSON null | `make_data.py` (rebuilds `data/` byte for byte from the workbook) |
| Scoring contract: no missing or duplicate IDs, every record parseable | the runner never drops a record (a failed call gets a logged fallback); `verify_run.py` checks IDs |
| Label rules P0–P2, PAIR, D1–D6, SUB, LQ, F1–F12, EX1–EX6 | code in `labeler/rules.py`, `callback.py`, `when.py`; definitions in the prompt; `tests/test_workbook_rules.py` has a test for each clause, named after it (94 tests) |
| Speaker labels may be imperfect; infer roles from dialogue without editing the transcript | the model is told labels may be wrong; `labeler/preprocess.py` (`role_margin`) swaps roles back when a whole call is mislabelled, for both tasks; `ERROR_ANALYSIS.md` section 5 |
