"""Rule-based caller gender (no transformer model).

  .venv/bin/python caller_gender.py data/input_50.jsonl gender_predictions.jsonl
"""
import sys

from gender.score import score_call
from labeler.io import read_inputs, write_jsonl


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        print(__doc__)
        return 2
    rows = [{"transcript_id": r["transcript_id"], **score_call(r["transcript"])} for r in read_inputs(argv[0])]
    write_jsonl(argv[1], rows)
    print(f"{argv[1]}: {len(rows)} records")
    return 0


if __name__ == "__main__":
    sys.exit(main())
