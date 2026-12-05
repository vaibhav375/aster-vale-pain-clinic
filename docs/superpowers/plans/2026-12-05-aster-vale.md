# Aster Vale Call Labelling and Caller Gender Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A reproducible Groq runner that labels pain-clinic call transcripts (disposition, sub-disposition, lead quality, callback time), plus a rule-based, non-transformer caller-gender scorer, both delivered as one submission.

**Architecture:** Task 1 makes one strict-JSON "evidence" call per transcript to `openai/gpt-oss-120b`. The model fills fixed-choice fields with short quotes and turn numbers, and returns callback times as parts (day, weekday, hour…), never computed dates. Pure Python then applies the workbook's precedence, valid pairs, lead-quality order and callback rules F1–F12. Task 2 is regex cues plus an offline name list, combined into a capped score that abstains (Unknown) when evidence is missing.

**Tech Stack:** Python 3.12 (3.10+ supported), `groq` 1.7.0, `pydantic` v2, `pytest`, `gender-guesser` 0.4.0 (Task 2 only), standard library `zoneinfo`, `re`, `json`, `difflib`.

**Spec:** `docs/2026-12-05-aster-vale-design.md`. Rule source of truth: the workbook `/Users/vaibhav/Downloads/FDE Hiring Assignment — Aster Vale Pain Clinic — Candidate.xlsx`, sheet **Label Rules** (rule IDs D1–D6, SUB, LQ, F1–F12, EX1–EX6). Read both before starting.

## Global Constraints

- Project root is the folder this plan sits in (`docs/superpowers/plans/` is two levels down). Run Python as `.venv/bin/python`.
- Output records have exactly these keys, in this order: `transcript_id`, `disposition`, `sub_disposition`, `lead_quality`, `next_call_at`.
- `next_call_at` is `YYYY-MM-DDTHH:MM:SS+05:30` or JSON `null`. It is never the string `"null"`. All date maths happens in `Asia/Kolkata`, from `call_started_at`.
- Only `transcript_id`, `call_started_at`, `timezone` and `transcript` may reach the model. Gold labels are never inputs. No logic is keyed on transcript IDs, hashes or names.
- Default model is `openai/gpt-oss-120b`, with no silent model switch. Settings: `temperature=0`, `top_p=1`, `seed=42`, `reasoning_effort="low"`, `max_completion_tokens=1000`, strict `json_schema`, no streaming, no tools.
- Free key limits are 8,000 tokens/min and 200,000 tokens/day per model. Any single request over 8,000 tokens fails with 413 every time. Use one key and one account; Groq's Acceptable Use Policy forbids multi-account quota stacking.
- `GROQ_API_KEY` lives in `.env`, which is git-ignored, never printed and never in the submission. Load it with `set -a; . ./.env; set +a` before live commands.
- Task 2 uses no transformer model of any kind, and no spaCy.
- Every commit message ends with this trailer:

  ```
  Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
  ```

  Pass it as a second `-m`.
- Plain, short README and report prose. Numbers, not adjectives.

## Review Focus

1. **An unseen transcript much longer than any training call (11.5K chars max).** The request must stay under the per-request ceiling: drop turns from the middle and keep the start and the end. Test: Task 6, `test_render_trims_middle_of_long_transcript`.
2. **The daily quota runs out mid-run (429 with a long `retry-after`).** The output must still hold every input ID, with the rest as fallbacks and a resume hint. Test: Task 9, `test_daily_quota_mid_run_writes_all_records`.
3. **The model cites a quote that isn't in the transcript, or a turn number out of range.** No crash; log it. Test: Task 9, `test_bad_cites_are_logged_not_fatal`.
4. **A callback crossing a month or year boundary** (Dec 30 + "day after tomorrow"; "the 2nd" said on Dec 28). Correct calendar dates. Test: Task 3, cases 30–31.
5. **`call_started_at` in another offset (e.g. `Z`).** Convert to IST; output is always `+05:30`. Test: Task 3, case 39.

---

## File Structure

```
.gitignore                 .env .venv/ .cache/ runs/ __pycache__/ .pytest_cache/ research_notes/ reports/ submission.zip
.gitattributes             docs/ export-ignore   (docs stay in git, out of the submission zip)
requirements.txt           exact pins
README.md                  Task 11
label_calls.py             Task 1 CLI   (INPUT.jsonl OUTPUT.jsonl)
evaluate.py                scoring, split, checks, id printing
caller_gender.py           Task 2 CLI   (INPUT.jsonl OUTPUT.jsonl)
labeler/__init__.py
labeler/io.py              read inputs (4 fields only), write JSONL
labeler/schema.py          Pydantic evidence models + strict JSON schema for Groq
labeler/when.py            date parts → datetime (F4, F5, F6, F10, F11)
labeler/callback.py        next_call_at (F1–F3, F7–F9, F12)
labeler/rules.py           disposition, sub_disposition, lead_quality, fallback, output validation
labeler/preprocess.py      turn parsing, filler collapse, middle trim, token estimate
labeler/llm.py             Groq client, throttle, retries, disk cache
labeler/pipeline.py        prompt building, per-record flow, run()
labeler/prompts/system.md  static system prompt (first line: <!-- prompt-version: vN -->)
labeler/prompts/user.md    per-call template
gender/__init__.py
gender/cues.py             address, kin and name cues
gender/score.py            scoring, handoff segments, confidence
gender/reference.jsonl     Claude-drafted, user-reviewed reference labels
tests/factories.py         W(), CB(), EV() evidence builders
tests/test_*.py
data/labeled.jsonl         exists (gold, 50 calls)
data/input_50.jsonl        Task 1 creates it (4 input keys only)
data/split.json            Task 7 creates it
predictions.jsonl, predictions.log.jsonl, ERROR_ANALYSIS.md, GENDER_REPORT.md, gender_predictions.jsonl   (final outputs)
```

---

### Task 1: Project setup and input/output

**Files:**
- Create: `.gitignore`, `.gitattributes`, `requirements.txt`, `labeler/__init__.py`, `labeler/io.py`, `tests/test_io.py`, `data/input_50.jsonl`

**Interfaces:**
- Produces:
  - `INPUT_FIELDS = ("transcript_id", "call_started_at", "timezone", "transcript")`
  - `OUTPUT_FIELDS = ("transcript_id", "disposition", "sub_disposition", "lead_quality", "next_call_at")`
  - `read_inputs(path: str) -> list[dict]`: each dict has only `INPUT_FIELDS`.
    - Extra keys are dropped.
    - Raises `ValueError` naming the line number on invalid JSON, a missing field, a duplicate `transcript_id`, or an unparseable `call_started_at`.
  - `write_jsonl(path: str, rows: list[dict]) -> None`: writes to a temp file then renames; `ensure_ascii=False`.

- [ ] **Step 1: Set up the repo and environment**

```bash
git init -q && python3 -m venv .venv && .venv/bin/pip install -q "groq==1.7.0" "pydantic>=2,<3" pytest
.venv/bin/pip freeze | grep -iE '^(groq|pydantic|pytest)==' > requirements.txt && cat requirements.txt
```

Expected: three exact `==` pins, including `groq==1.7.0`. Write `.gitignore` and `.gitattributes` as listed in File Structure.

- [ ] **Step 2: Write the failing tests** in `tests/test_io.py`

```python
def test_read_inputs_drops_gold_fields(tmp_path):
    p = tmp_path / "in.jsonl"
    p.write_text('{"transcript_id":"A","call_started_at":"2026-11-09T14:00:00+05:30","timezone":"Asia/Kolkata","transcript":"Agent: Hi","disposition":"X"}\n')
    assert read_inputs(str(p)) == [{"transcript_id": "A", "call_started_at": "2026-11-09T14:00:00+05:30", "timezone": "Asia/Kolkata", "transcript": "Agent: Hi"}]

@pytest.mark.parametrize("line,msg", [
    ('{"transcript_id":"A"}', "missing"),
    ('not json', "line 1"),
    ('{"transcript_id":"A","call_started_at":"yesterday","timezone":"Asia/Kolkata","transcript":""}', "call_started_at"),
])
def test_read_inputs_rejects_bad_lines(tmp_path, line, msg): ...   # pytest.raises(ValueError, match=msg)

def test_read_inputs_rejects_duplicate_ids(tmp_path): ...          # same valid line twice -> ValueError match "duplicate"

def test_write_jsonl_null_is_json_null(tmp_path):
    write_jsonl(str(tmp_path / "o.jsonl"), [{"transcript_id": "A", "next_call_at": None}])
    assert '"next_call_at": null' in (tmp_path / "o.jsonl").read_text()
```

- [ ] **Step 3: Run it to make sure it fails.** Run `.venv/bin/python -m pytest tests/test_io.py -q`. Expected: FAIL (import error).
- [ ] **Step 4: Implement `labeler/io.py`.** Validate timestamps with `datetime.fromisoformat`.
- [ ] **Step 5: Run the tests and make sure they pass.** Expected: PASS.
- [ ] **Step 6: Create the input-only file**

