"""Rebuild gender/data/in_first_names.csv from the source file (run once; the CSV is committed).

Source: in_rolls_state_year_fn_naampy.csv.gz (9.1 MB), Harvard Dataverse doi:10.7910/DVN/WZGJBM, file id 4967581,
CC0 1.0. Download: https://dataverse.harvard.edu/api/access/datafile/4967581
Usage: python gender/build_names.py in_rolls_state_year_fn_naampy.csv.gz gender/data/in_first_names.csv
Sums female and male counts over states and birth years; keeps lower-case ASCII-letter names; drops third-gender counts.
"""
import csv
import gzip
import sys
from collections import Counter


def build(src: str, dst: str) -> int:
    f, m = Counter(), Counter()
    with gzip.open(src, "rt", newline="") as fh:
        for r in csv.DictReader(fh):
            n = r["first_name"].strip().lower()
            if n.isascii() and n.isalpha():
                f[n] += int(r["n_female"])
                m[n] += int(r["n_male"])
    rows = sorted(((n, f[n], m[n]) for n in set(f) | set(m)), key=lambda x: (-(x[1] + x[2]), x[0]))
    with open(dst, "w", newline="") as out:
        w = csv.writer(out)
        w.writerow(["name", "female", "male"])
        w.writerows(rows)
    return len(rows)


if __name__ == "__main__":
    print(build(sys.argv[1], sys.argv[2]), "names")
