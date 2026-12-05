# Aster Vale call labelling and caller gender: design

Date: 2026-12-05. Status: draft for approval. Read by a fresh reviewer acting as the builder; their questions are answered below.

**Calls made by Claude, not the user (check these while reading):**
1. The default run must fit a fresh free key without relying on the prompt cache (section 3), which means a shorter prompt (about 1,200 tokens) and the direct-labels comparison switched off in the submitted run (5.2).
2. Transcripts too long for one request lose turns from the middle, keeping the start and the end (5.2).
3. The fallback record uses the most common gold labels (5.6).
4. Task 2's definitions of "caller", "primary caller" and Unknown (7.1), and its starting weights and thresholds (7.3).
5. Claude drafts the Task 2 reference labels, and the user reviews about 20 of them (7.4).
6. The 2-day schedule drops the second full run that would check run-to-run stability (section 6).

Source of truth for every label rule: the workbook
`/Users/vaibhav/Downloads/FDE Hiring Assignment — Aster Vale Pain Clinic — Candidate.xlsx`,
sheets **Assignment**, **Label Rules** and **50 Labeled Calls** (policy version assignment-v2).
This doc refers to rules by their workbook IDs (D1–D6, the tie-break lists, the lead-quality order,
F1–F12, EX1–EX6) instead of restating them. When this doc and the workbook disagree, the workbook wins.

A copy of the 50 labeled calls as JSONL (gold `"null"` converted to JSON `null`) is at `data/labeled.jsonl`.

## 1. Intent

This is a hiring assignment for a Forward Deployed Engineer role. There are two tasks:

1. **Task 1 (graded by the hiring team):** a reproducible runner that labels pain-clinic call transcripts with
   `disposition`, `sub_disposition`, `lead_quality` and `next_call_at`, using an open model on Groq.
   70 of the 100 points are label accuracy on **50 unseen calls**, run by the hiring team with the frozen submission.
   The other 30 points cover a runnable implementation (15), error analysis and iteration (10), and clarity and reproducibility (5).
