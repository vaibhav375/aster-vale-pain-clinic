# Task 2: caller gender without a transformer model

```bash
.venv/bin/python caller_gender.py data/input_50.jsonl gender_predictions.jsonl
```

Output per call: `caller_gender` (Male, Female or Unknown), `confidence` (high, medium, low, none), `mixed_call`, the `score`
and the cue lines that produced it, so every answer can be checked against the transcript.

## Method

Plain Python rules over the transcript text (`gender/cues.py`, `gender/score.py`), plus a name table and a small
letter-pattern Naive Bayes model for names (`gender/names.py`). No transformer and no third-party library.

| Cue | What it reads | Weight (capped per call) |
|---|---|---|
| Agent address | Agent turns only: sir vs ma'am/madam, Mr vs Mrs/Ms before a capitalised name. Third-person uses ("the madam will tell you") are skipped. | 2.0 with 3+ cues, 1.0 with fewer, scaled by the share of one form |
| Kin self-reference | The caller says "my husband", "my wife", "I am her son" and similar | 3.0 |
| Caller's name | Self-introduction, the reply to "your good name?", or the agent's "Mr X" / "X ji", looked up as described below; a full name is judged by its first name; common surnames (Mehta, Sharma, Gupta…) give no cue | 2.5 for a clear name, 1.25 for a mostly one-sided name, 0.75 for a letter-model guess |

The signed sum (female positive) gives the label: |score| ≥ 3.0 high, ≥ 1.5 medium, ≥ 0.75 low, otherwise **Unknown**.
A call handed from one person to another ("you can talk to my husband", "giving the phone to…", or the agent's address
flipping for at least two cues) is split into segments. Only the segment where the main caller speaks most is scored, and
the call is marked `mixed_call`.

**Name data and letter model.** The name cue looks a first name up in this order:

1. **Electoral-roll table** (`gender/data/in_first_names.csv`): 23,844 Indian first names with female and male record
   counts, summed from `in_rolls_state_year_fn_naampy.csv.gz` (Laohaprapanon and Sood, Harvard Dataverse,
   doi:10.7910/DVN/WZGJBM, CC0 1.0; rebuilt by `gender/build_names.py`). A name at least 95% one way is a full cue,
   80–95% a half cue. Mixed names give no cue, which also silences most surnames without a list: Sharma is 31% female in
   the rolls, Tripathi 37%, Mehta 47%.
2. **Hand list** (`gender/hand_names.py`, 285 common names) for names the table lacks or is mixed on. The rolls have parsing
   noise that pulls some clear names toward 50/50 (Meera 51% female, Raghav 69% female) and thin coverage of some Muslim
   names (Zayan, Rayan are absent). None of the 285 hand-list names is confidently contradicted by the table.
3. **Letter model** for names in neither: Naive Bayes over 2- to 4-letter pieces of the name, trained on the clearly
   female (≥ 80%) and clearly male (≤ 20%) table names, with its log-odds divided by 8 (fitted on a validation split;
   log loss 1.37 untempered, 0.44 tempered). It speaks only when at least 85% sure, and then as a weak cue.

On 4,920 table names held out from training (a hash split; `held_out_check()` in `gender/names.py`, also a test), the
letter model answers 48% of the clearly gendered names and gets 98.7% of those right; it answers only 8.7% of the
mixed names. The old "-a/-i/-ee means female" rule it replaces was right on 77.5% and called Ravi, Aditya and Krishna female.

The dataset's authors ask that it be used for aggregate research, not to classify individuals. Here the name is a
supporting cue under the agent's own sir/ma'am, and every answer lists its evidence; the task still classifies
individual callers, so this is noted rather than resolved.

**Verbs and other language cues.** Hindi verbs mark the speaker's gender ("aa raha hoon" vs "aa rahi hoon") and would be
the best self-produced cue, but none of the 50 transcripts contains them: they are in English, whose verbs carry no gender.
No other gendered phrasing (didi, bhaiya, beta) appears either.

**Why abstain instead of guessing.** Speech style alone does not carry gender here. A word-statistics classifier
(TF-IDF with Naive Bayes or logistic regression), tested on the 43 calls with a clear agent cue after removing the cue
words, reached leave-one-out balanced accuracy of 50% (NB) and 48% (LR) and found 0% of female callers: a coin flip.
So with no explicit cue the scorer returns Unknown.

## Independent accuracy check

The agreement figures further down compare the scorer with reference labels drafted from the same kinds of cues, so they
show consistency. To measure accuracy separately, a second annotator labelled every call blind, and the calls it could not
settle were read by hand. Both are evaluation only: `caller_gender.py` never calls a model.

1. **Blind annotator** (`eval_gender_llm.py`): gpt-oss-120b on Groq read each numbered transcript with no access to the
   scorer, its cues or its output. It was asked for the main caller's gender as presented in the conversation (how others
   address them, how they refer to themselves and relatives, their name, not the topic or symptoms), with quotes, or Unknown.
   Three samples per call (seeds 42–44) were majority-voted (`gender/llm_reference.jsonl`; 400K tokens, about $0.15).
2. **Calls read by hand** (`gender/checked_reference.jsonl`): the 3 calls where the annotator said Unknown or disagreed.
   - **AVT-004, Male:** the agent asks for "Vikram" and the caller confirms; "sir" throughout.
   - **AVT-049, Male:** the agent says "Mr. Pranav"; speaker labels are partly swapped in this call.
   - **AVT-008, Female but ambiguous:** a two-person call. Renu's husband opens and closes it; Renu talks through the
     middle and has the most customer words. The annotator voted Male 2–1.

Scored with `eval_gender.py`:

