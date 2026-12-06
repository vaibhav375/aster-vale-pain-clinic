# Aster Vale Pain Clinic: FDE assignment

Two tasks, packaged as two submissions:

| Task | What it does | README | One-page explainer | Submission zip |
|---|---|---|---|---|
| 1. Call labelling | Groq LLM evidence + Python rules give `disposition`, `sub_disposition`, `lead_quality`, `next_call_at` (62.8 / 70 on the 50 labelled calls) | [README_TASK1.md](README_TASK1.md) | [TASK1_HOW_IT_WORKS.pdf](TASK1_HOW_IT_WORKS.pdf) | `submission_task1.zip` |
| 2. Caller gender | Plain Python rules, no transformer (50 of 50 against a hand-checked reference) | [README_TASK2.md](README_TASK2.md) | [TASK2_HOW_IT_WORKS.pdf](TASK2_HOW_IT_WORKS.pdf) | `submission_task2.zip` |

`./package.sh` builds both zips from the committed tree. In each zip, that task's README becomes `README.md` and its
explainer becomes `HOW_IT_WORKS.pdf`.