```bash
.venv/bin/python -c "from labeler.io import read_inputs, write_jsonl; write_jsonl('data/input_50.jsonl', read_inputs('data/labeled.jsonl'))" && wc -l data/input_50.jsonl
```

Expected: `50 data/input_50.jsonl`, and no `disposition` key in the file (`grep -c disposition data/input_50.jsonl` prints `0`).

- [ ] **Step 7: Commit**

```bash
git add .gitignore .gitattributes requirements.txt labeler tests data docs && git commit -qm "feat: project setup and JSONL input/output" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 2: Evidence schema

**Files:**
- Create: `labeler/schema.py`, `tests/factories.py`, `tests/test_schema.py`

**Interfaces:**
- Produces (Pydantic v2 models; every field required; `int` fields use `-1` for "not stated"; `quote` uses `""` for "none"):
  - `Cite(quote: str, turn: int)`
  - `When`:
    - `day_ref: Literal["today","tomorrow","day_after","next_month","none"]`
    - `weekday: Literal["mon","tue","wed","thu","fri","sat","sun","none"]`
    - `week_qualifier: Literal["this","next","none"]`
    - `day_of_month: int`, `month: int`, `hour: int`, `minute: int`
    - `am_pm: Literal["am","pm","none"]`
    - `part_of_day: Literal["morning","afternoon","evening","lunch","none"]`
    - `relative_amount: int`
    - `relative_unit: Literal["minutes","hours","days","weeks","months","none"]`
  - `Appointment(confirmed: bool, mode: Literal["clinic_visit","online_consultation","rescheduled"], cite: Cite)`
  - `Callback`:
    - `status: Literal["agreed","amended","cancelled","none"]`
    - `proposer: Literal["agent","customer","none"]`
    - `acknowledged: bool`
    - `kind: Literal["callback","visit_plan","info_send","none"]`
    - `conditional: bool`, `after_unresolved_event: bool`
    - `cite: Cite`, `when: When`
  - `BLOCKERS = ("family_discussion","cost_concern","travel_constraint","current_treatment","treatment_concern")`
  - `Evidence`:
    - `invalid_reasons: list[Literal["wrong_contact","no_pain_need","outside_service_area","policy_exclusion","test_enquiry"]]`, `invalid_cite: Cite`
    - `refusal: Literal["none","explicit_refusal","do_not_contact"]`, `refusal_cite: Cite`
    - `meaningful_conversation: bool`
    - `appointment: Appointment`
    - `unresolved_blockers: list[Literal[*BLOCKERS]]`, `primary_blocker: Literal[*BLOCKERS, "none"]`, `blocker_cite: Cite`
    - `next_step: Literal["specific_callback","information_requested","vague_deferral","further_discussion"]`
    - `real_need: bool`, `readiness_assessable: bool`, `curiosity_only: bool`, `deferral_over_30_days: bool`
    - `consultation_commitment: bool`, `consultation_when: When` (the committed or booked consultation day)
    - `callback: Callback`
    - `vague_postponement: bool` (final explicit vague postponement, F7)
  - `DirectLabels`:
    - `disposition`, `sub_disposition`, `lead_quality`: `Literal` of the workbook's allowed values
    - `next_call_at: str` (ISO or `"null"`)
  - `EvidenceWithDirect(Evidence)`, which adds `direct_labels: DirectLabels`.
  - `strict_schema(direct: bool) -> dict`: returns `{"name": "evidence", "strict": True, "schema": ...}` where:
    - every `$ref` is inlined, with no `$defs`;
    - every object has `"additionalProperties": False` and all its properties listed in `required`;
    - all `title` keys are removed.
  - `parse_evidence(text: str, direct: bool) -> Evidence | EvidenceWithDirect`: raises `ValueError` on bad JSON or a validation error.
- `tests/factories.py` produces neutral builders:
  - `W(**kw) -> When`: all `"none"` or `-1`.
  - `NOCITE = Cite(quote="", turn=-1)`.
  - `CB(**kw) -> Callback`: status, proposer and kind `"none"`; `acknowledged`, `conditional` and `after_unresolved_event` False; `when=W()`.
  - `EV(**kw) -> Evidence`, a meaningful open Follow-up:
    - empty lists, `refusal="none"`, `appointment=Appointment(confirmed=False, mode="clinic_visit", cite=NOCITE)`, `primary_blocker="none"`;
    - `next_step="further_discussion"`, `real_need=True`, `readiness_assessable=True`, other bools False;
    - `consultation_when=W()`, `callback=CB()`.

- [ ] **Step 1: Write the failing tests** in `tests/test_schema.py`

```python
def walk(node):  # yields every dict in the schema
    ...
def test_strict_schema_is_groq_strict_ready():
    s = strict_schema(direct=False)["schema"]
    assert "$defs" not in json.dumps(s) and "$ref" not in json.dumps(s) and '"title"' not in json.dumps(s)
    for d in walk(s):
        if d.get("type") == "object":
            assert d["additionalProperties"] is False and set(d["required"]) == set(d["properties"])

def test_direct_schema_adds_direct_labels():
    assert "direct_labels" in strict_schema(direct=True)["schema"]["properties"]
    assert "direct_labels" not in strict_schema(direct=False)["schema"]["properties"]

def test_parse_evidence_roundtrip():
    ev = EV(unresolved_blockers=["cost_concern"])
    assert parse_evidence(ev.model_dump_json(), direct=False) == ev

def test_parse_evidence_rejects_bad_enum():
    bad = EV().model_dump(); bad["refusal"] = "maybe"
    with pytest.raises(ValueError): parse_evidence(json.dumps(bad), direct=False)
```

- [ ] **Step 2: Run it to make sure it fails.** Run `.venv/bin/python -m pytest tests/test_schema.py -q`. Expected: FAIL (import error).
- [ ] **Step 3: Implement `labeler/schema.py` and `tests/factories.py`.** `strict_schema` starts from `model_json_schema()` and recursively inlines `#/$defs/...`.
- [ ] **Step 4: Run the tests and make sure they pass.** Expected: PASS.
- [ ] **Step 5: Commit.** `git add labeler/schema.py tests && git commit -qm "feat: evidence schema and strict JSON schema" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`

---

### Task 3: Date resolver (F4, F5, F6, F10, F11)

**Files:**
- Create: `labeler/when.py`, `tests/test_when.py`

**Interfaces:**
- Consumes: `When` (Task 2).
- Produces:
  - `IST = ZoneInfo("Asia/Kolkata")`
  - `to_ist(ts: str) -> datetime`
  - `iso(t: datetime) -> str`: `isoformat(timespec="seconds")` in IST.
  - `resolve_when(w: When, start: datetime) -> datetime | None`: an aware IST datetime strictly after `start`, or `None` when unresolvable, vague or past.
  - `is_this_week_only(w: When) -> bool`
  - `day_offset(t: datetime, start: datetime) -> int`: calendar-day difference in IST.

Resolution order, applied in `resolve_when`:
1. Relative minutes or hours: `start + delta`, seconds kept.
2. Relative days, weeks or months: date only (months: same day number, clamped).
3. `day_ref`: today, +1, +2, or the 1st of next month.
4. Weekday:
   - no qualifier: nearest strictly future date;
   - `this`: today or later, with the time still in the future;
   - `next`: the following Monday–Sunday week.
5. `week_qualifier="next"` with no weekday means next Monday; `"this"` with no weekday returns `None`.
6. `day_of_month`, optionally with `month`: the next future occurrence.
7. Time of day:
   - `am_pm` wins;
   - otherwise `part_of_day` adjusts an hour (afternoon, evening and lunch make hours under 12 PM; morning keeps AM);
   - otherwise a bare hour: 1–7 is PM, 8–11 is AM, 12 is noon, 13–23 as is;
   - `part_of_day` with no hour: morning 10:00, afternoon 15:00, evening 18:00, lunch 13:00;
   - a date with no time: 11:00.
8. A time with no date: today if that time is still future, otherwise tomorrow.
9. A result not after `start` returns `None`. Past explicit commitments are rejected, never repaired (F6).

- [ ] **Step 1: Write the failing test** in `tests/test_when.py`. One parametrized table `(start, when_kwargs, expected)`, with `M = "2026-11-09T14:00:00+05:30"` (Monday, the EX1 call):

