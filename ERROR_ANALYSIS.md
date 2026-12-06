# Error analysis

## Token budget on a free Groq key

Free-tier limits per model: 8,000 tokens/min, 200,000 tokens/day. Target: a full 50-call run at 180,000 tokens or less, even with no prompt-cache hits.

All measurements are on the same 3 dev calls (AVT-001, AVT-005, AVT-009). "Projected" = mean (prompt + completion tokens) per call × 50, with no cache hits.

| Setup | Model | Prompt tokens/call | Completion/call | Re-asks | Projected per 50 |
|---|---|---|---|---|---|
| v1, strict `json_schema`, direct labels on | gpt-oss-20b | 4,188 | 537 | 0/3 | 236,250 |
| v2, `json_object` + compact spec in prompt, no direct | gpt-oss-20b | 3,353 (first try) | 545 (first try) | 2/3 | 322,833 (re-asks double the cost) |
| v2, `json_object`, no direct | gpt-oss-120b | 3,222 | 567 | 0/3 | 189,433 |

Finding: Groq counts the strict schema as input, about 1,000–1,200 tokens per call. A fit across the 3 calls puts fixed overhead at about 1,900 tokens and text at about 4.7 characters per token.

## Changes made

| # | Change | Reason | Before → after |
|---|---|---|---|
| 1 | `json_object` mode with a compact JSON spec in the system prompt (v2) | Strict schema costs ~1,000+ tokens per call | 236,250 → 189,433 projected per 50 (20b strict+direct vs 120b json) |
| 2 | Failed calls keep their token usage; re-ask reason logged | Summary under-counted spend on failed calls | accounting fix |
| 3 | Examples 9 → 6; model may omit none/-1/false/""/[] keys, parser fills them (v3) | Still 5% over the 180K gate; empty time blocks were most of the output | measured in dev round 1 |
| 4 | Direct labels accept JSON null for `next_call_at` | All 4 re-asks in dev round 1 were this one schema error | 4/15 re-asks → expected 0 |
| 5 | Not Assessable only when the need is not established (`real_need` false) | Model set `readiness_assessable` false on 4 calls with a clear pain need (AVT-010, 011, 019, 020) | LQ on round-1 evidence 0.667 → 1.0 |
| 6 | A confirmed appointment does not lose High to an earlier price question | Workbook: "a price question resolved before commitment does not prevent High" (AVT-009) | included in row 5 |
| 7 | An undated-event flag no longer voids a callback that names an explicit day | AVT-023: "I'll contact you again on the 22nd" / "Okay, that's fine" (F10, F12) | next_call_at on round-1 evidence 0.867 → 0.933 |
| 8 | Prompt v4: asking the price is not a cost concern; "someone away or busy for now" is travel; a timed agent callback plus okay is agreed | Extraction misses on AVT-001, 011, 015, 017, 026 | measured in dev round 2 |

Rows 5–7 were fitted on the round-1 calls, so their before → after numbers are optimistic. Dev round 2 (20 fresh dev calls) and the holdout are the honest check.

## Dev round 1 (15 dev calls, prompt v3, gpt-oss-120b, direct labels on)

| Field | Rules | Direct | Wrong calls and cause |
|---|---|---|---|
| disposition | 1.000 | 1.000 | none |
| sub_disposition | 0.667 | 0.400 | extraction: AVT-001 (husband away read as family), 015 and 026 (price question read as cost concern), 017 (price question over "going out"), 018 (treatment doubts missed) |
| lead_quality | 0.667 | 1.000 | rule: 010, 011, 019, 020 (Not Assessable despite a clear need), 009 (booking with an earlier price question) |
| next_call_at | 0.867 | 0.267 | extraction: 011 ("I'll call you tomorrow afternoon" / "Okay" missed); rule: 023 (explicit 22nd voided by event flag) |

Weighted score: 55.67 / 70. Re-running the new rules (rows 5–7) on the same logged evidence gives 62.0 / 70, with no new API calls.
Direct labels beat the rules only on lead quality, and only before rows 5–7; after them, the rules match or beat direct labels on every field.

## Dev round 2 (20 fresh dev calls, prompt v4, gpt-oss-120b, reasoning effort low)

