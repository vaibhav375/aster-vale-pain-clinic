"""Label call transcripts with Groq.

  set -a; . ./.env; set +a
  .venv/bin/python label_calls.py data/input_50.jsonl predictions.jsonl
"""
import argparse
import json
import sys

from labeler.pipeline import DEFAULT_MODEL, run


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input")
    ap.add_argument("output")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--direct-labels", action="store_true", help="also ask for direct labels (dev comparison only)")
    ap.add_argument("--ids", help="comma-separated transcript IDs")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--cache-dir", default=".cache/groq")
    ap.add_argument("--tpm", type=int, default=8000)
    ap.add_argument("--max-completion-tokens", type=int, default=2500)
    ap.add_argument("--mode", choices=("strict", "json_object"), default="json_object")
    ap.add_argument("--reasoning-effort", choices=("low", "medium", "high"), default="medium")
    ap.add_argument("--samples", type=int, default=5,
                    help="evidence samples per call, majority-voted (seeds 42..); extras stop at the daily quota")
    ap.add_argument("--blocker-samples", type=int, default=3,
                    help="second-pass samples that pick the main blocker when 2+ stay open (0 = off)")
    a = ap.parse_args(argv)
    summary = run(a.input, a.output, model=a.model, direct=a.direct_labels,
                  ids=a.ids.split(",") if a.ids else None, limit=a.limit, cache_dir=a.cache_dir, tpm=a.tpm,
                  max_completion_tokens=a.max_completion_tokens, mode=a.mode,
                  reasoning_effort=a.reasoning_effort, samples=max(1, a.samples), blocker_samples=max(0, a.blocker_samples))
    print(json.dumps(summary, indent=1))
    return 0  # the output always holds every input ID, fallbacks included


if __name__ == "__main__":
    sys.exit(main())
