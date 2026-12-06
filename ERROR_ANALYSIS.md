# Error analysis (Task 1)

Model `openai/gpt-oss-120b` on Groq, prompt v11, `temperature=0`, `reasoning_effort="medium"`, 5 samples per call (seeds
42–46) majority-voted, then deterministic Python rules. When two or more blockers stay open, a short second call (3 samples)
names the main one. Full settings are in `README.md`; every measurement and change, in
order, is in `ITERATION_LOG.md`.

## 1. Accuracy of the submitted `predictions.jsonl`

Scored with `evaluate.py` against the workbook's gold labels. The 50 calls were split once (`data/split.json`) into 35 dev
calls for development and 15 holdout calls kept aside.

| Split | Disposition | Sub-disposition | Lead quality | Next call at | Whole-record exact match | Weighted /70 |
|---|---|---|---|---|---|---|
| All 50 | 0.98 | 0.80 | 0.94 | 0.90 | 0.74 | **62.8** |
| Dev (35) | 0.971 | 0.829 | 0.943 | 0.943 | 0.800 | 64.14 |
| Holdout (15) | 1.000 | 0.733 | 0.933 | 0.800 | 0.600 | 59.67 |

Simple baselines on all 50: always Follow-up Required 0.72 disposition, always Medium 0.66 lead quality, always Travel
Constraint 0.28 sub-disposition.

**What to expect on unseen calls: about 53–63 of 70.**
- **The holdout is no longer clean.** It was untouched until the v5 run scored 52.3 on it (section 3). Every change after that
  was made after reading holdout misses, so 59.67 is optimistic, and 52.3 is the only untouched held-out figure.
- **Runs vary.** Groq is not deterministic at temperature 0: three identical v11 runs score 62.8, 62.8 and 63.5 on all 50,
  with 6–7 of 50 calls changing between runs. The submitted run is the first of the three, fixed before scoring.
- **Fifty calls is a small sample.** A 95% interval on a field's accuracy is roughly ±12 points.
- **Some label paths are never exercised.** Invalid Lead, Unable to Assess, Rescheduled, Online Consultation and Do Not
  Contact do not occur in the 50 gold labels, so those paths are checked only by unit tests.

## 2. Main failure patterns

Counted over the three v11 runs. A stable miss is a call that is wrong in all three runs.

| Pattern | Calls | Fields | What happens |
|---|---|---|---|
| Choosing between two live blockers | AVT-020, 034, 049, 030, 026 (stable) | sub-disposition | Both reasons are real and still open; the model's final reason differs from the gold's. Family vs Travel (020, 034), Family vs Cost (049), waiting on another treatment read as Travel (030), a timing problem kept open after the customer picked a day (026, gold Specific Callback). The second pass fixed AVT-038 (Current Treatment) in every run; on 020, 034 and 049 it mostly agrees with the rule's pick. |
| Gold departs from the written SUB rule | AVT-013, 032 (stable) | sub-disposition | An unresolved Treatment or Cost blocker is still open, yet the gold picks Information Requested / Vague Deferral. We follow the workbook rule and leave these wrong. |
| Visit intention read as a booking | AVT-050 (stable) | sub-disposition, lead quality | The model takes "I'll meet you on the 21st" as a confirmed slot. The D3 check in code (a booking needs a clock time or window) now turns it back into Follow-up, so disposition and next call are right. The model still lists no open reason: it treats the customer's travel as answered once a day is named, and the gold keeps Travel Constraint open. |
| Conditional refusal read as final | AVT-042 (2 of 3 runs) | disposition, sub, lead quality | "Only when you tell me will I want it. Forget it." is conditional (D2), so it should stay Follow-up / Treatment Concern / Not Assessable. |
| Postponement flag on the next call | AVT-040, 048 (stable); 013, 019, 020, 026, 031, 034, 042 (some runs) | next_call_at | The +1 vs +3 day fallback depends on one flag, whether the customer's final word is a vague postponement (F7/F8). Most next-call errors are this flag flipping between runs, not date arithmetic, which is all in tested Python. |
| Readiness | AVT-022 (stable) | lead quality | Medium where the gold has Low: the model did not see the customer's interest as curiosity only. |

The model is never asked for a label or a date. When it is wrong, it has misread the transcript: a fact, a flag or an
open reason. That is why every rule (precedence, pairs, tie-breaks, the lead-quality order, F1–F12) lives in unit-tested
Python, and why each evidence field carries a verbatim quote that `verify_run.py` checks against the transcript.

## 3. Changes made