2. **Task 2 (named by the user as the assignment's second task; not in the workbook):** logic that identifies the caller's
   gender from the same transcripts **without a transformer-based model**. No spec, data or labels were given.
   It goes into the same submission as a separate module with its own command, documented in the README after Task 1.

The point of the design: generalise to unseen calls, never lose a record, and show an experienced engineer's method,
with measured baselines, a clear error analysis and honest limits.

## 2. Goals, non-goals, anti-goals

**Goals**
- Task 1: high accuracy per field on unseen calls, with `next_call_at` (20 pts) and `sub_disposition` (20 pts) prioritised.
- Task 1: every input record produces exactly one valid output record, even when the API fails or the daily quota runs out.
- Task 1: runs end to end on a **free Groq key**, which is the only key the user has.
- Task 2: Female / Male / Unknown per call, with a confidence level and the transcript lines that decided it.
- Both: a short written error analysis with numbers, plus a README a reviewer can follow in one pass.

**Non-goals**
- No UI, no service, no database. Command-line scripts only.
- No tuning against the 50 labeled calls by ID, hash or personal details (forbidden by the workbook).
- No audio processing. Only text transcripts exist.

**Anti-goals (a failure even if the code runs)**
- Any output record with keys other than the five required ones, or a missing, duplicate or unparseable record (each scores 0).
- Gold labels used as model input, or per-record hard-coding.
- API keys or secrets anywhere in the submission.
- A gender label presented as fact when the evidence is missing. Unknown is a valid answer.
- Task 2 output mixed into the Task 1 predictions file. Task 1 records must keep exactly five keys.

## 3. Constraints

From the workbook (Assignment sheet):
- Open model on Groq, exact model ID recorded. The user supplies the key; read it from `GROQ_API_KEY`.
- Input JSONL fields: `transcript_id`, `call_started_at`, `timezone`, `transcript`.
- Output JSONL: one object per input with exactly `transcript_id`, `disposition`, `sub_disposition`, `lead_quality`,
  `next_call_at` (ISO 8601 with seconds and `+05:30` offset, or JSON `null`).
- No external search, no manual correction, no per-record logic. Few-shot examples may come from the training data only.
- Submit: code, full prompts, few-shot examples, pre- and post-processing, all deterministic logic, a README with
  **one command** (input JSONL path in, prediction JSONL out), dependency versions, model ID, temperature and settings,
  retries, JSON parsing and timeouts. Predictions for all 50 labeled calls. A concise error analysis with per-field
  accuracy, whole-record exact match, failure patterns, changes made, runtime, tokens and cost.

From Groq's free tier, checked on Groq's rate-limits page on 2026-12-05, for `openai/gpt-oss-120b`:
- 30 requests/min, 1,000 requests/day, **8,000 tokens/min, 200,000 tokens/day**.
- A single request larger than the per-minute token limit fails with 413 every time; retrying never helps.
- Cached prompt tokens do not count toward limits, but cache hits are not guaranteed.
- Limits apply per organization, so extra keys in the same account share one budget. Groq's Acceptable Use Policy forbids
  going beyond rate limits "by registering multiple accounts or orchestrating usage between multiple organizations".
  So: one key, one account. Each model has its own quota, so `openai/gpt-oss-20b` can take development load.

Measured on the 50 labeled calls (characters ÷ 3.5 to 4.2, an estimate; the real count comes from the first API calls):
- Transcript tokens: median about 1,800–2,200, maximum about 2,700–3,300.
- One call per transcript with a 2,200-token prompt and 1,500 max output: median about 5,900, maximum about 7,000. That fits under 8,000, barely.
- A full 50-call pass: about 255K tokens uncached, about 145K if the fixed prompt is cached. That allows **about one full pass a day**.
- **Design target (decided after review):** the default run must finish 50 calls in one unattended run on a fresh free key
  **without counting on cache hits**, because the hiring team's key tier is unknown. That means an average of at most about
  3,600 tokens per call (50 × 3.6K = 180K, 10% under the daily cap): prompt about 1,200 tokens, transcript about 2,000,
  output about 400. See 5.2 for how.

Task 2: no transformer-based model of any kind (rules out gpt-oss, BERT-family models and spaCy `trf` pipelines).
Regex and offline lookup tables are fine.

Environment: Python 3.10 or later (3.12.6 is installed locally). Standard library first. Each extra dependency must earn its place.

## 4. Approaches considered

### Task 1

| Approach | Trade-off | Decision |
|---|---|---|
| A. One prompt outputs all four labels | Simplest. Leaves the model to apply precedence, valid pairs and date arithmetic (weekday offsets, earliest date of a window, seconds kept for "in 15 minutes"), which are known weak spots, and gives no explanation. | Not chosen as the system. Measured inside B as a comparison (below). |
| **B. One structured "evidence" call per transcript, then Python rules** | The model answers small questions with a fixed-choice answer, a short quote and a turn number. Python applies D6, valid pairs, tie-breaks, the lead-quality order and F1–F12. Matches the workbook's own hint, can be tested rule by rule, and costs the same tokens as A. | **Chosen.** |
| C. Three or four focused calls plus a checking call | Possibly a little more accurate. Costs 3–4× the tokens, which breaks the free tier (several days per pass, and the hiring team's run could fail partway). | Rejected on cost. |

**Built-in comparison of A and B:** the same call also returns the model's own direct guess for all four labels.
Every run therefore scores "model decides" against "Python decides" per field at almost no extra cost. The final output
uses Python's answer for a field unless the model's direct answer is better on both the dev set and the holdout (section 6).

**Evidence that B's rules are safe for `next_call_at`:** of the 36 Follow-up calls, 29 gold times were traced directly to rules
F3–F10 once three facts were known: was the time acknowledged, is it a callback or a visit plan, is it vague.
The other 7 contain no time words and match the vague-postponement default (F7), which was not confirmed line by line.
The date arithmetic never needs the model; only those three facts do.

**Open-source check (2026-12-05).** Nothing beat the plan for Task 1:
- Date libraries (dateparser, ctparse, Recognizers-Text, Duckling) either clash with F5's defaults, are unmaintained
  (Recognizers-Text Python's last release was a 2019 alpha), or need a server or Java runtime. dateparser may be used only as a test cross-check.
- Instructor saves a few lines but each retry is another full ~6K-token call.
- DSPy needs hundreds of calls to tune a prompt, and full-transcript examples break the 8K per-request ceiling.
- promptfoo cannot express the scoring rules more simply than a short script.
- Dograh's open-source disposition extractor is a single-label pick plus validation, a subset of B.

### Task 2

| Approach | Trade-off | Decision |
|---|---|---|
| **A. Weighted cue scorer in plain Python** | Transparent, needs no labels, abstains when evidence is missing. | **Chosen.** |
| B. Same cues with weights learned by a weak-supervision tool (Snorkel) | Unstable with 50 calls, extra dependency, no gain. | Rejected. |
| C. Word-statistics classifier (TF-IDF with Naive Bayes or logistic regression) | Tested on the 43 calls with a clear agent cue, with cue words removed: leave-one-out balanced accuracy 50% (NB) and 48% (LR), with 0% of female callers found. A coin flip. | Rejected, with the test result kept in the write-up as evidence for using Unknown. |

**Cue scan results on the 50 calls:**
- The agent's "ma'am"/"sir" appears in 48 of 50.
- The caller's own kin words appear in 9, agreeing with the agent cue in 9 of 9.
- Self-introduced names appear in 9 calls. They agree with the agent cue in all 8 calls that have both, and are the only cue in AVT-039.
- Hindi verb endings: 0 hits (the transcripts are fully translated), so that cue is dropped.
- Customers say "sir"/"ma'am" to the agent up to 21 times per call, so customer-side address words must never count.

**Open-source check:**
- `gender-guesser` (an offline first-name dictionary with an India setting, no model inside, GPLv3) is the name lookup, if it passes the coverage test in 7.4.
- `naampy` is out. Its August 2026 version gives population-level scores from downloaded models and says it does not assign gender to individuals.

## 5. Task 1 design

### 5.1 Pipeline

```
input JSONL
  → validate input fields
  → preprocess transcript   (number turns, collapse repeated filler lines such as "Hello. Hello.")
  → evidence call to Groq   (static prompt first, transcript last; strict JSON schema)
  → validate evidence       (schema + each quote must appear in the transcript)
       ↳ on failure: re-ask once; if it fails again, use the fallback record
  → Python rules            (disposition → sub_disposition → lead_quality → next_call_at)
  → write exactly five keys per record
predictions JSONL  (+ a side log per record: evidence, direct labels, tokens, timing, any fallback reason)
```

- **Cache and resume:** store each transcript's raw API result on disk, keyed by transcript ID plus a hash of the
  transcript and the prompt version. A re-run skips finished records, so a run cut short by the daily cap resumes the next day.
- **One command:** e.g. `python label_calls.py INPUT.jsonl OUTPUT.jsonl`. The builder picks the flags (model override for dev
  runs, cache directory, slice of records), but the default command must need nothing except `GROQ_API_KEY`.

### 5.2 Model call settings

- Model `openai/gpt-oss-120b` (production tier). Call GET `/models` at startup and fail clearly if it is unavailable.
  No silent switch to another model in the default run. A `--model` flag lets dev runs use `openai/gpt-oss-20b`, which has its own quota.
- `temperature` 0, `top_p` 1, `seed` 42, `reasoning_effort` "low", `max_completion_tokens` about 1,000 (tune on the smoke test),
  `response_format` strict `json_schema` (all fields required, `additionalProperties: false`), no streaming, no tools.
- SDK `groq` 1.7.0 plus `pydantic` v2. Pin both in `requirements.txt`. Confirm on the smoke test that Groq accepts the strict schema
  for gpt-oss (nullable fields included); if not, fall back to JSON mode plus Pydantic validation.
- **Token budget:** average about 3,600 per call (section 3). Prompt about 1,200 tokens; quotes capped at about 15 words;
  the direct-labels comparison (5.3, item 9) is **on in dev runs and off in the default run**.
- **Per-request ceiling:** prompt plus transcript plus `max_completion_tokens` must stay under about 7,500.
  This assumes Groq counts reserved output tokens toward the 8K check, which is not confirmed.
  If an unseen transcript would exceed it, drop turns from the middle, keep the opening turns and the closing turns
  (where outcomes and callbacks are agreed), insert a marker such as `[… 23 turns omitted …]`, and log it.
- **Throttling:** client-side, at most 8,000 tokens per rolling minute (configurable for paid keys). Honour `retry-after` on 429.
- **Daily cap:** if a 429 says to wait longer than a set ceiling (e.g. 2 minutes), stop calling, write fallback records for what is left
  so the output file is complete, mark them in the side log, and print how to resume.
- `finish_reason == "length"` counts as a failure (re-ask once, then fallback).

### 5.3 Evidence schema (what the model returns)

Every judgement field has the shape: `answer` (a fixed set of choices that always includes `unclear`), `quote`
(verbatim, short), `turn` (number), `speaker` (agent / customer / other). Fields, grouped by the question they answer:

1. **Invalid lead:** none, wrong contact, no pain need, outside service area, under 15, test enquiry.
2. **Final refusal:** none, explicit refusal, do-not-contact request, conditional or softened refusal (AVT-042's "Forget it" stays Follow-up).
3. **Assessable:** was there enough conversation to judge the call (for Unable to Assess / Incomplete Conversation, and the Not Assessable lead quality)?
4. **Appointment:** was a date and time mutually confirmed (not just proposed), and as clinic visit, online consultation or reschedule?
5. **Blockers:** list of blockers raised (family discussion, cost, travel, current treatment, treatment concern), each with quote, turn
   and whether it is still unresolved at the end, plus the model's pick of the final primary blocker.
6. **Follow-up type** when no blocker applies: specific callback, information requested, vague deferral, further discussion.
7. **Lead-quality signals:** real pain need (yes/no), commitment level (explicit commitment to a feasible slot 0–6 days out,
   deferral beyond 30 days, curiosity only, refusal, none), unresolved blocker (yes/no).
8. **Callback:** final status (agreed, amended, cancelled, none, vague), who proposed it, whether the other side acknowledged it,
   callback or visit plan, conditional or not, verbatim phrase and turn, and its parts:
   day reference (today, tomorrow, day after), weekday, week qualifier (this, next), day of month and month,
   part of day, clock hour and minute, relative amount and unit (minutes, hours, days, weeks, months).
9. **Direct labels:** the model's own `disposition`, `sub_disposition`, `lead_quality` and `next_call_at`, for the comparison only.

### 5.4 Python rules

- **Disposition:** apply D6 precedence (Invalid Lead > Not Interested > Appointment Scheduled > Follow-up Required > Unable to Assess)
  to the evidence.
- **Sub-disposition:** must form an allowed pair with the disposition (Label Rules). When several apply, use the workbook's tie-break order.
  If the model's primary blocker is not among the unresolved blockers, fall back to the tie-break order.
- **Lead quality:** the workbook's order: Not Qualified (Invalid Lead), Not Assessable, Low, High, then Medium as the default.
- **`next_call_at`:** a resolver for F1–F12 in `Asia/Kolkata` via `zoneinfo`, computed from `call_started_at`.
  It covers null for Invalid / Not Interested / Unable to Assess (F2), the final acknowledged callback with amendments replacing
  earlier times (F3, F9), a separate callback allowed alongside an appointment (F3), past or unacknowledged times rejected (F6),
  vague postponement as +3 days 11:00 (F7), the +1 day 11:00 default (F8), relative minutes and hours with seconds kept (F10),
  the earliest date of a two-date window (F10), months (F11) and conditional timing ignored (F12).
  Output format: `YYYY-MM-DDTHH:MM:SS+05:30`.
- **Calibration cases from the 50 calls** (used as short prompt examples and as tests of the resolver, never as ID lookups):
  - AVT-047: "send me the report, I will tell you in 15 minutes" counts, giving 14:26:01. Define "conditional" narrowly.
  - AVT-019: "two to five days" is vague (F7), not a two-date window.
  - AVT-041: an agent proposal with no reply is rejected, so the default F8 applies.
  - AVT-050: a visit date ("I'll meet you on the 21st") is not a callback, so the default F8 applies.
  - AVT-023 and AVT-004: an agent's date or "tomorrow evening" followed by "Okay" counts.
  - AVT-022: "I will call you myself" is vague, giving +3 days, and the caller is Low.
  - AVT-006: "maybe it will take another month or two" is a tentative visit estimate, so it is vague (+3 days), not F11,
    and the deferral beyond 30 days makes the caller Low.
  - AVT-001: "husband away, can't come alone" is Travel Constraint, not Family Discussion.
  - AVT-029: "the 4th or 5th" gives the 4th at 11:00. AVT-044: "this evening" gives the same day at 18:00.

### 5.5 Prompt

- The system prompt holds a compact form of the rules the model needs for the evidence questions, the definitions of each choice,
  and short examples taken from training transcripts (snippets of a few turns, not whole calls).
- Static text first, transcript last, so Groq can cache the prefix. Target under about 2,000 tokens for everything but the transcript.
- Prompts live as plain files in the submission and carry a version string that is part of the cache key.

### 5.6 Fallback record

Used only when the API or validation fails twice, or when the daily cap is hit. Values are the most common gold labels:
Follow-up Required / Travel Constraint / Medium / call start + 3 days at 11:00.
Fallbacks are counted and reported in the error analysis.

## 6. Task 1 evaluation and iteration

- **Split:** a fixed, stratified 35 dev / 15 holdout split of the 50 labeled calls (fixed seed). Iterate on dev only.
  Score the holdout at checkpoints, not after every change.
- **Schedule (the user has 1–2 days and a free key):** everything that needs no API comes first and runs in parallel:
  the rules engine, the `next_call_at` resolver, all unit tests, the scorer, and all of Task 2.
  - **gpt-oss-20b (own 200K/day quota):** plumbing, schema checks and early prompt drafts, up to about two full passes a day.
  - **gpt-oss-120b, day 1 (about 180K):** a 3-call smoke test to measure real tokens per call, cache hits and output length,
    then two or three 15-call dev slices.
  - **gpt-oss-120b, day 2 (about 180K):** one full 50-call run with the frozen code. It produces the submitted predictions,
    and its 15 holdout calls give the holdout score.
  - Dropped for time: the second full run to measure run-to-run agreement. The write-up says so.
- **Key handling:** the user puts their own `GROQ_API_KEY` in a `.env` file in the project folder. It is git-ignored and never
  part of the submission. The runner reads only the environment variable; dev commands load `.env` into the shell first.
- **Metrics:** per-field accuracy; sub-disposition credited only with the correct parent; whole-record exact match;
  the weighted score out of 70; confusion tables; 95% confidence intervals (about ±11 points at n=50, about ±20 at n=15).
  Always print the baselines next to results (always Follow-up 72%, always Travel Constraint 28%, always Medium 66%,
  lead quality derived from disposition 94%).
- **Comparison:** per field, the score of Python's rules against the model's direct labels on dev and holdout.
- **Unit tests** (no API needed): every F-rule, EX1–EX6 from the workbook, the calibration cases above, D6 precedence,
  valid pairs, the lead-quality order, and synthetic evidence for the classes missing from the 50 calls
  (Invalid Lead subtypes, Unable to Assess, Do Not Contact, Online Consultation, Rescheduled).
- **Error analysis:** group errors by cause (extraction wrong, rule gap, gold ambiguity), with counts and a one-line example each.
  Report runtime, tokens (prompt, cached, completion) and cost at Groq prices.

## 7. Task 2 design

### 7.1 Definitions (calls made here, no spec was given)

- **Caller** means the person speaking on the customer side.
- If the phone changes hands, the **primary caller** is the one with the most customer-side words, and the call gets `mixed_call: true`.
- The label means "gender as presented in the conversation". Output is Female, Male or Unknown.

### 7.2 Cues, in order of strength

1. **Agent's address to the caller**
   - What counts: "ma'am", "madam", "sir", and "Mr." / "Mrs." / "Ms." used as a form of address. Only the agent's lines count.
   - Excluded: third-person uses such as "the madam will tell you" (AVT-015, about the doctor) or "ma'am has had tears".
   - Scored by the share of female forms among all forms, so one slip in a long call does not flip it.
2. **The caller describing themselves through a relative**
   - What counts: "my husband" means Female, "my wife" means Male, "I'm her son" means Male, "as a mother" means Female.
   - Excluded: statements about the patient ("my mother has knee pain").
3. **The caller's name**
   - Sources: a self-introduction ("My name is Zayan", AVT-039), or the agent reading it back ("Rayan Venn… Rayan ji", AVT-015; "Mr. Pranav", AVT-049).
   - Excluded: names given for the patient ("tell me the patient's good name").
   - Lookup: `gender-guesser` with the India setting. A small ending-based rule for Indian names (e.g. -a, -i, -ee often female) is a weak backup.
4. **Nothing found:** Unknown, with the reason "no gender cue".

### 7.3 Scoring

- Each cue adds signed points (female negative, male positive, or the reverse), capped per cue.
  Starting weights to tune against the reference labels in 7.4:
  - kin self-reference ±3.0
  - name: up to ±2.5, by lookup certainty
  - agent address: ±2.0 × (2 × share − 1) with three or more address words, ±1.0 × (2 × share − 1) with one or two
- Confidence: |score| ≥ 3 high, 1.5–3 medium, 0.75–1.5 low (still labelled), below 0.75 Unknown.
  Two strong cues that disagree give Unknown.
  A single agent "sir" with nothing against it (AVT-042) gives a low-confidence label, not Unknown.
- **Handoffs:** split the call where the agent's address form switches and stays switched, or where the customer side hands over
  ("giving the phone to my husband", "I am her husband speaking"). Score each segment and report the primary caller.
  AVT-002, AVT-008 and AVT-015 are the known cases to test.

### 7.4 Output and checks

- Separate command and separate file, e.g. `python caller_gender.py INPUT.jsonl GENDER.jsonl`, one record per call:
  `transcript_id`, `caller_gender`, `confidence`, `mixed_call`, `evidence` (list of turn number, speaker, line, cue type), `reason`.
- Dependencies: standard library regex plus `gender-guesser`. No spaCy.
- **Coverage test first:** check `gender-guesser` against the 10 caller names in the data (Zayan, Rayan, Farina, Nalin, Mala,
  Meera, Nandita, Sameer, Naren, Pranav). If it misses several, use a small hand list plus the ending rule instead.
- **Reference labels:** there is no gold. Claude drafts reference labels for all 50 by reading the calls, independently of the scorer's code.
  The user has agreed to review every disagreement with the scorer and the 10 lowest-confidence calls (about 20 calls),
  and weights are tuned only after that review.
- **Report:** accuracy against the reference, coverage (labelled versus Unknown), accuracy by confidence level,
  agreement between independent cues, and the word-statistics test result from section 4 as the reason for abstaining.

## 8. Deliverables

1. Task 1 code, prompts, few-shot snippets, `requirements.txt`, README (one command, settings, retries, parsing, timeouts,
   expected runtime on a free key: about 35–50 minutes because of the 8K tokens/min limit).
2. `predictions.jsonl` for all 50 labeled calls, produced by the final frozen code.
3. Error analysis (Markdown): per-field accuracy, exact match, weighted score, baselines, the comparison of rules against direct labels,
   failure patterns, changes made, runtime, tokens, cost.
4. Task 2 code, its output for the 50 calls, and a short write-up of method, checks and limits.
5. No secrets anywhere. `.env` (if used) is git-ignored and absent from the submission.

## 9. Left to the builder

- File and folder layout, module names, CLI flag names, test framework, and whether to `git init` for history.
- Exact prompt wording, the number and choice of prompt examples within the token budget, and the exact JSON schema field names.
- Retry counts, timeouts, the throttle algorithm and the daily-cap wait ceiling.
- Exact Task 2 regexes, weights and thresholds, tuned against the reference labels.
- How the side log is formatted.

## 10. Risks

- **Hiring team on a free key:** 50 unseen calls may hit the 200K tokens/day cap. The prompt-cache layout, the token budget,
  the resumable cache and the fallback records cover it. The README states the expected runtime and how to resume.
- **Groq counting reserved output tokens toward the 8K single-request check:** unconfirmed. The budget assumes it does.
- **Classes missing from the training data** (Invalid Lead, Unable to Assess and others): handled only by the written rules and synthetic tests.
  Accuracy on them is unmeasured.
- **Task 2 has no true labels:** reported accuracy is against Claude's reference labels checked by the user, not ground truth.
- **Small samples:** differences under about 10 points on 50 calls, or 20 points on 15, are within noise.