```python
CASES = [
 (M, dict(day_ref="tomorrow", hour=4), "2026-11-10T16:00:00+05:30"),            # 1 EX1, F5 1–7 = PM
 (M, dict(day_ref="tomorrow"), "2026-11-10T11:00:00+05:30"),                     # 2 day, no time
 (M, dict(day_ref="day_after"), "2026-11-11T11:00:00+05:30"),                    # 3 parso
 (M, dict(relative_amount=3, relative_unit="days"), "2026-11-12T11:00:00+05:30"),# 4
 (M, dict(relative_amount=2, relative_unit="hours"), "2026-11-09T16:00:00+05:30"),# 5
 (M, dict(weekday="wed"), "2026-11-11T11:00:00+05:30"),                          # 6 strictly future
 (M, dict(weekday="mon"), "2026-11-16T11:00:00+05:30"),                          # 7 today excluded
 (M, dict(weekday="mon", week_qualifier="this", hour=4), "2026-11-09T16:00:00+05:30"),  # 8
 (M, dict(weekday="mon", week_qualifier="this", hour=10), "2026-11-16T10:00:00+05:30"), # 9 today's 10:00 is past
 (M, dict(weekday="wed", week_qualifier="next"), "2026-11-18T11:00:00+05:30"),   # 10 following Mon–Sun week
 (M, dict(week_qualifier="next"), "2026-11-16T11:00:00+05:30"),                  # 11 next week alone
 (M, dict(week_qualifier="this"), None),                                         # 12 this week alone = vague
 (M, dict(hour=4), "2026-11-09T16:00:00+05:30"),                                 # 13 time only, future
 (M, dict(hour=10), "2026-11-10T10:00:00+05:30"),                                # 14 time only, past -> tomorrow
 (M, dict(hour=12), "2026-11-10T12:00:00+05:30"),                                # 15 noon, past -> tomorrow
 (M, dict(day_ref="tomorrow", part_of_day="morning"), "2026-11-10T10:00:00+05:30"),   # 16
 (M, dict(day_ref="today", part_of_day="evening"), "2026-11-09T18:00:00+05:30"),      # 17
 (M, dict(day_ref="tomorrow", part_of_day="lunch"), "2026-11-10T13:00:00+05:30"),     # 18
 (M, dict(day_ref="tomorrow", part_of_day="afternoon"), "2026-11-10T15:00:00+05:30"), # 19
 (M, dict(day_ref="tomorrow", hour=9, am_pm="pm"), "2026-11-10T21:00:00+05:30"),      # 20 explicit wins
 (M, dict(day_ref="tomorrow", hour=7, part_of_day="morning"), "2026-11-10T07:00:00+05:30"),  # 21
 (M, dict(day_ref="today", hour=10), None),                                      # 22 past same-day time rejected
 (M, dict(day_ref="next_month"), "2026-12-01T11:00:00+05:30"),                   # 23 F11
 (M, dict(relative_amount=1, relative_unit="months"), "2026-12-09T11:00:00+05:30"),   # 24 F11
 (M, dict(day_of_month=9), "2026-12-09T11:00:00+05:30"),                         # 25 today's 11:00 passed
 (M, dict(day_of_month=20), "2026-11-20T11:00:00+05:30"),                        # 26
 (M, dict(relative_amount=1, relative_unit="weeks"), "2026-11-16T11:00:00+05:30"),    # 27
 (M, dict(), None),                                                              # 28
 ("2026-01-31T10:00:00+05:30", dict(relative_amount=1, relative_unit="months"), "2026-02-28T11:00:00+05:30"),  # 29 clamp
 ("2026-12-30T15:00:00+05:30", dict(day_ref="day_after"), "2027-01-01T11:00:00+05:30"),  # 30 year boundary
 ("2026-12-28T15:00:00+05:30", dict(day_of_month=2), "2027-01-02T11:00:00+05:30"),       # 31
 ("2026-10-17T18:05:01+05:30", dict(day_of_month=4, month=11), "2026-11-04T11:00:00+05:30"),      # 32 AVT-029
 ("2026-10-15T14:11:01+05:30", dict(relative_amount=15, relative_unit="minutes"), "2026-10-15T14:26:01+05:30"),  # 33 AVT-047
 ("2026-10-17T12:49:44+05:30", dict(weekday="wed"), "2026-10-21T11:00:00+05:30"),        # 34 AVT-026
 ("2026-10-17T12:36:14+05:30", dict(week_qualifier="next"), "2026-10-19T11:00:00+05:30"), # 35 AVT-040
 ("2026-10-15T10:39:36+05:30", dict(day_ref="today", part_of_day="evening"), "2026-10-15T18:00:00+05:30"),  # 36 AVT-044
 ("2026-10-14T13:19:21+05:30", dict(day_ref="tomorrow", part_of_day="evening"), "2026-10-15T18:00:00+05:30"),  # 37 AVT-004
 ("2026-10-15T18:28:03+05:30", dict(day_of_month=26), "2026-10-26T11:00:00+05:30"),      # 38 AVT-017
 ("2026-11-09T08:30:00Z", dict(day_ref="tomorrow", hour=4), "2026-11-10T16:00:00+05:30"),  # 39 UTC input
]
@pytest.mark.parametrize("start,kw,expected", CASES)
def test_resolve_when(start, kw, expected):
    t = resolve_when(W(**kw), to_ist(start))
    assert (iso(t) if t else None) == expected
```

- [ ] **Step 2: Run it to make sure it fails.** Run `.venv/bin/python -m pytest tests/test_when.py -q`. Expected: FAIL (import error).
- [ ] **Step 3: Implement `labeler/when.py`** following the resolution order above.
- [ ] **Step 4: Run the tests and make sure they pass.** Expected: 39 passed.
- [ ] **Step 5: Commit.** `git add labeler/when.py tests/test_when.py && git commit -qm "feat: callback date resolver for F4-F6, F10, F11" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`

---

### Task 4: next_call_at rule (F1–F3, F7–F9, F12)

**Files:**
- Create: `labeler/callback.py`, `tests/test_callback.py`

**Interfaces:**
- Consumes: `Evidence`, `Callback` (Task 2); `resolve_when`, `is_this_week_only`, `iso` (Task 3).
- Produces:
  - `valid_callback_time(ev: Evidence, start: datetime) -> datetime | None`: a time only when all of these hold:
    - `status in {"agreed","amended"}`, `acknowledged`, `kind == "callback"`;
    - `conditional`, `after_unresolved_event` and `is_this_week_only` are all false;
    - `resolve_when` returns a time.
  - `next_call_at(disposition: str, ev: Evidence, start: datetime) -> str | None`, applying these in order:
    1. F2: Invalid Lead, Not Interested or Unable to Assess gives `None`.
    2. A valid callback time gives that time.
    3. Appointment Scheduled gives `None`.
    4. A vague postponement gives start date + 3 days at 11:00. Vague means any of:
       - `ev.vague_postponement`;
       - `status == "cancelled"`;
       - an agreed, acknowledged callback that is "after an unresolved event" or "this week only".
    5. Otherwise start date + 1 day at 11:00.

- [ ] **Step 1: Write the failing tests** in `tests/test_callback.py` (`START = to_ist("2026-11-09T14:00:00+05:30")`, `FU = "Follow-up Required"`)

```python
ok = dict(status="agreed", acknowledged=True, kind="callback")
def test_ex1_specific():          assert next_call_at(FU, EV(callback=CB(proposer="customer", when=W(day_ref="tomorrow", hour=4), **ok)), START) == "2026-11-10T16:00:00+05:30"
def test_ex2_vague():             assert next_call_at(FU, EV(vague_postponement=True), START) == "2026-11-12T11:00:00+05:30"
def test_ex3_appointment_no_cb(): assert next_call_at("Appointment Scheduled", EV(), START) is None
def test_ex4_routine_agent_call():assert next_call_at(FU, EV(), START) == "2026-11-10T11:00:00+05:30"
@pytest.mark.parametrize("d", ["Not Interested", "Invalid Lead", "Unable to Assess"])
def test_f2_suppression(d):       assert next_call_at(d, EV(callback=CB(when=W(day_ref="tomorrow"), **ok)), START) is None   # EX5
def test_unacknowledged_rejected():   # AVT-041
    assert next_call_at(FU, EV(callback=CB(status="agreed", proposer="agent", kind="callback", when=W(weekday="wed"))), to_ist("2026-10-18T10:33:50+05:30")) == "2026-10-19T11:00:00+05:30"
def test_visit_plan_is_not_callback():  # AVT-050
    assert next_call_at(FU, EV(callback=CB(status="agreed", acknowledged=True, kind="visit_plan", when=W(day_of_month=21))), to_ist("2026-10-16T09:34:38+05:30")) == "2026-10-17T11:00:00+05:30"
def test_conditional_ignored():   assert next_call_at(FU, EV(callback=CB(conditional=True, when=W(day_ref="tomorrow"), **ok)), START) == "2026-11-10T11:00:00+05:30"
def test_cancelled_is_vague():    assert next_call_at(FU, EV(callback=CB(status="cancelled", acknowledged=True, kind="callback", when=W(day_ref="tomorrow"))), START) == "2026-11-12T11:00:00+05:30"
def test_after_event_is_vague():  assert next_call_at(FU, EV(callback=CB(after_unresolved_event=True, when=W(week_qualifier="next"), **ok)), START) == "2026-11-12T11:00:00+05:30"
def test_this_week_is_vague():    assert next_call_at(FU, EV(callback=CB(when=W(week_qualifier="this"), **ok)), START) == "2026-11-12T11:00:00+05:30"
def test_past_time_not_repaired():assert next_call_at(FU, EV(callback=CB(when=W(day_ref="today", hour=10), **ok)), START) == "2026-11-10T11:00:00+05:30"
def test_f12_confirmation_call_with_appointment():
    assert next_call_at("Appointment Scheduled", EV(callback=CB(when=W(day_ref="tomorrow"), **ok)), START) == "2026-11-10T11:00:00+05:30"
def test_appointment_vague_is_null(): assert next_call_at("Appointment Scheduled", EV(vague_postponement=True), START) is None
def test_amended_uses_final():    assert next_call_at(FU, EV(callback=CB(status="amended", acknowledged=True, kind="callback", when=W(day_ref="day_after"))), START) == "2026-11-11T11:00:00+05:30"
def test_relative_minutes_avt047():
    assert next_call_at(FU, EV(callback=CB(proposer="agent", when=W(relative_amount=15, relative_unit="minutes"), **ok)), to_ist("2026-10-15T14:11:01+05:30")) == "2026-10-15T14:26:01+05:30"
```

