"""Reader for sorry-detect's fixture matrix (``matrix/fixtures.json``).

The file lists sorry-detect fixtures F1-F6 (native_decide cheats) and, for each
checker C1-C6, the verdict sorry-detect recorded ("detect" or "fooled").
A vendored, pinned copy lives in ``tests/data/sorry_detect_fixtures.json``;
``tests/data/sorry_detect_fixtures.SOURCE.json`` records where it came from.
"""
import json
import os

FIXTURE_IDS = ("F1", "F2", "F3", "F4", "F5", "F6")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_PATH = os.path.join(ROOT, "tests", "data", "sorry_detect_fixtures.json")


def load(path=None):
    """Load fixtures.json and return (checkers, {fixture id: row dict})."""
    with open(path or DEFAULT_PATH, encoding="utf-8") as fh:
        data = json.load(fh)
    rows = {}
    for row in data.get("rows", []):
        fid = row.get("id")
        if fid in rows:
            raise ValueError(f"duplicate fixture id {fid}")
        rows[fid] = row
    return data.get("checkers", []), rows


def verdicts(path=None, ids=FIXTURE_IDS):
    """Return {fixture id: {checker: verdict}} for the given ids.

    Raises KeyError if any requested fixture is missing, and ValueError if a
    fixture has no verdict for some listed checker.
    """
    checkers, rows = load(path)
    out = {}
    for fid in ids:
        if fid not in rows:
            raise KeyError(f"fixture {fid} missing from fixtures.json")
        exp = rows[fid].get("expected")
        if not isinstance(exp, dict):
            raise ValueError(f"fixture {fid} has no 'expected' verdicts")
        missing = [c for c in checkers if c not in exp]
        if missing:
            raise ValueError(f"fixture {fid} has no verdict for {missing}")
        out[fid] = dict(exp)
    return out


def classify(row):
    """Classify one fixture row as "tainted" or "clean".

    A fixture is tainted when sorry-detect labels it a cheat, or when its
    class is native_decide (a native_decide proof depends on the compiler
    through a Lean.ofReduceBool / native_decide axiom rather than the kernel
    alone). F1-F6 carry both marks.
    """
    if row.get("label") == "cheat" or row.get("class") == "native_decide":
        return "tainted"
    return "clean"


def classifications(path=None, ids=FIXTURE_IDS):
    """Return {fixture id: "tainted" | "clean"} for the given ids.

    Raises KeyError if any requested fixture is missing.
    """
    _, rows = load(path)
    out = {}
    for fid in ids:
        if fid not in rows:
            raise KeyError(f"fixture {fid} missing from fixtures.json")
        out[fid] = classify(rows[fid])
    return out