Scores: disposition 0.80, sub_disposition 0.45, lead_quality 0.75, next_call_at 0.50, exact match 0.25, weighted 42.25 / 70.
Most misses are extraction errors that cascade: three booked appointments read as unconfirmed (AVT-027, 037, 039), "I will see then" / "I need some time" / "I will let you know" not flagged as vague postponement (AVT-028, 032, 046), an acknowledged "call me on the 4th or 5th" marked unacknowledged with no date (AVT-029), and an extra `next_step_cite` key that failed validation twice (AVT-027 fell back; AVT-040 recovered on re-ask).
The model's own reasoning on AVT-037 shows it skimming at low effort ("Return minimal JSON").

Probe: the 6 worst calls re-run at reasoning effort medium got 18 of 24 fields right, against 6 of 24 at low.
Cost: about 1,000 completion tokens per call at medium versus about 380 at low.

| Setup | Counted tokens per 50 (prompt − cached + completion) |
|---|---|
| v4, low effort (round 2, 20 calls) | 166K (212K if the cache never hits) |
| v4, medium effort (probe, 6 calls, cache mostly cold) | 245K |

Groq does not count cached tokens toward rate limits (Groq rate-limit and prompt-caching docs), so "counted" is what the 200K daily limit sees.

## Prompt v5 at medium effort, then voting, v6 and v7

| # | Change | Reason | Before → after |
|---|---|---|---|
| 9 | Reasoning effort medium by default, `max_completion_tokens` 2500 | Low effort skimmed: missed bookings, vague postponements and acknowledgements (round 2) | 6 worst round-2 calls: 6/24 → 18/24 fields (v4) |
| 10 | Prompt v5: 16% shorter; a booked slot the customer accepts counts even with "I'll update you"; "I'll see / let me think / I'll let you know / need some time" are vague; invalid and refusal cites dropped | Pay back part of the medium-effort cost; fix the round-2 reading errors | 4,512 vs 5,390 characters |
| 11 | Parser drops invented `*_cite` keys and unwraps a cite turn sent as `[n]` | Both caused re-asks or a fallback (AVT-027, 040, 028) | each re-ask costs ~4K tokens |
| 12 | Code-review fixes: trim a few very long turns, read a BOM, naive timestamps as IST, tolerate enum spelling drift, re-ask on Groq's JSON-validation 400, a valid callback time always gives Specific Callback, a vague deferral gets +3 days | Independent review of the frozen code; each fixed test-first | rules replay on all logged dev evidence unchanged |
| 13 | A stated day of the month beats a weekday or "next week" given with it | Found after the final run by `verify_run.py` (no gold): AVT-017 "call you on the 26th" came out as Monday the 19th because the model also gave the 26th's weekday | next_call_at 0.76 → 0.78 on all 50; rules only, re-applied from the cache with no API calls |
| 14 | Self-consistency: 5 samples per call (seeds 42–46), evidence majority-voted field by field, rules unchanged | Two identical single-sample runs disagreed on 13/50 calls (5 on disposition) | flips 13 → 5 calls, disposition flips 5 → 0 (prompt v5) |
| 15 | Prompt v6: blocker and invalid-reason definitions copied from the workbook's SUB/D1 wording (temporary absence is travel, clinician suitability is a treatment concern, "too far" is never outside service area) | Family/Travel and Travel/Treatment confusions; voted v5 runs turned "far" into Invalid Lead on AVT-024, 025, 034 | 57.2 / 55.2 → 58.6 / 58.2 on all 50 (two voted runs each) |
| 16 | Rules: an acknowledged callback with no day at all ("I'll call you after that", "next week after Dussehra") is a vague postponement (+3 days, F7/F12) | 8 of 12 next-call misses were the +1/+3 default gap; AVT-020 and 024 had an agreed callback but no time | replayed on both v6 runs: +2 calls each, no losses (58.6 → 59.4, 58.2 → 59.0) |
| 17 | Prompt v7: the primary blocker is the one behind the customer's last stated reason; an objection set aside earlier is dropped; "discuss at home" is family; "away for now" is travel even with a callback; waiting on another procedure is current treatment; "will research the procedures" or "the doctor must review my case first" is a treatment concern; "once she is back" / "in two to five days" is a vague postponement | Sub-disposition misses kept an earlier objection over the final reason (AVT-043, 034) or missed the blocker (AVT-017, 018); next-call misses under-flagged postponements | with row 16 on both: 59.4 / 59.0 → 60.0 / 61.5 on all 50; holdout 58.7 / 57.3 → 59.7 / 62.3 |