- [ ] **Step 2: Run it to make sure it fails.** Run `.venv/bin/python -m pytest tests/test_callback.py -q`. Expected: FAIL (import error).
- [ ] **Step 3: Implement `labeler/callback.py`.**
- [ ] **Step 4: Run the tests and make sure they pass.** Expected: PASS.
- [ ] **Step 5: Commit.** `git add labeler/callback.py tests/test_callback.py && git commit -qm "feat: next_call_at rules F1-F3, F7-F9, F12" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`

---

### Task 5: Label rules, fallback and output validation

**Files:**
- Create: `labeler/rules.py`, `tests/test_rules.py`

**Interfaces:**
- Consumes: `Evidence` (Task 2); `resolve_when`, `day_offset`, `iso` (Task 3); `valid_callback_time`, `next_call_at` (Task 4); `OUTPUT_FIELDS` (Task 1).
- Produces:
  - `ALLOWED_PAIRS: dict[str, tuple[str, ...]]`, exactly the workbook's PAIR rows. Policy Exclusion is spelled `"Policy Exclusion"`.
  - `LEAD_QUALITIES = ("Not Qualified","Not Assessable","Low","High","Medium")`
  - `SUB_TIEBREAK = ("Family Discussion","Cost Concern","Travel Constraint","Current Treatment","Treatment Concern","Specific Callback","Information Requested","Vague Deferral","Further Discussion")`
  - `INVALID_TIEBREAK = ("Test Enquiry","Wrong Contact","No Pain Need","Policy Exclusion","Outside Service Area")`
  - `disposition(ev) -> str`: the first match wins:
    1. any invalid reason gives Invalid Lead;
    2. a refusal other than `"none"` gives Not Interested;
    3. `appointment.confirmed` gives Appointment Scheduled;
    4. `meaningful_conversation` gives Follow-up Required;
    5. otherwise Unable to Assess.
  - `sub_disposition(disp, ev, start) -> str`:
    - **Invalid Lead:** the `INVALID_TIEBREAK` order.
    - **Not Interested:** Do Not Contact beats Explicit Refusal.
    - **Appointment Scheduled:** the mode maps to Rescheduled, Online Consultation or Clinic Visit.
    - **Unable to Assess:** Incomplete Conversation.
    - **Follow-up Required:**
      1. the primary blocker, if it is in `unresolved_blockers`;
      2. otherwise the first unresolved blocker in `SUB_TIEBREAK` order;
      3. otherwise from `next_step`, except that `specific_callback` without `valid_callback_time` becomes Vague Deferral when `vague_postponement`, or Further Discussion otherwise.
  - `lead_quality(disp, ev, start) -> str`, following the workbook's order:
    1. Invalid Lead gives Not Qualified.
    2. Unable to Assess, or `not readiness_assessable`, gives Not Assessable.
    3. Not Interested, or `curiosity_only`, or `deferral_over_30_days` when the disposition isn't Appointment Scheduled, gives Low.
    4. High when all of these hold:
       - `real_need`;
       - the disposition is Appointment Scheduled, or `consultation_commitment`;
       - `resolve_when(consultation_when)` gives offset 0–6;
       - there are no unresolved blockers.
    5. Otherwise Medium.
  - `label(ev, start) -> dict` with the four label keys.
  - `fallback_labels(start) -> dict` gives Follow-up Required / Travel Constraint / Medium / start + 3 days at 11:00.
  - `validate_output(rec: dict) -> None`: raises `ValueError` on any of these:
    - keys other than exactly `OUTPUT_FIELDS`;
    - a value outside the allowed sets;
    - an invalid pair;
    - `next_call_at` neither `None` nor matching `^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+05:30$`.

- [ ] **Step 1: Write the failing tests** in `tests/test_rules.py` (`START` as in Task 4; `APPT = Appointment(confirmed=True, mode="clinic_visit", cite=NOCITE)`)

```python
def L(ev): return label(ev, START)
def test_precedence_invalid_first():
    assert L(EV(invalid_reasons=["no_pain_need"], refusal="explicit_refusal", appointment=APPT)) == {"disposition": "Invalid Lead", "sub_disposition": "No Pain Need", "lead_quality": "Not Qualified", "next_call_at": None}
def test_invalid_tiebreak():      assert L(EV(invalid_reasons=["outside_service_area", "wrong_contact", "test_enquiry"]))["sub_disposition"] == "Test Enquiry"
def test_refusal():               assert L(EV(refusal="explicit_refusal")) == {"disposition": "Not Interested", "sub_disposition": "Explicit Refusal", "lead_quality": "Low", "next_call_at": None}
def test_ex5_do_not_contact():    assert L(EV(refusal="do_not_contact"))["sub_disposition"] == "Do Not Contact"
def test_ex3_ex6_appointment_high():
    assert L(EV(appointment=APPT, consultation_when=W(day_ref="tomorrow", hour=15))) == {"disposition": "Appointment Scheduled", "sub_disposition": "Clinic Visit", "lead_quality": "High", "next_call_at": None}
@pytest.mark.parametrize("days,lq", [(6, "High"), (7, "Medium")])   # EX6 boundary
def test_seven_day_boundary(days, lq): assert L(EV(appointment=APPT, consultation_when=W(relative_amount=days, relative_unit="days")))["lead_quality"] == lq
@pytest.mark.parametrize("mode,sub", [("rescheduled", "Rescheduled"), ("online_consultation", "Online Consultation")])
def test_appointment_modes(mode, sub): ...   # Appointment(confirmed=True, mode=mode, ...) -> sub
def test_unable_to_assess():      assert L(EV(meaningful_conversation=False)) == {"disposition": "Unable to Assess", "sub_disposition": "Incomplete Conversation", "lead_quality": "Not Assessable", "next_call_at": None}
def test_blocker_tiebreak():      assert L(EV(unresolved_blockers=["treatment_concern", "family_discussion"]))["sub_disposition"] == "Family Discussion"
def test_primary_blocker_wins():  assert L(EV(unresolved_blockers=["treatment_concern", "family_discussion"], primary_blocker="treatment_concern"))["sub_disposition"] == "Treatment Concern"
def test_primary_must_be_unresolved(): assert L(EV(unresolved_blockers=["travel_constraint"], primary_blocker="cost_concern"))["sub_disposition"] == "Travel Constraint"
def test_specific_callback_needs_valid_time():
    assert L(EV(next_step="specific_callback"))["sub_disposition"] == "Further Discussion"
    assert L(EV(next_step="specific_callback", vague_postponement=True))["sub_disposition"] == "Vague Deferral"
    assert L(EV(next_step="specific_callback", callback=CB(status="agreed", acknowledged=True, kind="callback", when=W(weekday="wed"))))["sub_disposition"] == "Specific Callback"
def test_not_assessable_on_follow_up(): assert L(EV(readiness_assessable=False))["lead_quality"] == "Not Assessable"   # AVT-042 pattern
def test_curiosity_low():         assert L(EV(curiosity_only=True))["lead_quality"] == "Low"
def test_long_deferral_low():     assert L(EV(deferral_over_30_days=True))["lead_quality"] == "Low"          # AVT-006 pattern
def test_follow_up_commitment_high(): assert L(EV(consultation_commitment=True, consultation_when=W(day_ref="day_after")))["lead_quality"] == "High"
def test_ex6_family_blocker_medium(): assert L(EV(unresolved_blockers=["family_discussion"], consultation_commitment=True, consultation_when=W(day_ref="tomorrow")))["lead_quality"] == "Medium"
def test_default_medium():        assert L(EV())["lead_quality"] == "Medium"
def test_fallback():              assert fallback_labels(START) == {"disposition": "Follow-up Required", "sub_disposition": "Travel Constraint", "lead_quality": "Medium", "next_call_at": "2026-11-12T11:00:00+05:30"}
@pytest.mark.parametrize("patch", [{"extra": 1}, {"sub_disposition": "Travel Constraint", "disposition": "Appointment Scheduled"}, {"next_call_at": "2026-11-10T16:00+05:30"}, {"next_call_at": "null"}])
def test_validate_output_rejects(patch): ...   # valid base record + patch -> ValueError
def test_validate_output_accepts(): validate_output({"transcript_id": "A", **fallback_labels(START)})
```

