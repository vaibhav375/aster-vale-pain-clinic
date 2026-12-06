# Task 2: caller gender without a transformer model

Predicts the gender of the main caller in each call transcript (Male, Female or Unknown) with plain Python rules: no
transformer, no machine-learning library and no API call. `HOW_IT_WORKS.pdf` explains the method on one page;
`GENDER_REPORT.md` has the full method, accuracy check and limits.

**This submission contains:** the predictor (`caller_gender.py`, `gender/`), `gender_predictions.jsonl` for the 50 workbook
calls, the report (`GENDER_REPORT.md`), the accuracy check (`eval_gender.py`, the reference labels in `gender/`, and
`eval_gender_llm.py`, which built one of them), the input data (`data/input_50.jsonl`) and tests (`tests/`). It shares two
small modules with Task 1: `labeler/io.py` (JSONL reading and checks) and `labeler/preprocess.py` (turn parsing and
speaker roles).

## Run

Python 3.12, standard library only.

```bash
python3 caller_gender.py data/input_50.jsonl gender_predictions.jsonl
```

Input: JSONL with `transcript_id`, `call_started_at`, `timezone`, `transcript` (the Task 1 input format). Output: one line
per call, in input order:

```json
{"transcript_id": "AVT-001", "caller_gender": "Female", "confidence": "high", "mixed_call": false, "score": 5.0,
 "evidence": [{"turn": 5, "speaker": "agent", "text": "Yes, ma'am.", "cue": "address"}], "reason": "address cues, score +5.00"}
```

`confidence` is high, medium, low or none; `mixed_call` marks a call where the phone changes hands; `evidence` lists every
cue used, so each answer can be checked against the transcript.

## How it decides

1. **Who is speaking.** Turns are read as agent or caller. If the labels are swapped for a whole call, the roles are
   worked out from what each side says (clinic talk vs the caller's own pain and family) and swapped back.
2. **Three cues.**
   - *Agent address:* how the agent addresses the caller: sir vs ma'am, Mr vs Mrs/Ms.
   - *Kin words:* the caller's own references, such as "my husband" or "I am her son".
   - *Name:* the caller's name, looked up in a 23,844-name Indian electoral-roll table (CC0), then a hand list, then a small
     letter-pattern model for unseen names.
3. **Score.** Each cue adds a capped weight, female positive and male negative. A clear total gives Male or Female with a
   confidence. A weak or conflicting total gives **Unknown**: no guess is made.
4. **Handovers.** If the phone changes hands ("let me give the phone to my husband"), only the part where the main caller
   speaks most is scored.

## Results on the 50 calls

| Check | Result |
|---|---|
| Predictions | 35 Male, 15 Female, 0 Unknown; confidence high 24, medium 23, low 3 |
| Against a blind second annotator (an LLM reading the transcripts, evaluation only) | 47 of 48 agree (κ 0.95) |
| Against the reference after the 3 unclear calls were read by hand | 50 of 50 (95% CI 93–100%) |
| Without the agent's sir/ma'am | half the calls come back Unknown, none wrong |
| Speaker labels swapped for a whole call | 50 of 50 |
| 20% / 30% of turns given the wrong speaker | 50 of 50 / 47 of 50 |

```bash
python3 eval_gender.py gender/checked_reference.jsonl   # accuracy and cue ablation, no key needed
python3 -m pytest -q                                    # needs pytest (requirements.txt)
```

`eval_gender_llm.py` rebuilt `gender/llm_reference.jsonl` (needs `groq` and `GROQ_API_KEY`). It is only used to measure
the predictor, which never calls a model.

## Limits

The cues are text only, with no voice. On calls where the agent never says sir or ma'am, and the caller gives no name or
kin words, the answer is Unknown. The 50 calls were also used to build the cues, so accuracy on new calls may be lower,
although agent address alone already gets 49 of 50. More detail is in `GENDER_REPORT.md`.