Rows 14–17 were made after the holdout had been scored and read, so no clean held-out set is left for them.

Probe on 6 dev calls (3 that low effort got wrong, 3 it got right): 24/24 fields. Counted tokens ≈ 175K per 50 without re-asks, 211K with the one re-ask it had (now fixed by row 11).
That leaves little margin under the 200K daily limit: a long transcript or a cold prompt cache can push a full run over. The runner then writes fallbacks for the rest and says to re-run; finished calls come from the disk cache, so the re-run only pays for the missing ones.

## Final run (prompt v7, 5-sample vote: the submitted `predictions.jsonl`)

**Honest estimate for unseen calls: about 52–60 out of 70.** The low end is the single-sample v5 pipeline on the holdout before
anything was changed after it was scored. The high end is the voted v7 pipeline, whose changes were made after reading holdout
misses, so its holdout number is optimistic.

v7 beat v6 on dev and holdout in both runs, but the sub-disposition itself did not move: v7 fixed AVT-017 and 043 and
broke AVT-001 and 020 (it now picks a final family discussion where the gold keeps the earlier travel constraint). The
gain came from next call (row 16 and the postponement wording), AVT-050's disposition (no longer read as a booking) and
lead quality. Pooling both runs into a 10-sample vote scores 61.1, between the two runs, so it was not adopted. Further
prompt rounds against the same 50 calls were stopped here: the gold's own Family/Travel choices are not consistent enough
to tune against without fitting noise.

### Run-to-run variance

Temperature 0 does not make gpt-oss-120b deterministic on Groq. Same command, fresh caches:

| Pipeline | Calls with any label changed between two runs | Disposition changes | Weighted /70, all 50 (run 1 / run 2) | Holdout /70 (run 1 / run 2) |
|---|---|---|---|---|
| v5, 1 sample | 13 | 5 | 56.7 / 56.2 | 52.3 / 60.7 |
| v5, 5-sample vote | 5 | 0 | 57.2 / 55.2 | 54.0 / 54.0 |
| v6, 5-sample vote | 6 | 0 | 58.6 / 58.2 | 58.7 / 57.3 |
| v7 + row 16, 5-sample vote (submitted) | 9 | 0 | **60.0** / 61.5 | 59.7 / 62.3 |

A single run's holdout score swung by 8 points on identical settings, so the 15-call holdout cannot rank pipelines that
differ by 1–2 points. Voting's main gain is stability: the disposition no longer flips, and the remaining flips are
sub-disposition and next-call calls the samples split on (AVT-013, 032, 040 for sub-disposition).

### Submitted run

`runs/v7_a` (the first of the two runs, chosen before scoring, as for v6) copied to `predictions.jsonl`: 250 API calls,
0 fallbacks, 882 s with two runs sharing the key, about $0.42; 905K prompt tokens (464K cached), 276K completion tokens.

| Split | Disposition | Sub-disposition | Lead quality | Next call at | Exact match | Weighted /70 |
|---|---|---|---|---|---|---|
| All 50 | 0.98 | 0.76 | 0.94 | 0.80 | 0.60 | **60.0** |
| Dev (35) | 0.971 | 0.714 | 0.943 | 0.857 | 0.629 | 60.14 |
| Holdout (15, post-holdout changes: optimistic) | 1.000 | 0.867 | 0.933 | 0.667 | 0.533 | 59.67 |

`verify_run.py`: 0 format errors, 0 replay mismatches (the logged evidence equals the vote over the logged samples), 0 fallbacks;
2 records flagged by the strict date-word check (AVT-014 "Friday", AVT-049 "the 21st"), both with correct callback times.

