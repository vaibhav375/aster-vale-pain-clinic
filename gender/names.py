"""First-name gender cue from Indian electoral-roll counts, with a letter-pattern model for names not in the table.

Data: gender/data/in_first_names.csv, 23,844 lower-case Latin first names with female and male record counts,
summed over states and birth years from in_rolls_state_year_fn_naampy.csv.gz (Laohaprapanon and Sood,
Harvard Dataverse, doi:10.7910/DVN/WZGJBM, CC0 1.0). Rebuild with gender/build_names.py.
The counts describe how a name is registered across the rolls; they say nothing certain about one person,
so the name is a supporting cue that the agent's "sir"/"ma'am" outweighs.

Letter model: naive Bayes over 2- to 4-letter pieces of the name, trained on the clearly female (>= 80%) and
clearly male (<= 20%) names, then softened (log-odds / TEMPERATURE) so its probabilities match held-out names.
No transformer, no third-party library.
"""
import csv
import math
import zlib
from collections import Counter
from functools import lru_cache
from pathlib import Path

from gender.hand_names import FEMALE, MALE

DATA = Path(__file__).parent / "data" / "in_first_names.csv"
CLEAR = 0.8            # a name at least this one-sided is "clearly" female or male
STRONG = 0.95          # table share for a full-strength cue
TEMPERATURE = 8.0      # fitted on a validation split of names (log loss 1.37 at 1.0, 0.44 at 8.0)
MODEL_MIN = 0.85       # the letter model speaks only when at least this sure
MODEL_CERTAINTY = 0.3  # and then only as a weak cue
ALPHA = 0.5


@lru_cache(maxsize=1)
def table() -> dict[str, tuple[int, int]]:
    with DATA.open(newline="") as f:
        return {r["name"]: (int(r["female"]), int(r["male"])) for r in csv.DictReader(f)}


def _grams(n: str) -> list[str]:
    s = f"^{n}$"
    return [s[i:i + k] for k in (2, 3, 4) for i in range(len(s) - k + 1)]


def train(rows) -> callable:
    """Return log-odds(female) for a name, from (name, female, male) rows."""
    cnt = {"F": Counter(), "M": Counter()}
    docs = Counter()
    for n, f, m in rows:
        p = f / (f + m)
        if 1 - CLEAR < p < CLEAR:
            continue
        y = "F" if p >= CLEAR else "M"
        docs[y] += 1
        cnt[y].update(_grams(n))
    v = len(set(cnt["F"]) | set(cnt["M"]))
    den = {y: sum(c.values()) + ALPHA * v for y, c in cnt.items()}
    prior = math.log(docs["F"] / docs["M"])

    def log_odds(n: str) -> float:
        return prior + sum(math.log((cnt["F"][g] + ALPHA) / den["F"]) - math.log((cnt["M"][g] + ALPHA) / den["M"])
                           for g in _grams(n))
    return log_odds


@lru_cache(maxsize=1)
def _model():
    return train((n, f, m) for n, (f, m) in table().items())


def model_p_female(n: str, log_odds=None) -> float:
    x = (log_odds or _model())(n) / TEMPERATURE
    return 1 / (1 + math.exp(-max(-50.0, min(50.0, x))))


def lookup(n: str) -> tuple[str | None, float]:
    """Cue from one lower-case first name: the table when it is one-sided, then the hand list, then
    (for names the table lacks) the letter model. A name the table has but is mixed on gives no cue."""
    if n in table():
        f, m = table()[n]
        p = (f + 1) / (f + m + 2)
        if max(p, 1 - p) >= STRONG:
            return ("F" if p > 0.5 else "M"), 1.0
        if max(p, 1 - p) >= CLEAR:
            return ("F" if p > 0.5 else "M"), 0.5
    if n in FEMALE:
        return "F", 1.0
    if n in MALE:
        return "M", 1.0
    if n in table():
        return None, 0
    p = model_p_female(n)
    if max(p, 1 - p) >= MODEL_MIN:
        return ("F" if p > 0.5 else "M"), MODEL_CERTAINTY
    return None, 0


def held_out_check() -> dict:
    """Train on 80% of names and score the letter model on the other 20% (split by a hash of the name)."""
    rows = [(n, f, m) for n, (f, m) in table().items()]
    test = [r for r in rows if zlib.crc32(r[0].encode()) % 5 == 0]
    lo = train(r for r in rows if zlib.crc32(r[0].encode()) % 5)
    clear = [r for r in test if not 1 - CLEAR < r[1] / (r[1] + r[2]) < CLEAR]
    mixed = [r for r in test if 1 - CLEAR < r[1] / (r[1] + r[2]) < CLEAR]
    sure = lambda n: max(p := model_p_female(n, lo), 1 - p) >= MODEL_MIN
    answered = [(model_p_female(n, lo) > 0.5, f > m) for n, f, m in clear if sure(n)]
    return {"test_names": len(test), "covered": len(answered) / len(clear),
            "accuracy": sum(a == b for a, b in answered) / len(answered),
            "ambiguous_flagged": sum(sure(n) for n, _, _ in mixed) / len(mixed)}
