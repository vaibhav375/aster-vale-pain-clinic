#!/bin/sh
# Build submission.zip from the committed tree (docs/ is export-ignored) and refuse to ship anything that looks like a key.
set -e
git diff --quiet HEAD -- || { echo "uncommitted changes: commit first"; exit 1; }
for f in predictions.jsonl gender_predictions.jsonl ERROR_ANALYSIS.md GENDER_REPORT.md README.md; do
  git cat-file -e "HEAD:$f" 2>/dev/null || { echo "missing from HEAD: $f"; exit 1; }
done
git archive --format=zip -o submission.zip HEAD
if unzip -p submission.zip | grep -aqE 'gsk_[A-Za-z0-9]{10,}'; then rm submission.zip; echo "key-like string found: zip removed"; exit 1; fi
unzip -l submission.zip | grep -E '\.env$' && { rm submission.zip; echo ".env found: zip removed"; exit 1; }
echo "submission.zip: $(unzip -l submission.zip | tail -1)"