- [ ] **Step 2: Run it to make sure it fails.** Run `.venv/bin/python -m pytest tests/test_rules.py -q`. Expected: FAIL (import error).
- [ ] **Step 3: Implement `labeler/rules.py`.** `label()` calls `next_call_at` from Task 4.
- [ ] **Step 4: Run the tests and make sure they pass.** Run `.venv/bin/python -m pytest -q`. Expected: all tests PASS.
- [ ] **Step 5: Commit.** `git add labeler/rules.py tests/test_rules.py && git commit -qm "feat: disposition, sub-disposition, lead quality rules and fallback" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`

---

### Task 6: Transcript preprocessing

**Files:**
- Create: `labeler/preprocess.py`, `tests/test_preprocess.py`

**Interfaces:**
- Produces:
  - `Turn = NamedTuple("Turn", [("turn", int), ("speaker", str), ("text", str)])`: 1-based `turn`; `speaker` is `agent`, `customer` or `other`.
  - `parse_turns(transcript: str) -> list[Turn]`:
    - `Agent:` maps to `agent`, `Customer:` to `customer`, any other `Label:` to `other`;
    - a line with no label is appended to the previous turn.
  - `estimate_tokens(text: str) -> int` is `ceil(len(text) / 3.5)`.
  - `render(turns: list[Turn], max_tokens: int = 3300) -> str`:
    - lines look like `[n] A: text`, `[n] C: text` or `[n] O: text`, keeping the original turn numbers;
    - a line identical (case- and space-insensitive) to the previous line from the same speaker is dropped;
    - if the estimate exceeds `max_tokens`, turns are dropped from the middle and replaced by one line `[… K turns omitted …]`, never dropping the first 10 or the last 40 turns.

- [ ] **Step 1: Write the failing tests** in `tests/test_preprocess.py`

```python
def test_parse_turns_joins_unlabelled_lines():
    assert parse_turns("Agent: Hello.\nCustomer: Hi\ncontinued\nDoctor: Yes") == [Turn(1, "agent", "Hello."), Turn(2, "customer", "Hi continued"), Turn(3, "other", "Yes")]
def test_render_collapses_repeated_filler():
    t = parse_turns("Agent: Hello.\nAgent: Hello.\nAgent: Hello. Hello.\nCustomer: Hello.")
    assert render(t) == "[1] A: Hello.\n[3] A: Hello. Hello.\n[4] C: Hello."
def test_render_trims_middle_of_long_transcript():   # Review Focus 1
    t = [Turn(i, "agent" if i % 2 else "customer", "word " * 30) for i in range(1, 401)]
    out = render(t, max_tokens=3300)
    assert estimate_tokens(out) <= 3300 and "turns omitted" in out
    assert out.startswith("[1] ") and all(f"[{i}] " in out for i in range(361, 401))
def test_empty_transcript():      assert parse_turns("") == [] and render([]) == ""
def test_estimate_tokens():       assert estimate_tokens("x" * 35) == 10
```

- [ ] **Step 2: Run it to make sure it fails.** Run `.venv/bin/python -m pytest tests/test_preprocess.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement `labeler/preprocess.py`.**
- [ ] **Step 4: Run the tests and make sure they pass.** Expected: PASS.
- [ ] **Step 5: Commit.** `git add labeler/preprocess.py tests/test_preprocess.py && git commit -qm "feat: transcript turn parsing, filler collapse, middle trim" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`

---

### Task 7: Scorer and dev/holdout split

**Files:**
- Create: `evaluate.py`, `tests/test_evaluate.py`, `data/split.json`

**Interfaces:**
- Consumes: `read_inputs` (Task 1), `validate_output`, `ALLOWED_PAIRS` (Task 5).
- Produces (in `evaluate.py`):
  - `score(preds: list[dict], gold: list[dict]) -> dict` with keys:
    - `n`, `disposition`, `sub_disposition` (credited only with the correct parent), `lead_quality`, `next_call_at` (exact string or both `None`), `exact_match`;
    - `weighted_70` (15·d + 20·s + 15·l + 20·n);
    - `missing`, `duplicate`, `extra` (lists of IDs).
    - Missing and duplicate IDs score 0 on every field.
  - `baselines(gold) -> dict`: always Follow-up, always Travel Constraint, always Medium, plus `lead_from_disposition` (Appointment Scheduled gives High, Follow-up gives Medium, Not Interested gives Low, using the gold disposition).
  - `make_split(gold, seed: int = 7, holdout: int = 15) -> dict`: returns `{"dev": [...], "holdout": [...]}`, stratified by disposition with largest-remainder allocation.
  - `check_predictions(preds, input_ids) -> list[str]`: error strings (`validate_output` per record, plus missing, duplicate and extra IDs).
  - `compare_direct(log_rows, gold) -> dict`: per field, rules accuracy against `direct_labels` accuracy.
- CLI:
  - `evaluate.py PRED [--ids all|dev|holdout] [--log PRED.log.jsonl]` prints a table with baselines.
  - `evaluate.py --make-split` writes `data/split.json`.
  - `evaluate.py --print-ids dev|holdout [--first N] [--skip K]` prints comma-separated IDs.
  - `evaluate.py --check PRED --input data/input_50.jsonl` exits 1 on any error.

- [ ] **Step 1: Write the failing tests** in `tests/test_evaluate.py`

```python
G = [{"transcript_id": "A", "disposition": "Follow-up Required", "sub_disposition": "Cost Concern", "lead_quality": "Medium", "next_call_at": "2026-11-12T11:00:00+05:30"},
     {"transcript_id": "B", "disposition": "Appointment Scheduled", "sub_disposition": "Clinic Visit", "lead_quality": "High", "next_call_at": None}]
def test_perfect():               s = score(G, G); assert s["weighted_70"] == 70.0 and s["exact_match"] == 1.0
def test_sub_needs_parent():
    p = [dict(G[0], disposition="Not Interested"), G[1]]
    assert score(p, G)["sub_disposition"] == 0.5
def test_missing_duplicate_extra():
    s = score([G[0], G[0], dict(G[1], transcript_id="Z")], G)
    assert s["duplicate"] == ["A"] and s["missing"] == ["B"] and s["extra"] == ["Z"] and s["disposition"] == 0.0
def test_string_null_is_wrong():  assert score([G[0], dict(G[1], next_call_at="null")], G)["next_call_at"] == 0.5
def test_split_on_real_gold():
    gold = [json.loads(l) for l in open("data/labeled.jsonl")]
    sp = make_split(gold)
    assert len(sp["dev"]) == 35 and len(sp["holdout"]) == 15 and not set(sp["dev"]) & set(sp["holdout"])
    assert make_split(gold) == sp
def test_baselines_on_real_gold():
    b = baselines([json.loads(l) for l in open("data/labeled.jsonl")])
    assert (b["always_follow_up"], b["always_travel_constraint"], b["always_medium"], b["lead_from_disposition"]) == (0.72, 0.28, 0.66, 0.94)
```

- [ ] **Step 2: Run it to make sure it fails.** Run `.venv/bin/python -m pytest tests/test_evaluate.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement `evaluate.py`.**
- [ ] **Step 4: Run the tests and make sure they pass.** Expected: PASS.
- [ ] **Step 5: Write the split.** Run `.venv/bin/python evaluate.py --make-split`. Expected: `data/split.json` with 35 dev and 15 holdout IDs.
- [ ] **Step 6: Commit.** `git add evaluate.py tests/test_evaluate.py data/split.json && git commit -qm "feat: scorer, baselines, stratified split, prediction checks" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`

---

### Task 8: Groq client: throttle, retries, cache

**Files:**
- Create: `labeler/llm.py`, `tests/test_llm.py`

