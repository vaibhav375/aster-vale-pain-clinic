# Task 2: caller gender without a transformer model

```bash
.venv/bin/python caller_gender.py data/input_50.jsonl gender_predictions.jsonl
```

Output per call: `caller_gender` (Male, Female or Unknown), `confidence` (high, medium, low, none), `mixed_call`, the `score`
and the cue lines that produced it, so every answer can be checked against the transcript.

## Method

Plain Python rules over the transcript text (`gender/cues.py`, `gender/score.py`); no model of any kind.

| Cue | What it reads | Weight (capped per call) |
|---|---|---|
| Agent address | Agent turns only: sir vs ma'am/madam, Mr vs Mrs/Ms before a capitalised name. Third-person uses ("the madam will tell you") are skipped. | 2.0 with 3+ cues, 1.0 with fewer, scaled by the share of one form |
| Kin self-reference | The caller says "my husband", "my wife", "I am her son" and similar | 3.0 |
| Caller's name | Self-introduction, the reply to "your good name?", or the agent's "Mr X" / "X ji", checked against a name list; a full name is judged by its first name; common surnames (Mehta, Sharma, Gupta…) give no cue | 2.5 for a listed name, 0.75 for the weak "-a/-i/-ee" ending rule |

The signed sum (female positive) gives the label: |score| ≥ 3.0 high, ≥ 1.5 medium, ≥ 0.75 low, otherwise **Unknown**.
A call handed from one person to another ("you can talk to my husband", "giving the phone to…", or the agent's address
flipping for at least two cues) is split into segments. Only the segment where the main caller speaks most is scored, and
the call is marked `mixed_call`.

**Why abstain instead of guessing.** Speech style alone does not carry gender here. A word-statistics classifier
(TF-IDF with Naive Bayes or logistic regression), tested on the 43 calls with a clear agent cue after removing the cue
words, reached leave-one-out balanced accuracy of 50% (NB) and 48% (LR) and found 0% of female callers: a coin flip.
So with no explicit cue the scorer returns Unknown.

## Reference labels

There is no gold gender label. Draft labels for all 50 calls were written by reading each transcript, separately from the
scorer's code, with the evidence for each recorded in `gender/reference.jsonl` (`basis`).
The 11 least certain calls (the lowest scores plus the one mixed call) were then reviewed by the candidate:
AVT-004, 005, 008, 009, 010, 013, 014, 017, 019, 042 and 048. The review agreed with every draft label and confirmed
AVT-008 as a mixed call (a man and a woman both speak; the woman speaks most). Those rows carry `reviewed: true`
and the reviewer's reason. The other 39 rows are unreviewed drafts.

The reference was not built from the scorer, but it rests on the same visible cues (mostly the agent's sir/ma'am),
so agreement with it measures consistency more than independent accuracy.

## Results on the 50 calls

| Measure | Result |
|---|---|
| Agreement with the reference | 50 / 50 (35 Male, 15 Female) |
| Coverage | 50 labelled, 0 Unknown |
| High confidence | 22 / 22 correct |
| Medium confidence | 25 / 25 correct |
| Low confidence | 3 / 3 correct (AVT-019, 042, 048: one or two "sir" only; all confirmed in review) |
| Mixed calls | 1 found (AVT-008), matching the review |

Cue agreement (each cue type's majority on the whole call, before segmenting):

| Cue | Calls where present | Points to the reference label |
|---|---|---|
| Agent address | 49 | 48 (the miss is AVT-008, split evenly before segmenting) |
| Kin self-reference | 11 | 10 (the miss is AVT-008: "I am Renu's husband speaking" from the man who opened the call) |
| Caller's name | 18 | 18 |

22 calls have two or more cue types. They agree in 21; the one conflict is AVT-008, the mixed call, which segmenting resolves.

## Changes after verification

- **No weights or thresholds were tuned.** The review found no disagreement, so tuning would only have fitted confidence
  levels to three low-confidence calls.
- **Surnames no longer trigger the ending rule.** On AVT-041 the agent's "Dev Mehta ji" gave a female name cue from the
  surname's "-a" ending. The address cues outweighed it, so the label was right, but common surnames such as Sharma, Gupta
  or Verma would mislead the cue on unseen calls. Full names are now judged by the first name, and a list of common
  surnames gives no cue. Only AVT-041's score changed (−3.75 → −4.5).

## Limits

- **The name list was written knowing these 50 calls' caller names.** 7 of the 10 names the callers give (Mala, Meera, Nandita,
  Pranav, Sameer, Rayan, Zayan) are in it. They are common names, but name-cue coverage on these calls is optimistic;
  unseen names fall back to the weak ending rule or to no cue.
- **Agent address is the workhorse** (49 of 50 calls). Calls where the agent never uses sir/ma'am, a title or a name
  will mostly come back Unknown, by design.
- **Speaker labels may be wrong** in the transcripts; a mislabelled agent line can add a wrong address cue.
- **Text only.** Voice pitch, the strongest real-world signal, is not available.
- Coverage on these calls (0 Unknown) will not carry over to calls with fewer cues.