**Remaining misses (20 calls):** sub-disposition category choice on 12 (Family picked over the gold's Travel on 001, 020;
Travel over Family on 034; Travel over Treatment Concern on 047; Family over Cost on 049; Treatment Concern over Current
Treatment on 038; Travel over Current Treatment on 030; Vague Deferral or a blocker against the gold's Further Discussion,
Treatment Concern or Vague Deferral on 015, 018, 032; AVT-042 and 050 below); next call on 10, mostly the +1/+3 default
(AVT-003, 013, 015, 031, 034, 035, 040, 043, 048); AVT-042 read as a refusal. Invalid Lead, Unable to Assess, Rescheduled,
Online Consultation and Do Not Contact never occur in the 50 labels, so those paths are tested only by unit tests.

## Previous submitted run (prompt v5, single sample)

Kept for the record; the patterns below are from this run.


Setup: prompt v5, gpt-oss-120b, `json_object`, reasoning effort medium, temperature 0, seed 42. Started on a free key
(8 calls before the daily quota ran out) and finished on a paid Developer-tier key with `--tpm 200000`; the TPM setting only
paces requests. 0 fallbacks. The paid part took 90 s for 36 API calls and cost about $0.06; projected counted tokens per 50
calls: 181K, inside the 175K–211K estimate above.

| Split | Disposition | Sub-disposition | Lead quality | Next call at | Exact match | Weighted /70 |
|---|---|---|---|---|---|---|
| All 50 | 0.94 | 0.66 | 0.92 | 0.78 | 0.58 | **56.7** |
| Dev (35) | 0.943 | 0.686 | 0.943 | 0.829 | 0.629 | 58.57 |
| Holdout (15, never used for tuning) | 0.933 | 0.600 | 0.867 | 0.667 | 0.467 | 52.33 |
| Baseline: always the majority label | 0.72 | 0.28 | 0.66 | – | – | – |

Weights: disposition 15, sub-disposition 20, lead quality 15, next call at 20.

**Verification without gold** (`verify_run.py runs/final.jsonl`): 0 format errors, 0 rules-replay mismatches, 0 fallbacks.
4 records were flagged and read by hand: AVT-014 and AVT-049 are correct (the checker's date-word match was too strict),
AVT-030's blocker quote merges two real customer lines into one paraphrase (the cataract follow-up is in the transcript),
and AVT-017 was the date bug fixed as row 13. No invented facts were found.

### Where it still goes wrong (21 calls with at least one miss)

1. **Sub-disposition when several blockers are present (17 misses, the biggest loss).** The model picks a real blocker,
   but not the one the gold treats as primary: Family Discussion vs Travel Constraint (AVT-001, 020, 040 one way;
   034, 043 the other), Travel Constraint vs Treatment Concern (AVT-014, 047), Cost Concern vs Current Treatment or Vague
   Deferral (AVT-038, 032). The workbook's tie-break order lives in the rules, but which blockers are "unresolved" is the
   model's call, and it often keeps one the gold considers settled.
2. **Next call at (11 misses).** Three come from the disposition errors below (no date given at all).
   Five sit on calls whose sub-disposition is also wrong (AVT-013, 015, 034, 040, 043). The other three have the right
   sub-disposition but the wrong default gap. Under F7/F8 the gap does not depend on the sub-disposition: +3 days
   when the customer's final word is a vague postponement (or the next step is a vague deferral or the callback was
   cancelled), otherwise +1. The model read no vague postponement on AVT-019 (it saw a request for information) and
   AVT-024 (it logged "next week after Dussehra" as an agreed callback with no day and did not flag the unresolved event,
   which the rules would have turned into +3), so they got +1
   where the gold has +3; on AVT-048 it read one and gave +3 where the gold has +1. These are extraction misses on one flag.
3. **Short or interrupted calls read as Unable to Assess (AVT-003, 011).** The gold sees enough to say Follow-up Required
   with Family Discussion; the model judged the conversation incomplete, and that costs all four fields on each call.
4. **One refusal call (AVT-042)** read as Not Interested / Explicit Refusal; the gold keeps it as Follow-up Required with a
   treatment concern. **AVT-022** lead quality: Not Assessable vs gold Low.

The holdout score is 6 points under dev, mostly on sub-disposition and next call at (patterns 1 and 2). Dev was used to
fix rules and the prompt, so the holdout number is the better estimate for unseen calls. These misses were not tuned
against after the holdout was scored.