**Interfaces:**
- Consumes: `parse_evidence`, `strict_schema` (Task 2); `estimate_tokens` (Task 6).
- Produces:
  - Before each API call, `call_evidence` calls `throttle.wait(estimate_tokens(<all message text> + json.dumps(schema)) + max_completion_tokens)`. Local cache hits skip the throttle.
  - Exceptions:
    - `BudgetExceeded(Exception)`: a 429 whose `retry-after` is over `max_wait_s`.
    - `LLMError(Exception)`: 413, repeated invalid output, or retries exhausted.
  - `CallResult` dataclass:
    - `evidence: dict | None`
    - `usage: dict` (`prompt_tokens`, `cached_tokens`, `completion_tokens`)
    - `attempts: int`, `cached: bool` (local disk cache hit), `finish_reason: str | None`
  - `TokenThrottle(tpm: int, clock=time.monotonic, sleep=time.sleep)` with `.wait(tokens: int) -> None`: a rolling 60-second window; it reserves an estimate (prompt estimate plus `max_completion_tokens`).
  - `make_client(timeout_s: float = 60.0) -> groq.Groq`: reads `GROQ_API_KEY` and sets `max_retries=0`, because retries are handled here.
  - `check_model_available(client, model: str) -> None`: calls `client.models.list()` and raises `SystemExit` with a clear message if the model is absent.
  - `response_format(mode: str, direct: bool) -> dict`:
    - `"strict"` gives `{"type": "json_schema", "json_schema": strict_schema(direct)}`;
    - `"json_object"` gives `{"type": "json_object"}`.
  - `call_evidence(client, *, model, messages, direct, mode, max_completion_tokens, throttle, cache_dir: Path, cache_key: str, max_wait_s: float = 120, sleep=time.sleep) -> CallResult`:
    1. A cache file `cache_dir/<cache_key>.json` that holds valid evidence is returned without calling the API.
    2. A 429 within the wait limit sleeps for `retry-after` and retries, up to 3 times.
    3. A 429 over the wait limit raises `BudgetExceeded`.
    4. A 413 raises `LLMError` immediately.
    5. Timeouts, connection errors and 5xx retry twice, after 2 s and then 4 s.
    6. Unparseable output, or `finish_reason == "length"`, gets one re-ask: the assistant's raw output is appended, followed by a user message `"Invalid output: <error>. Reply with valid JSON only."`. A second failure raises `LLMError`.
    7. On success, `{"evidence":…, "usage":…}` is written to the cache.
  - `cache_key(model, prompt_version, direct, rec) -> str`: sha256 of those plus `transcript_id`, `call_started_at` and `transcript`.
- API call settings: `temperature=0, top_p=1, seed=42, reasoning_effort="low", stream=False`.

- [ ] **Step 1: Write the failing tests** in `tests/test_llm.py`. Use a fake client (`fake.chat.completions.create(**kw)` returns canned objects with `.choices[0].message.content`, `.choices[0].finish_reason`, `.usage`) and real groq errors:

```python
def http_error(cls, status, retry_after=None):
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    return cls("err", response=httpx.Response(status, headers={"retry-after": retry_after} if retry_after else {}, request=req), body=None)
def test_success_then_cache_hit(tmp_path): ...       # 2 calls same key -> client.create called once; second result.cached is True
def test_429_short_wait_retries(tmp_path): ...       # [RateLimitError(retry-after 1), ok] -> attempts 2, sleep called with 1.0
def test_429_long_wait_raises_budget(tmp_path): ...  # retry-after 3600 -> BudgetExceeded
def test_413_no_retry(tmp_path): ...                 # APIStatusError 413 -> LLMError, create called once
def test_invalid_json_reasks_once(tmp_path): ...     # ["{bad", valid] -> attempts 2; second request's messages end with the "Invalid output" user turn
def test_length_twice_fails(tmp_path): ...           # finish_reason "length" twice -> LLMError
def test_throttle_waits_for_window():
    t, slept = FakeClock(), []
    th = TokenThrottle(8000, clock=t.now, sleep=lambda s: (slept.append(s), t.advance(s)))
    th.wait(5000); th.wait(5000)
    assert slept and abs(sum(slept) - 60) < 1
def test_response_format_modes():
    assert response_format("json_object", False) == {"type": "json_object"}
    assert response_format("strict", False)["json_schema"]["strict"] is True
```

- [ ] **Step 2: Run it to make sure it fails.** Run `.venv/bin/python -m pytest tests/test_llm.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement `labeler/llm.py`.** Read `cached_tokens` from `usage.prompt_tokens_details.cached_tokens` when present, else 0.
- [ ] **Step 4: Run the tests and make sure they pass.** Expected: PASS.
- [ ] **Step 5: Commit.** `git add labeler/llm.py tests/test_llm.py && git commit -qm "feat: Groq client with throttle, retries, re-ask and disk cache" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`

---

### Task 9: Prompt, pipeline and runner CLI

**Files:**
- Create: `labeler/prompts/system.md`, `labeler/prompts/user.md`, `labeler/pipeline.py`, `label_calls.py`, `tests/test_pipeline.py`

**Interfaces:**
- Consumes: everything above.
- Produces:
  - `DEFAULT_MODEL = "openai/gpt-oss-120b"`
  - `PRICES = {"openai/gpt-oss-120b": (0.33, 0.17, 0.71), "openai/gpt-oss-20b": (0.17, 0.085, 0.36)}`: USD per 1M input, cached input and output tokens, from Groq docs on 2026-12-05. The 20b cached price is an estimate (50% of input); say so in a comment.
  - `pipeline.py` imports `label`, `fallback_labels` and `validate_output` as module-level names (`from labeler.rules import …`), so tests can monkeypatch `pipeline.label`.
  - `build_messages` renders the transcript with `render(turns, max_tokens=3300)`.
  - `load_prompt() -> tuple[str, str, str]`: returns `(system, user_template, version)`. The version comes from the first line, `<!-- prompt-version: vN -->`.
  - `build_messages(rec, system, user_tmpl) -> list[dict]`: the user message holds:
    - `Call started: {call_started_at} ({Weekday}), timezone {timezone}`;
    - the rendered transcript.
  - `verify_cites(ev, turns) -> list[str]`: names of cite fields whose normalized quote (lowercase, non-alphanumerics collapsed) is in neither the cited turn nor the whole transcript. Empty quotes with `turn == -1` pass.
  - `RunContext` dataclass: `client, model, direct, mode, throttle, cache_dir, max_completion_tokens, budget_exhausted: bool = False`.
  - `label_record(rec, ctx) -> tuple[dict, dict]`: returns `(output_record, log_row)`.
    - The log row holds `transcript_id`, `evidence`, `direct_labels`, `usage`, `attempts`, `cached`, `unverified_cites`, `fallback_reason` (`None`, `"daily_quota"`, `"llm_error: …"` or `"error: …"`), `seconds`.
    - Any exception becomes a fallback.
    - After `BudgetExceeded`, `ctx.budget_exhausted = True`, and later records get fallbacks without calling the API.
  - `run(input_path, output_path, *, client=None, model=DEFAULT_MODEL, direct=False, ids=None, limit=None, cache_dir=".cache/groq", tpm=8000, max_completion_tokens=1000, mode="strict") -> dict`:
    - writes the output in input order, plus `<output stem>.log.jsonl`;
    - returns a summary: `records`, `api_calls`, `cache_hits`, `fallbacks` (by reason), `prompt_tokens`, `cached_tokens`, `completion_tokens`, `est_cost_usd`, `runtime_s`, `projected_uncached_per_50`;
    - when the budget is exhausted, prints `Daily quota reached: re-run the same command later to finish (finished records are cached).`
- `label_calls.py INPUT OUTPUT [--model] [--direct-labels] [--ids A,B] [--limit N] [--cache-dir] [--tpm] [--max-completion-tokens] [--mode strict|json_object]`:
  - calls `check_model_available` when not using a fake client;
  - prints the summary as JSON;
  - exits 0 even with fallbacks, because the output is always complete.

**Prompt content (`system.md`).** Target 1,400 estimated tokens or fewer. The size test enforces it. Contents, in this order:
1. Role and context in at most 3 sentences, from P0: a classification task, not diagnosis; the caller may be a caregiver.
2. Reading rules:
   - speaker labels may be wrong;
   - agent statements are proposals, not commitments;
   - judge the final state of the call.
3. One line per evidence field, defining each choice. Use the workbook's D1–D5, SUB and LQ wording, condensed.
4. Time-part rules:
   - fill parts, never compute dates;
   - `kal` (callback sense) means tomorrow and `parso` means day after;
   - a two-date window or alternatives go in as the earliest date;
   - "after 4" gives hour 4; "around X" gives X; night maps to evening;
   - leave `-1` / `none` when not said.
5. Acknowledgement: okay, haan, theek hai and fine all count.
6. Callback, visit plan and info send are different `kind`s.
7. Define `conditional` narrowly: "may call", "possibly", "if needed", opening hours. "Send me the report, I'll tell you in 15 minutes" is NOT conditional.
8. A routine "I'll call you" / "I'll connect with you" with no time is neither a callback time nor vague.
9. The calibration snippets from design §5.4, 1–3 lines each, with no IDs: the AVT-047, 019, 041, 050, 023/004, 022, 006, 001, 029 and 044 patterns.
10. Output instructions: JSON only, quotes of 15 words or fewer, verbatim, turn numbers taken from `[n]`.

`user.md` holds only the call header and `{transcript}`.

- [ ] **Step 1: Write the failing tests** in `tests/test_pipeline.py`. Use a fake client that returns `EV(...).model_dump_json()` per call. `RECS` is three input records with `call_started_at="2026-11-09T14:00:00+05:30"`.

```python
def test_run_writes_exact_keys_in_order(tmp_path): ...            # 3 outputs, keys == OUTPUT_FIELDS, ids in input order, validate_output passes on each
def test_daily_quota_mid_run_writes_all_records(tmp_path):        # Review Focus 2
    ...  # fake raises BudgetExceeded on call 2 -> 3 outputs; log fallback_reason [None, "daily_quota", "daily_quota"]; create called twice