| Reference | Calls with a label | Scorer answers | Correct when it answers (95% CI) | Cohen's kappa |
|---|---|---|---|---|
| Blind annotator alone | 48 (2 Unknown) | 48 | 47 / 48 (0.891–0.996) | 0.95 |
| Annotator + 3 calls read by hand | 50 | 50 | 50 / 50 (0.929–1.000) | 1.00 |

The one disagreement with the annotator is the mixed call AVT-008, where the question itself (who is the main caller?) is
open. **Best estimate: 49–50 of 50 correct on these calls, with a 95% lower bound near 89–93%.**

**Cue ablation** (the scorer re-run with cue types switched off, against the checked labels): what happens on calls that
lack a cue.

| Cues used | Calls it answers | Correct when it answers |
|---|---|---|
| All | 50 / 50 | 50 / 50 |
| Without agent address | 25 / 50 | 25 / 25 |
| Agent address only | 49 / 50 | 49 / 49 |
| Caller's name only | 18 / 50 | 18 / 18 |
| Kin self-reference only | 11 / 50 | 11 / 11 |

Every cue type is accurate whenever it fires; what changes is coverage. If the agent never says sir or ma'am, about half the
calls come back Unknown rather than wrong. That is the expected behaviour on unseen calls with fewer cues.

**What this does not measure.** Both annotators read the same text, so this is accuracy of "gender as presented in the
conversation", not self-reported gender, and there is no audio. The 50 calls are the development set, and 50 calls cannot
rule out an error rate of a few percent.

## Reference labels

There is no gold gender label. Draft labels for all 50 calls were written by reading each transcript, separately from the
scorer's code, with the evidence for each recorded in `gender/reference.jsonl` (`basis`).
The 11 least certain calls (the lowest scores plus the one mixed call) were then reviewed by the candidate:
AVT-004, 005, 008, 009, 010, 013, 014, 017, 019, 042 and 048. The review agreed with every draft label and confirmed
AVT-008 as a mixed call (a man and a woman both speak; the woman speaks most). Those rows carry `reviewed: true`
and the reviewer's reason. The other 39 rows are unreviewed drafts.

The reference was not built from the scorer, but it rests on the same visible cues (mostly the agent's sir/ma'am),
so agreement with it measures consistency more than independent accuracy; the independent check above is the accuracy figure.

## Results on the 50 calls

| Measure | Result |
|---|---|
| Agreement with the reference | 50 / 50 (35 Male, 15 Female) |
| Coverage | 50 labelled, 0 Unknown |
| High confidence | 24 / 24 correct |
| Medium confidence | 23 / 23 correct |
| Low confidence | 3 / 3 correct (AVT-019, 042, 048: one or two "sir" only; all confirmed in review) |
| Mixed calls | 1 found (AVT-008), matching the review |

Cue agreement (each cue type's majority on the whole call, before segmenting):

| Cue | Calls where present | Points to the reference label |
|---|---|---|
| Agent address | 49 | 48 (the miss is AVT-008, split evenly before segmenting) |
| Kin self-reference | 11 | 10 (the miss is AVT-008: "I am Renu's husband speaking" from the man who opened the call) |
| Caller's name | 19 | 19 |

22 calls have two or more cue types. They agree in 21; the one conflict is AVT-008, the mixed call, which segmenting resolves.

## Changes after verification

- **No weights or thresholds were tuned.** The review found no disagreement, so tuning would only have fitted confidence
  levels to three low-confidence calls.
- **Surnames no longer trigger the ending rule.** On AVT-041 the agent's "Dev Mehta ji" gave a female name cue from the
  surname's "-a" ending. The address cues outweighed it, so the label was right, but common surnames such as Sharma, Gupta
  or Verma would mislead the cue on unseen calls. Full names are now judged by the first name, and a list of common
  surnames gives no cue. Only AVT-041's score changed (−3.75 → −4.5).
- **Name list replaced by data plus a letter model** (described under Method). Every label stayed the same and all 50
  still agree with the reference. Five scores moved: AVT-044 and AVT-050 rose from medium to high (Naren is now a known
  name), AVT-025 gained the agent's "Roshni ji", AVT-041 dropped (Dev is 84% male in the rolls, a half cue), and AVT-001
  lost its weak name cue (the letter model is 84.6% sure Farina is female, under its 85% bar; ma'am ×26 still decides it).
  The 85% bar was not lowered for that one call.

## Limits

- **The hand list was written knowing these 50 calls' caller names.** 7 of the 10 names the callers give are in it. Three of
  them (Nandita, Pranav, Sameer) are now decided by the electoral-roll table; four (Mala and Meera, which the table has as
  mixed, and Rayan and Zayan, which it lacks) still rest on the hand list. Name-cue coverage on these calls is therefore
  somewhat optimistic; unseen names go to the table, then the letter model, or give no cue.
- **The table is noisy and regional.** Electoral-roll parsing errors push some names toward 50/50, and coverage differs by
  state and community. Noise mostly makes a name give no cue rather than a wrong one.
- **Agent address is the workhorse** (49 of 50 calls). Calls where the agent never uses sir/ma'am, a title or a name
  will mostly come back Unknown, by design.
- **Speaker labels may be wrong** in the transcripts. Tested by relabelling the 50 calls: with Agent and Customer swapped for
  a whole call, the role check in `parse_turns` restores the roles and all 50 stay correct (24 of 50 without it). With 20% of
  turns flipped at random, 50 of 50 stay correct; at 30%, 47 are correct, 2 wrong and 1 Unknown. A mislabelled agent line can
  still add a wrong address cue.
- **Text only.** Voice pitch, the strongest real-world signal, is not available.
- Coverage on these calls (0 Unknown) will not carry over to calls with fewer cues.
