#!/bin/sh
# Build submission_task1.zip and submission_task2.zip from the committed tree (docs/ is export-ignored).
# Each zip gets its task's README as README.md and its one-page explainer as HOW_IT_WORKS.pdf.
# Refuses to ship anything that looks like a key, or a .env file.
set -e
git diff --quiet HEAD -- || { echo "uncommitted changes: commit first"; exit 1; }
for f in predictions.jsonl gender_predictions.jsonl ERROR_ANALYSIS.md GENDER_REPORT.md README_TASK1.md README_TASK2.md \
         TASK1_HOW_IT_WORKS.pdf TASK2_HOW_IT_WORKS.pdf requirements_task2.txt; do
  git cat-file -e "HEAD:$f" 2>/dev/null || { echo "missing from HEAD: $f"; exit 1; }
done
out=$(pwd); tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/all" "$tmp/t2"
git archive HEAD | tar -x -C "$tmp/all"

# Task 1: everything except the Task 2 files
cp -R "$tmp/all" "$tmp/t1"
(cd "$tmp/t1" && rm -rf gender caller_gender.py eval_gender.py eval_gender_llm.py gender_predictions.jsonl GENDER_REPORT.md \
   tests/test_gender.py tests/test_eval_gender.py README_TASK2.md TASK2_HOW_IT_WORKS.pdf requirements_task2.txt package.sh &&
 mv README_TASK1.md README.md && mv TASK1_HOW_IT_WORKS.pdf HOW_IT_WORKS.pdf)

# Task 2: the predictor, its evaluation and the two shared parsing modules
(cd "$tmp/all" && for f in caller_gender.py eval_gender.py eval_gender_llm.py gender gender_predictions.jsonl GENDER_REPORT.md \
   labeler/__init__.py labeler/io.py labeler/preprocess.py data/input_50.jsonl tests/__init__.py tests/test_gender.py \
   tests/test_eval_gender.py tests/test_io.py tests/test_preprocess.py pytest.ini .gitignore .gitattributes .env.example; do
   mkdir -p "$tmp/t2/$(dirname "$f")" && cp -R "$f" "$tmp/t2/$f"; done)
cp "$tmp/all/README_TASK2.md" "$tmp/t2/README.md"
cp "$tmp/all/TASK2_HOW_IT_WORKS.pdf" "$tmp/t2/HOW_IT_WORKS.pdf"
cp "$tmp/all/requirements_task2.txt" "$tmp/t2/requirements.txt"

for t in 1 2; do
  z="$out/submission_task$t.zip"; rm -f "$z"
  (cd "$tmp/t$t" && zip -qrX "$z" .)
  if unzip -p "$z" | grep -aqE 'gsk_[A-Za-z0-9]{10,}'; then rm "$z"; echo "key-like string in task $t: zip removed"; exit 1; fi
  if unzip -l "$z" | grep -qE '(^|/)\.env$'; then rm "$z"; echo ".env in task $t: zip removed"; exit 1; fi
  echo "submission_task$t.zip: $(unzip -l "$z" | tail -1)"
done