def test_bad_cites_are_logged_not_fatal(tmp_path):                # Review Focus 3
    ...  # evidence with refusal_cite=Cite(quote="never said this", turn=999) -> output valid; log unverified_cites == ["refusal_cite"]
def test_unexpected_error_becomes_fallback(tmp_path, monkeypatch): ...  # monkeypatch pipeline.label to raise for 2nd record -> fallback_reason starts with "error:"
def test_user_message_has_header_and_numbered_turns():
    sys_, tmpl, ver = load_prompt()
    m = build_messages(RECS[0], sys_, tmpl)
    assert "2026-11-09T14:00:00+05:30 (Monday)" in m[1]["content"] and "[1] A:" in m[1]["content"] and ver.startswith("v")
def test_system_prompt_size():    assert estimate_tokens(load_prompt()[0]) <= 1400
def test_direct_flag_logs_direct_labels(tmp_path): ...            # direct=True with EvidenceWithDirect JSON -> log row direct_labels not None
```

- [ ] **Step 2: Run it to make sure it fails.** Run `.venv/bin/python -m pytest tests/test_pipeline.py -q`. Expected: FAIL.
- [ ] **Step 3: Write `labeler/prompts/system.md` and `user.md`**, following the prompt content list.
- [ ] **Step 4: Implement `labeler/pipeline.py` and `label_calls.py`.**
- [ ] **Step 5: Run all tests and make sure they pass.** Run `.venv/bin/python -m pytest -q`. Expected: all PASS.
- [ ] **Step 6: Commit.** `git add labeler label_calls.py tests && git commit -qm "feat: prompt, pipeline and label_calls runner" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`

---

### Task 10: Live smoke test, token gate and dev iteration (day 1, needs the key)

**Files:**
- Modify: `labeler/prompts/system.md`, and `labeler/rules.py` / `labeler/callback.py` only where errors show a rule gap (with a new unit test each)
- Create: `ERROR_ANALYSIS.md` (draft, with a "Changes made" table)

- [ ] **Step 1: Check the key file without printing it.** Run `test -f .env && grep -c '^GROQ_API_KEY=' .env`. Expected: `1`. If not, ask the user to create `.env` with one line `GROQ_API_KEY=...`, and stop until they confirm.
- [ ] **Step 2: Smoke test on gpt-oss-20b (its own quota)**

```bash
set -a; . ./.env; set +a
.venv/bin/python label_calls.py data/input_50.jsonl runs/smoke20.jsonl --model openai/gpt-oss-20b --direct-labels --ids "$(.venv/bin/python evaluate.py --print-ids dev --first 3)"
```

Expected: `"records": 3`, no fallbacks. If Groq rejects the strict schema (400 mentioning `response_format` / `json_schema`), re-run with `--mode json_object`. Make that mode the default in `label_calls.py`, and record it in ERROR_ANALYSIS.
- [ ] **Step 3: Token gate.** Repeat Step 2 on `openai/gpt-oss-120b` to `runs/smoke120.jsonl`, then read `projected_uncached_per_50`.
  - **Pass:** 180,000 or less.
  - **Fail:** shrink in this order, re-measuring on gpt-oss-20b (same tokenizer) each time, and bump the prompt version on every change:
    1. remove calibration snippets beyond 6;
    2. shorten field-definition lines;
    3. drop `invalid_cite` and `refusal_cite` from the schema (update Task 2's tests).
  - If it is still over 180K, accept counting on the measured cache share: proceed only if `(prompt − cached + completion) × 50 ≤ 180,000`. Say so in the README, including that a fresh free key may need a second day (resume).
- [ ] **Step 4: Dev round 1 (about 75K tokens)**

```bash
IDS=$(.venv/bin/python evaluate.py --print-ids dev --first 15)
.venv/bin/python label_calls.py data/input_50.jsonl runs/r1.jsonl --direct-labels --ids "$IDS"
.venv/bin/python evaluate.py runs/r1.jsonl --ids "$IDS" --log runs/r1.log.jsonl
```

Expected: a per-field table, baselines, and the rules-against-direct comparison. For every wrong field, read the log's evidence against the transcript, then tag the cause as `extraction`, `rule` or `gold-ambiguous`. Record each in ERROR_ANALYSIS.
- [ ] **Step 5: Fix.**
  - **Rule fixes:** add a failing unit test first, then fix. Re-run the Step 4 commands; the cache means no API calls and identical evidence.
  - **Prompt fixes:** bump `prompt-version`; they take effect in the next round. Add a row to "Changes made" (change, reason, before → after).
- [ ] **Step 6: Dev round 2, on the other 20 dev calls (about 100K tokens, or the next day if the quota is short).** Run the Step 4 commands with `--skip 15 --first 20` and output `runs/r2.jsonl`.
- [ ] **Step 7: Rules or direct, per field.**
  - Over all 35 dev calls, switch a field to the model's direct label only if direct is right on at least 3 more calls than the rules.
  - If any field switches, add `FIELD_SOURCE` to `pipeline.py`. When the combined record fails `validate_output`, fall back to the rules for disposition and sub-disposition together. Add a unit test, and run the final run with `--direct-labels`.
  - Otherwise make no code change.
- [ ] **Step 8: Freeze**

```bash
.venv/bin/python -m pytest -q && git add -A && git commit -qm "chore: freeze prompt and rules for final run" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>" && git tag v1-frozen
```

Expected: tests pass, and the tag exists (`git tag` lists `v1-frozen`).

---

### Task 11: Final run, error analysis, README and submission (day 2)

**Files:**
- Create: `predictions.jsonl`, `predictions.log.jsonl`, `README.md`
- Modify: `ERROR_ANALYSIS.md`

- [ ] **Step 1: Run the full set with the frozen code on gpt-oss-120b**

```bash
set -a; . ./.env; set +a
.venv/bin/python label_calls.py data/input_50.jsonl predictions.jsonl
```

Expected: `"records": 50`. If the summary shows `daily_quota` fallbacks, wait for the quota and re-run the same command; cached records are reused. Submit only when there are 0 fallbacks, or when any remaining fallbacks are explained in ERROR_ANALYSIS.
- [ ] **Step 2: Check and score**

```bash
.venv/bin/python evaluate.py --check predictions.jsonl --input data/input_50.jsonl
for s in all dev holdout; do .venv/bin/python evaluate.py predictions.jsonl --ids $s; done
```

Expected: the check exits 0. Three score tables.
- [ ] **Step 3: Finish `ERROR_ANALYSIS.md`.** Sections, in this order:
  1. Setup: model ID, settings, prompt version, run date.
  2. Results on all, dev and holdout: per field, exact match and weighted /70, with baselines and ±CI notes (±11 points at n=50, ±20 at n=15).
  3. Rules against direct labels (dev).
  4. Failure patterns: cause, count and a one-line example each.
  5. Changes made (the table).
  6. Runtime, tokens (prompt, cached, completion) and estimated cost.
  7. Limits: no second-run stability check; Invalid Lead, Unable to Assess and other missing classes covered only by unit tests; small n.
- [ ] **Step 4: Write `README.md`.** Sections:
  - setup (Python 3.10+, venv, `pip install -r requirements.txt`);
  - `export GROQ_API_KEY=...`;
  - **the one command** `python label_calls.py INPUT.jsonl OUTPUT.jsonl`;
  - outputs (predictions plus `.log.jsonl`);
  - a settings table (model ID, temperature, top_p, seed, reasoning_effort, max_completion_tokens, response format mode);
  - retries and timeouts (60 s timeout, 5xx/connection ×2, 429 waits up to 120 s, 413 no retry);
  - JSON parsing (schema, Pydantic, one re-ask, fallback record);
  - free-key runtime (about 35–50 min) and how to resume;
  - how to evaluate;
  - Task 2 command and its GPLv3 dependency note;
  - a file map.
- [ ] **Step 5: Package and check for secrets**

```bash
git add -A && git commit -qm "docs: final predictions, error analysis, README" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
git archive --format=zip -o submission.zip HEAD && unzip -l submission.zip | tail -3
unzip -p submission.zip | grep -c "gsk_" || true
```

Expected: the zip lists the code, prompts, `predictions.jsonl`, `README.md` and `ERROR_ANALYSIS.md`, with no `docs/`, `.env` or `.cache/`. The `gsk_` count is `0`.

---

### Task 12: Task 2 reference labels (before any scorer code)

**Files:**
- Create: `gender/reference.jsonl`

- [ ] **Step 1: Draft the labels.** Read each of the 50 transcripts in `data/input_50.jsonl` (in batches of 10). Write one line per call: `{"transcript_id", "gender": "Female"|"Male"|"Unknown", "basis": "<=20 words citing turns", "reviewed": false}`.
  - Judge the primary caller, as defined in design §7.1.
  - Base the judgement on reading, not on regex counts.
- [ ] **Step 2: Verify.** Run `.venv/bin/python -c "import json;r=[json.loads(l) for l in open('gender/reference.jsonl')];assert len(r)==50 and len({x['transcript_id'] for x in r})==50 and all(x['gender'] in ('Female','Male','Unknown') for x in r);print('ok')"`. Expected: `ok`.
- [ ] **Step 3: Commit.** `git add gender/reference.jsonl && git commit -qm "data: draft caller-gender reference labels" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`

---

### Task 13: Caller-gender cue scorer

**Files:**
- Create: `gender/__init__.py`, `gender/cues.py`, `gender/score.py`, `caller_gender.py`, `tests/test_gender.py`
- Modify: `requirements.txt` (add the `gender-guesser==0.4.0` pin)

**Interfaces:**
- Consumes: `parse_turns`, `Turn` (Task 6); `read_inputs`, `write_jsonl` (Task 1).
- Produces:
  - `Cue` dataclass: `turn: int, speaker: str, text: str, kind: Literal["address","kin","name"], gender: Literal["F","M"], certainty: float`.
  - `address_cues(turns) -> list[Cue]`:
    - agent turns only;
    - F: `ma'am|madam|mam|mrs|ms`; M: `sir|mr`;
    - third-person uses are skipped: `the/that madam|sir`, and `ma'am|madam|sir` followed by `has|is|will|was`.
  - `kin_cues(turns) -> list[Cue]`:
    - customer turns only;
    - `my husband` gives F, `my wife` gives M;
    - `I am|I'm (his|her) (wife|daughter|mother)` gives F; `(husband|son|father)` gives M;
    - `as a (mother|woman)` gives F; `as a (father|man)` gives M.
  - `name_cues(turns, name_gender) -> list[Cue]`:
    - sources: a customer self-introduction (`my name is|myself|this is|I am|I'm <Name>`, with a stop-word filter); an agent `Mr./Mrs./Ms. <Name>`; an agent `<Name> ji`; an agent read-back right after the agent asked "your (good) name";
    - skipped: names given after "patient's (good) name".
  - `name_gender(name: str) -> tuple[str | None, float]`:
    - uses `gender_guesser.detector.Detector(case_sensitive=False).get_gender(name, "india")`;
    - `female`/`male` give certainty 1.0, `mostly_*` give 0.5;
    - otherwise the ending rule (`a|i|ee|ita|ika|ya` gives F at 0.3), else `(None, 0)`.
  - `score_call(transcript: str) -> dict`, returning `caller_gender` (Female, Male or Unknown), `confidence` (high, medium, low or none), `mixed_call`, `score`, `evidence` (`[{turn, speaker, text, cue}]`), `reason`. Scoring, with Female positive:
    - kin: ±3.0, capped at ±3.0 in total;
    - name: ±2.5 × certainty, capped at ±2.5;
    - address: ±2.0 × (2·share_F − 1) with 3 or more address cues, ±1.0 × (2·share_F − 1) with 1–2.
    - Confidence from |score|: 3 or more high; 1.5–3 medium; 0.75–1.5 low; under 0.75 Unknown with reason `no gender cue` (or `weak cues`).
    - Unknown with reason `conflicting cues` when a kin cue and a strong address signal (3 or more cues, share ≥ 0.8 one way) disagree.
    - Handoff segmentation: a new segment starts where the agent's address form flips and the new form holds for at least 2 consecutive address cues, or at a customer handover phrase (`giving the phone to`, `talk to my (husband|wife|son|daughter)`, `I am (his|her) … speaking`). Only the segment with the most customer words is scored; `mixed_call` is True if there is more than one segment.
  - `WEIGHTS` and `THRESHOLDS` are module constants holding the values above.
  - `caller_gender.py INPUT OUTPUT` writes `{transcript_id, **score_call(transcript)}` per record.

