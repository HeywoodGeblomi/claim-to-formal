#!/usr/bin/env python3
"""Score claim-to-formal stubs against a held-out query file.

The Lean file is searched after every verbatim copy of the query is removed, so
a prose+names query quoted in the stub header does not count as a hit.

The default exact-FQ boundary is strict: `(?<![\\w.])NAME(?![\\w.])`. A name
does not match inside a longer dotted name, so `Foo.Bar` does not match
`Foo.Bar.baz`. The legacy boundary `(?![\\w])`, which still matches that
prefix, is printed as a secondary count and stored as `gen_fq_legacy`.

hit@k compares the ranked list's full names. That comparison is exact, so it
already uses the strict boundary.

    python scripts/score_heldout.py selected20.json runs_dir

`runs_dir` contains `01_<id>/out/Q01.lean` and, when lookup ran,
`01_<id>/out/mathlib_candidates.json`. Prints exact fully-qualified hits and
final-component hits in the Lean file, plus hit@k on the claim-level ranked
list. A final-component hit@k compares the last dotted component only.
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys


def has(text: str, name: str, *, legacy: bool = False) -> bool:
    """Whole-token match. Default is the strict boundary; ``legacy=True`` allows a following dot."""
    tail = r"(?![\w])" if legacy else r"(?![\w.])"
    return re.search(r"(?<![\w.])" + re.escape(name) + tail, text) is not None


def load_ranked(out_dir: str) -> list[str]:
    path = os.path.join(out_dir, "mathlib_candidates.json")
    if not os.path.isfile(path):
        return []
    data = json.load(open(path, encoding="utf-8"))
    return [hit["name"] for hit in data.get("ranked") or []]


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: python scripts/score_heldout.py selected20.json runs_dir", file=sys.stderr)
        return 2
    selected = json.load(open(argv[1], encoding="utf-8"))
    runs = argv[2]
    rows = []
    for i, row in enumerate(selected, 1):
        matches = glob.glob(os.path.join(runs, f"{i:02d}_{row['id']}", "out"))
        if not matches:
            print(f"missing run for {i} {row['id']}", file=sys.stderr)
            return 1
        out = matches[0]
        lean_path = os.path.join(out, f"Q{i:02d}.lean")
        raw = open(lean_path, encoding="utf-8").read()
        gen = raw.replace(row["query"], "")
        expected = [a["name"] for a in row["answers"]]
        ranked = load_ranked(out)
        rec = {
            "n": i,
            "id": row["id"],
            "form": row["form"],
            "query": row["query"],
            "expected": expected,
            "grades": [a["grade"] for a in row["answers"]],
            "gen_fq": [a for a in expected if has(gen, a)],
            "gen_fq_legacy": [a for a in expected if has(gen, a, legacy=True)],
            "gen_final": [a for a in expected if has(gen, a.split(".")[-1])],
            "ranked_top": ranked[:20],
        }
        for k in (1, 5, 10, 20):
            top = ranked[:k]
            finals = [name.split(".")[-1] for name in top]
            rec[f"hit@{k}_fq"] = [a for a in expected if a in top]
            rec[f"hit@{k}_final"] = [a for a in expected if a.split(".")[-1] in finals]
        rows.append(rec)
    n = len(rows)
    def n_hit(key: str) -> int:
        return sum(1 for r in rows if r[key])

    print(f"queries {n}")
    print(f"gen_fq_strict (default) {n_hit('gen_fq')}/{n}")
    print(f"gen_fq_legacy (secondary, (?![\\w])) {n_hit('gen_fq_legacy')}/{n}")
    print(f"gen_final {n_hit('gen_final')}/{n}")
    for k in (1, 5, 10, 20):
        print(f"hit@{k}_fq {n_hit(f'hit@{k}_fq')}/{n}")
        print(f"hit@{k}_final {n_hit(f'hit@{k}_final')}/{n}")
    for r in rows:
        print(r["n"], r["id"], r["form"],
              "strict", r["gen_fq"] or "-",
              "legacy", r["gen_fq_legacy"] or "-",
              "final", r["gen_final"] or "-",
              "h1", r["hit@1_fq"] or "-",
              "h5", r["hit@5_fq"] or "-",
              "h10", r["hit@10_fq"] or "-",
              "h20", r["hit@20_fq"] or "-")
    out_path = os.path.join(runs, "score.json")
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(rows, fh, indent=1)
        fh.write("\n")
    print(f"wrote {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