| Stage | Change | Effect (weighted /70 on all 50 unless noted) |
|---|---|---|
| Setup (v1–v3) | `json_object` mode with a compact spec instead of a strict JSON schema; the model may omit empty keys | about 1,000 fewer input tokens per call; a run fits a free key's 200K/day |
| Dev round 1 (v3, 15 dev calls) | Rule fixes: an explicit day beats an "after the event" flag; Not Assessable only without an established need | 55.7 → 62.0 on those 15 calls (fitted, so optimistic) |
| Dev round 2 (v4, 20 fresh dev calls, low effort) | Measured | 42.3: low reasoning effort skimmed bookings and postponements |
| v5 | Reasoning effort medium; shorter prompt; postponement phrases listed | 56.7 all, **52.3 holdout** (the last untouched holdout score) |
| Voting | 5 samples per call, evidence majority-voted field by field | calls changing between identical runs 13 → 5; disposition changes 5 → 0 |
| v6 | Blocker and invalid-reason definitions copied from the workbook's SUB and D1 wording | 57.2 / 55.2 → 58.6 / 58.2 (two runs each) |
| v7 | Final stated reason wins; postponement wording; an agreed callback with no day is vague | 60.0 / 61.5 |
| v8–v9 | Blocker timeline: the model lists every reason with its turn and status, and Python picks the final open one the customer calls main, else the last raised, else workbook order (D4) | sub-disposition 37.5 → 40.3 correct calls (mean of runs); 61.9–63.4 |
| Workbook alignment (rules + v10) | Each workbook rule checked against the code: High needs no open blocker even when booked; full SUB order when no blocker is open; past same-day dates rejected (F6); an agent's unscheduled "I'll call you" is not a postponement (F7/EX4); `willingness_unknown` replaces a field whose omitted value meant "not assessable", so Not Assessable is exactly "need or willingness cannot be established" | no label changed on the saved runs except 2–3 next-call dates per run; the new field fires only on AVT-042, the gold's one such call |
| v11 | An agreed callback always carries the day and time words said for it (F3) | next call 41.7 → 44.0 correct calls; 61.7, 61.7, 62.4 |
| Workbook conformance suite | `tests/test_workbook_rules.py`: 94 tests, each named after the workbook clause it checks (P2, D1–D6, SUB, LQ, F1–F12, EX1–EX6). It found one rule that was not enforced: D3, a booking fixes a day and a time, so a day alone is a visit intention. The check is now in `rules.disposition` | AVT-050 disposition and next call fixed, no other label changed; **62.4**, 62.4, 63.1 (same saved model output, 0 API calls) |
| Second blocker pass (submitted) | When 2+ blockers stay open on a Follow-up call, a short call sees only those candidates with the workbook's SUB definitions and names the final main one; a majority of 3 samples must agree, else the rule's pick stands (`labeler/blocker.py`). Measured paired, on the same first-pass evidence, over six runs (three 5-sample, three 9-sample): 7 calls fixed, 1 broken, no run lower. AVT-038 is fixed in all six | **62.8**, 62.8, 63.5 (was 62.4, 62.4, 63.1); about $0.02 per run of 50. Before measuring I had set an unpaired bar (mean above the old best run, 63.1); the mean is 63.03, just under it. I adopted it on the paired result, which removes the first-pass run-to-run noise |

**Tried and dropped:**
- **Strict JSON schema:** cost.
- **Asking the model for the four labels directly:** the rules matched or beat it on every field after dev round 1, and
  direct next_call_at was 0.27.
- **Reasoning effort high:** 21–22 of 50 calls per run returned empty output, scoring 48.7–53.1.
- **A 10-sample pooled vote:** 61.1, between the two runs it pooled.
- **More samples per call:** re-voting draws from the 15 saved v11 samples per call (8 draws per setting) averages 61.1 with
  1 sample, 61.4 with 3, 62.7 with 5 and 63.1 with 9. Three real 9-sample runs (4 extra samples on top of each 5-sample
  run, $0.34 each) then scored 62.7, 62.4 and 61.4 against 62.4, 62.4 and 63.1 with 5: no gain for 1.8× the cost, so 5 stays.
- **Prompts v8 and v9:** they scored about as well as v11. v9 has no way to detect unknown willingness, so it does not
  implement the Not Assessable rule as written.

## 4. Runtime, token usage and cost

| Measure | Submitted run (`runs/v11_a`, its log shipped as `predictions.log.jsonl`) |
|---|---|
| API calls | 253 for 250 evidence samples (3 re-asks, all recovered; 0 fallbacks) + 21 for the second pass (7 calls × 3) |
| Tokens | Evidence: 985,907 prompt (546,560 from Groq's prompt cache) + 281,086 completion = 1.27M, about 25K per call. Second pass: 56,316 prompt (28,672 cached) + 8,880 completion |
| Estimated cost | $0.46 for 50 calls ($0.44 evidence + $0.02 second pass), about $0.009 per call (Groq list prices, 2026-12-05: $0.33 / $0.17 cached / $0.71 per 1M) |
| Runtime | 2,864 s wall time with three runs sharing one paid key at `--tpm 40000` (about 57 s per call in that setting), plus 130 s for the second pass |
| Reproduction | Re-running the same command from its cache gives a byte-identical file with 0 API calls |
| Free key | One sample per call fits the 200K tokens/day limit (175K–210K counted tokens per 50); five samples need a paid key |

`verify_run.py` on the submitted run: 0 format errors, 0 replay mismatches (every label is reproduced by the rules from the
logged evidence), 0 fallbacks. It flagged 3 callbacks for review (AVT-014, 023, 049), all with correct times; the model had
added the weekday of a stated date.

## 5. Robustness checks

| Check | Result |
|---|---|
| Workbook rules, clause by clause (`tests/test_workbook_rules.py`) | 94 of 94 pass after the D3 fix; 300 Task 1 tests in all |
| Malformed input (empty, null or unlabelled transcript, `Z` or offset-less time, non-IST `timezone`, 3,000 turns, Devanagari) | Every record gets a valid output. A null transcript is read as an empty call. A non-text transcript, missing field, bad time or duplicate ID stops the run with the line number |
| API failures (429 short and long waits, 413, 5xx, invalid JSON, length cut-off, daily quota mid-run) | Fake-client tests: retries or re-asks, then a logged fallback; every input still gets a record |
| Speaker labels swapped for a whole call | The workbook says labels may be imperfect. `parse_turns` reads roles from the dialogue (clinic talk vs. the caller's own pain and family) and swaps them back. All 50 calls are clearly agent-side as labelled (margin +5 or more), so no output changed |
| Fresh install | New virtualenv from `requirements.txt` on Python 3.12: all 300 Task 1 tests pass |

Task 2 (caller gender) is a separate submission with its own README and report.