- [ ] **Step 1: Check name coverage.** Run `.venv/bin/pip install -q gender-guesser==0.4.0 && .venv/bin/python -c "import gender_guesser.detector as g;d=g.Detector(case_sensitive=False);print({n:d.get_gender(n,'india') for n in 'Farina Mala Meera Nandita Zayan Rayan Nalin Sameer Naren Pranav'.split()})"`.
  - **Pass:** at least 8 of 10 correct (F: Farina, Mala, Meera, Nandita; M: the rest). Pin `gender-guesser==0.4.0` in `requirements.txt`.
  - **Fail:** replace the lookup with a hand list of common Indian first names (at least 200, not drawn from these transcripts) in `gender/names.py`, plus the ending rule. Note it in the report.
- [ ] **Step 2: Write the failing tests** in `tests/test_gender.py` (`call(tid)` loads a transcript from `data/input_50.jsonl`)

```python
def test_customer_side_sir_ignored():
    r = score_call("Agent: Yes ma'am.\nCustomer: Sir, sir, sir.\nAgent: Okay ma'am.\nAgent: Thank you ma'am.")
    assert r["caller_gender"] == "Female"
def test_third_person_madam_ignored():
    assert score_call("Agent: The madam will tell you the charges.\nCustomer: Okay.")["caller_gender"] == "Unknown"
def test_patient_name_skipped():
    r = score_call("Agent: What is the patient's good name?\nCustomer: Meera.\nAgent: Okay.")
    assert r["caller_gender"] == "Unknown" and r["reason"] == "no gender cue"
def test_kin_self_reference():    assert score_call("Customer: I will ask my husband first.\nAgent: Okay.")["caller_gender"] == "Female"
def test_conflict_is_unknown():
    r = score_call("Agent: Sir.\nAgent: Sir.\nAgent: Sir.\nCustomer: I will ask my husband.\nAgent: Okay sir.")
    assert r["caller_gender"] == "Unknown" and r["reason"] == "conflicting cues"
def test_avt001_female_high():    r = score_call(call("AVT-001")); assert (r["caller_gender"], r["confidence"]) == ("Female", "high")
def test_avt039_name_only():      r = score_call(call("AVT-039")); assert r["caller_gender"] == "Male" and any(e["cue"] == "name" for e in r["evidence"])
def test_avt015_male():           r = score_call(call("AVT-015")); assert r["caller_gender"] == "Male" and not any("the madam" in e["text"].lower() for e in r["evidence"])
def test_avt042_single_sir_low(): r = score_call(call("AVT-042")); assert (r["caller_gender"], r["confidence"]) == ("Male", "low")
def test_avt002_one_slip_male():  assert score_call(call("AVT-002"))["caller_gender"] == "Male"
def test_avt008_mixed():          assert score_call(call("AVT-008"))["mixed_call"] is True
```

- [ ] **Step 3: Run it to make sure it fails.** Run `.venv/bin/python -m pytest tests/test_gender.py -q`. Expected: FAIL.
- [ ] **Step 4: Implement `gender/cues.py`, `gender/score.py` and `caller_gender.py`.**
- [ ] **Step 5: Run the tests and make sure they pass.** Expected: PASS.
- [ ] **Step 6: Run it on all 50.** Run `.venv/bin/python caller_gender.py data/input_50.jsonl gender_predictions.jsonl && wc -l gender_predictions.jsonl`. Expected: `50`.
- [ ] **Step 7: Commit.** `git add gender caller_gender.py tests/test_gender.py requirements.txt gender_predictions.jsonl && git commit -qm "feat: rule-based caller gender scorer" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`

---

### Task 14: User review, tuning and gender report

**Files:**
- Create: `gender/review.md`, `GENDER_REPORT.md`
- Modify: `gender/reference.jsonl`, and `gender/score.py` constants only

- [ ] **Step 1: Build the review list.** Include every call where `gender_predictions.jsonl` and `reference.jsonl` disagree, plus the 10 labelled calls with the smallest |score|. Write `gender/review.md` with one block per call: ID, reference label and basis, scorer label, confidence and evidence lines, and a blank `Your call: Female / Male / Unknown`.
- [ ] **Step 2: Ask the user to review `gender/review.md` and wait.** Apply their answers to `reference.jsonl`, setting `reviewed: true` on those lines.
- [ ] **Step 3: Tune only `WEIGHTS` and `THRESHOLDS`, and only if it fixes disagreements without breaking a test.** Record each change and its effect. Re-run the Task 13 tests and Step 6.
- [ ] **Step 4: Write `GENDER_REPORT.md`.** Cover:
  - method and definitions;
  - accuracy against the reviewed reference;
  - coverage (labelled against Unknown);
  - accuracy by confidence level;
  - agreement between cues (address against kin, address against name);
  - the word-statistics test (leave-one-out balanced accuracy 50% / 48%) as the reason for abstaining;
  - limits (no true labels; reference drafted by Claude and reviewed by the user; text only).
- [ ] **Step 5: Commit.** `git add gender GENDER_REPORT.md gender_predictions.jsonl && git commit -qm "docs: reviewed gender reference, tuning, report" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`. Then re-run Task 11 Step 5 so the zip includes Task 2.
