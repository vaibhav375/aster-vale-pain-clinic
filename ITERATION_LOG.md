# Iteration log

The full record behind `ERROR_ANALYSIS.md`: every measurement, change and run, in the order they happened.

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
| 5 | Not Assessable only when the need is not established (`real_need` false) | Model set `readiness_assessable` false on 4 calls with a clear pain need (AVT-010, 011, 019, 020) | LQ on round-1 evidence 0.667 → 1.0 (replaced by row 20) |
| 6 | A confirmed appointment does not lose High to an earlier price question | Workbook: "a price question resolved before commitment does not prevent High" (AVT-009) | included in row 5 (replaced by row 19: now only an answered price question) |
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

## Prompt v5 at medium effort, then voting, v6 to v11

| # | Change | Reason | Before → after |
|---|---|---|---|
| 9 | Reasoning effort medium by default, `max_completion_tokens` 2500 | Low effort skimmed: missed bookings, vague postponements and acknowledgements (round 2) | 6 worst round-2 calls: 6/24 → 18/24 fields (v4) |
| 10 | Prompt v5: 16% shorter; a booked slot the customer accepts counts even with "I'll update you"; "I'll see / let me think / I'll let you know / need some time" are vague; invalid and refusal cites dropped | Pay back part of the medium-effort cost; fix the round-2 reading errors | 4,512 vs 5,390 characters |
| 11 | Parser drops invented `*_cite` keys and unwraps a cite turn sent as `[n]` | Both caused re-asks or a fallback (AVT-027, 040, 028) | each re-ask costs ~4K tokens |
| 12 | Code-review fixes: trim a few very long turns, read a BOM, naive timestamps as IST, tolerate enum spelling drift, re-ask on Groq's JSON-validation 400, a valid callback time always gives Specific Callback, a vague deferral gets +3 days | Independent review of the frozen code; each fixed test-first | rules replay on all logged dev evidence unchanged |
| 13 | A stated day of the month beats a weekday or "next week" given with it | Found after the final run by `verify_run.py` (no gold): AVT-017 "call you on the 26th" came out as Monday the 19th because the model also gave the 26th's weekday | next_call_at 0.76 → 0.78 on all 50; rules only, re-applied from the cache with no API calls |
| 14 | Self-consistency: 5 samples per call (seeds 42–46), evidence majority-voted field by field, rules unchanged | Two identical single-sample runs disagreed on 13/50 calls (5 on disposition) | flips 13 → 5 calls, disposition flips 5 → 0 (prompt v5) |
| 15 | Prompt v6: blocker and invalid-reason definitions copied from the workbook's SUB/D1 wording (temporary absence is travel, clinician suitability is a treatment concern, "too far" is never outside service area) | Family/Travel and Travel/Treatment confusions; voted v5 runs turned "far" into Invalid Lead on AVT-024, 025, 034 | 57.2 / 55.2 → 58.6 / 58.2 on all 50 (two voted runs each) |
| 16 | Rules: an acknowledged callback with no day at all ("I'll call you after that", "next week after Dussehra") is a vague postponement (+3 days, F7/F12; narrowed by row 19) | 8 of 12 next-call misses were the +1/+3 default gap; AVT-020 and 024 had an agreed callback but no time | replayed on both v6 runs: +2 calls each, no losses (58.6 → 59.4, 58.2 → 59.0) |
| 17 | Prompt v7: the primary blocker is the one behind the customer's last stated reason; an objection set aside earlier is dropped; "discuss at home" is family; "away for now" is travel even with a callback; waiting on another procedure is current treatment; "will research the procedures" or "the doctor must review my case first" is a treatment concern; "once she is back" / "in two to five days" is a vague postponement | Sub-disposition misses kept an earlier objection over the final reason (AVT-043, 034) or missed the blocker (AVT-017, 018); next-call misses under-flagged postponements | with row 16 on both: 59.4 / 59.0 → 60.0 / 61.5 on all 50; holdout 58.7 / 57.3 → 59.7 / 62.3 |
| 18 | Prompts v8–v9: the model lists every reason with its turn and status (open / answered / dropped) and whether the customer called it the main one; Python takes the open reason the customer calls main, else the one raised last, else the workbook order (D4 "final stated main unresolved blocker"). v9 adds four boundary rules (a family member's schedule is travel; "talk at home" is family; a picked visit day answers a timing problem; the doctor reviewing the case is a treatment concern) | Sub-disposition audit: earlier objections kept over the final one, family mentions read as family decisions | sub-disposition 37.5 → 40.3 correct of 50 (mean of runs); see the candidates table |
| 19 | Rules aligned word for word with the workbook: High needs no open blocker even with a booking (LQ High); with no blocker the sub-disposition follows the full order Specific Callback, Information Requested, Vague Deferral, Further Discussion (SUB tie-break); today's date with a past time is rejected, not moved to next month (F6); only the customer's own acknowledged "call me later" with no day is vague, an agent's unscheduled "I'll call you back" is not (F7, EX4) | A line-by-line check of every workbook rule against the code | replayed on all saved runs: no label changes except 2–3 next-call dates per run that had leaned on agent promises (fixed by rows 20–21) |
| 20 | Prompt v10: `readiness_assessable` replaced by `willingness_unknown`, so Not Assessable is exactly the workbook's "need or willingness cannot be established" (code: not `real_need` or `willingness_unknown`); "a patient known to be under 15; a missing age is not exclusion" (D1); F12's "next week after Dussehra" as an undated-event callback | The old field's omitted value meant "not assessable", so the model marked 16–23 calls per run unassessable and the code had to ignore it | `willingness_unknown` fires only on AVT-042, the gold's one such call; AVT-024's next call fixed in 3/3 runs |
| 21 | Prompt v11: an agreed callback's time parts hold every day or time word said for it | About 1 in 6 agreed-callback samples had an empty time although the quote named one (AVT-004 "by tomorrow evening", AVT-035 "day after tomorrow") (F3) | next_call_at 41.7 → 44.0 correct of 50 (mean of three runs each, v10 → v11) |

Rows 14–21 were made after the holdout had been scored and read, so no clean held-out set is left for them.

Probe on 6 dev calls (3 that low effort got wrong, 3 it got right): 24/24 fields. Counted tokens ≈ 175K per 50 without re-asks, 211K with the one re-ask it had (now fixed by row 11).
That leaves little margin under the 200K daily limit: a long transcript or a cold prompt cache can push a full run over. The runner then writes fallbacks for the rest and says to re-run; finished calls come from the disk cache, so the re-run only pays for the missing ones.

## Final round (2026-12-06/07): conformance suite, robustness, second blocker pass, 9 samples

Same v11 evidence throughout; scores are weighted /70 on all 50 for the three v11 runs (a, b, c). The submitted run is a.

| Step | What was done | Result |
|---|---|---|
| Workbook conformance suite | 94 tests, each named after the clause it checks (P2, PAIR, D1–D6, SUB, LQ, F1–F12, EX1–EX6) | 93/94: D3 (a booking fixes a day and a time) was not enforced |
| D3 in `rules.disposition` | A confirmed booking needs a clock time or bounded window; a day alone is a visit intention | AVT-050 disposition and next call fixed; 61.7, 61.7, 62.4 → 62.4, 62.4, 63.1 (0 API calls) |
| Label noise, Task 2 | Relabelled the 50 calls | Whole-call swap: 24/50 → 50/50 after role inference in `parse_turns`; 20% flipped turns 50/50; 30% 47/50 |
| Malformed input | Empty, null or unlabelled transcript, `Z` or offset-less time, other `timezone`, 3,000 turns, Devanagari, numeric ID | All produce valid records; a null transcript crashed into the fallback and is now read as an empty call |
| Re-vote simulation | Draws of k samples from the 15 saved per call, 8 draws each | k=1 61.1, 3 61.4, 5 62.7, 7 62.9, 9 63.1 |
| 9 real samples | 4 extra samples per call on each run, $0.34 per run | 62.7, 62.4, 61.4 vs 62.4, 62.4, 63.1 with 5: dropped |
| Second blocker pass | 3 samples of a short call on Follow-up calls with 2+ open blockers (7–10 per run) | 5-sample runs 62.8, 62.8, 63.5; 9-sample runs 63.5, 62.4, 61.8. Paired over six runs: 7 fixed (AVT-038 ×6, 049), 1 broken (040). Adopted |

Prototype note: the first prototype measurement re-parsed logged evidence, which rebuilds the blocker list from sample 0
instead of the vote (the same trap as the earlier rescoring script) and briefly showed different fixes. Measurements above
use the voted blockers, and the final numbers come from the pipeline itself (`--blocker-samples 3`).

## v11 run before the final round (prompt v11, 5-sample vote)

**Honest estimate for unseen calls: about 52–62 out of 70.** The low end is still the single-sample v5 pipeline on the
holdout before anything was changed after it was scored. The high end is the voted v11 pipeline; its changes were made
after reading holdout misses, so its holdout number is optimistic.

v11 was chosen as the workbook-complete version with the best mean over three runs (61.9; v10 61.5). v9 under the same
rules scores 62.1, but it cannot detect unknown willingness (row 20), so it does not implement the Not Assessable rule
as written; the 0.2-point gap is far inside run-to-run noise.

| Pipeline (current rules) | Calls with any label changed, runs 1 vs 2 | Weighted /70, all 50 (three runs) | Holdout /70 (three runs) |
|---|---|---|---|
| v7 | 9 | 59.6, 61.1 (two runs) | 59.7, 62.3 |
| v9 | 11 | 61.8, 62.6, 62.0 | 63.7, 60.0, 65.0 |
| v10 | 8 | 60.2, 60.8, 63.5 | 59.7, 56.3, 62.3 |
| v11 (submitted) | 6 | **61.7**, 61.7, 62.4 | 59.7, 62.3, 62.3 |

`runs/v11_a` (the first run, fixed as the submission before scoring) copied to `predictions.jsonl`: 253 API calls, 0 fallbacks,
2,864 s with three runs sharing the key, about $0.44; 986K prompt tokens (547K cached), 281K completion tokens. Re-running the
same command from its cache gives a byte-identical file with 0 API calls.

| Split | Disposition | Sub-disposition | Lead quality | Next call at | Exact match | Weighted /70 |
|---|---|---|---|---|---|---|
| All 50 | 0.96 | 0.78 | 0.94 | 0.88 | 0.72 | **61.7** |
| Dev (35) | 0.943 | 0.800 | 0.943 | 0.914 | 0.771 | 62.57 |
| Holdout (15, post-holdout changes: optimistic) | 1.000 | 0.733 | 0.933 | 0.800 | 0.600 | 59.67 |

`verify_run.py`: 0 format errors, 0 replay mismatches, 0 fallbacks; 3 records flagged by the strict date-word check (AVT-014
"Friday", AVT-023 "the 22nd", AVT-049 "the 21st": the model added the date's weekday), all with correct callback times.

**Remaining misses (14 calls):** sub-disposition category on 11 (Family over the gold's Travel on 020; Travel over Family on
034; Family over Cost on 049; Cost or Travel over Current Treatment on 030, 038; Specific Callback over Family on 004; Travel
over Specific Callback on 026; a blocker against the gold's Information Requested or Vague Deferral on 013, 032, where the
gold departs from the written rule; AVT-042 and 050 below); AVT-042 read as a refusal (so Low, not Not Assessable); AVT-050
read as a booking; AVT-022 lead quality Medium for the gold's Low; next call on 6 (AVT-013, 034, 040, 042, 048, 050).

## Previous final run (prompt v7, 5-sample vote)

v7 beat v6 on dev and holdout in both runs, but the sub-disposition itself did not move: v7 fixed AVT-017 and 043 and
broke AVT-001 and 020 (it now picks a final family discussion where the gold keeps the earlier travel constraint). The
gain came from next call (row 16 and the postponement wording), AVT-050's disposition (no longer read as a booking) and
lead quality. Pooling both runs into a 10-sample vote scores 61.1, between the two runs, so it was not adopted. An audit
of the 12 misses (below) later showed the gold is not inconsistent: AVT-001 and 020 follow the written rule, and v7 broke
them by reading any mention of a family member as a family discussion.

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

### v7 run (was submitted before v11)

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

### Sub-disposition audit (v7 run, 12 misses)

Each miss was read against the workbook's SUB definitions and tie-break, and against similar calls. The gold contradicts
the written rule on none of them; 11 are model errors, 1 is a judgement call.

| Call | Gold | v7 | What the transcript shows | Verdict |
|---|---|---|---|---|
| AVT-001 | Travel Constraint | Family Discussion | Husband is away and she can't come alone ("temporary absence of a companion") | model: a family member mentioned is not a family decision |
| AVT-020 | Travel Constraint | Family Discussion | Clinic hours clash with office; "ask my wife" is about her work timing | model: same confusion |
| AVT-034 | Family Discussion | Travel Constraint | "Far" early; final step "then I will talk at home" | model: kept the earlier objection |
| AVT-047 | Treatment Concern | Travel Constraint | Will try to reach despite distance; doctor must first review his case (stents, refused elsewhere) | model: kept the earlier objection |
| AVT-032 | Vague Deferral | Cost Concern | Mid-call price question; final "I'll see, I need some time" | model: a price question is not a cost concern |
| AVT-038 | Current Treatment | Treatment Concern | On another doctor's medicines and insole; wants the urine problem solved first | model: kept an earlier objection |
| AVT-030 | Current Treatment | Travel Constraint | Waiting for the mother's cataract follow-up first | model: missed the current treatment |
| AVT-018 | Treatment Concern | Vague Deferral | Root-cause and procedure questions unanswered; will research the treatments | model: missed the blocker |
| AVT-050 | Travel Constraint | Further Discussion | "I'm travelling now, I'll return on the 20th" | model: missed the blocker |
| AVT-015 | Further Discussion | Vague Deferral | Line drops after the agent asks about a visit; no customer postponement | model: invented a postponement |
| AVT-042 | Treatment Concern | (Not Interested) | "Only when you tell me will I want it. Forget it." is conditional | model: conditional refusal read as final |
| AVT-049 | Cost Concern | Family Discussion | Insurance is the open question; also "discuss it at home" | judgement: both blockers live, gold picks the main one |

So prompt work on this label is still worth doing; the errors are the model misapplying the rule, mainly by keeping an
earlier objection over the final one (4 calls), reading any family mention as a family decision (2), and missing a
blocker that is stated plainly (3).

### Candidates after the audit (judged against v7 by a rule written before the runs)

Rule, fixed in advance: a candidate replaces v7 only if, over three runs each, it fixes at least 4 more sub-disposition
calls than it breaks (4-0 or 5-1, counting only calls that are right or wrong in every run), loses no more than one call
on any other field, and does not lower the mean score. At most three candidates, then freeze. v7 baseline: two runs,
60.0 and 61.5 (mean 60.75).

| Candidate | What changed | Sub fixed / broken (stable) | Mean correct sub / LQ / next call | Runs (all 50) | Holdout | Passes |
|---|---|---|---|---|---|---|
| v8 | Model lists every reason with turn and status (open / answered / dropped); Python picks the open one raised last | 3 / 1 (001, 018, 050 / 026) | 40.3 / 48.3 / 42.7 | 61.9, 63.4, 61.9 | 62.3, 63.7, 61.0 | no |
| v9 | v8 plus four boundary rules (family member's schedule is Travel; "talk at home" is Family; a picked day answers a timing problem; doctor reviewing the case is Treatment Concern) | 2 / 0 (001, 018) | 40.3 / 48.3 / 43.3 | 62.6, 63.0, 62.4 | 63.7, 60.0, 65.0 | no |
| v8, reasoning effort high | Same prompt, more reasoning per call | 3 / 5 | 31.0 / 41.7 / 31.7 | 48.7, 53.1, 49.6 | 52.7, 49.3, 54.0 | no: 21-22 of 50 calls per run returned empty output and fell back |

v8 and v9 both score about 2 points higher than v7 on average and v9 breaks no stable call, but neither reaches the
4-call margin that a sample of 50 needs before a gain can be told apart from run-to-run noise (v7 alone differs on 9
calls between two identical runs). High effort is not usable on this key: the reasoning ran past the output cap on
almost half the calls.

That margin rule was our own guard against noise, not a workbook requirement. The submission instead follows the workbook
first (rows 19–20, which need prompt v10 or later) and then takes the best mean: v10 and v11 were run three times each
under the aligned rules, and v11 was submitted (see "Final run" above).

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
