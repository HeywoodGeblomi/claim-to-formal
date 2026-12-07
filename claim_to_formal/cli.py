from __future__ import annotations

import argparse
import sys

from . import __version__, pipeline


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="claim-to-formal", description="Prose claim -> extraction + Lean 4 stub + proof-distance + verification note (deterministic, offline).")
    ap.add_argument("claim", help="text file containing the prose claim ('-' for stdin)")
    ap.add_argument("--out", default="out", help="output directory (default: out/)")
    ap.add_argument("--name", default="Claim", help="Lean namespace / file name (default: Claim)")
    ap.add_argument("--lexicon", help="extra lexicon JSON merged over the default (see docs/EXTRACTION.md)")
    ap.add_argument("--lean", choices=["auto", "off", "require"], default="auto",
                    help="auto: use Lean if found, else label the distance a lexical proxy; off: never run Lean; require: fail without Lean")
    ap.add_argument("--imports", default="Mathlib", help="comma-separated Lean imports for the stub (default: Mathlib)")
    ap.add_argument("--lake-project", help="directory of a Lake project that provides the imports (or set C2F_LAKE_PROJECT)")
    ap.add_argument("--lean-path", help="explicit LEAN_PATH (or set C2F_LEAN_PATH)")
    ap.add_argument("--mathlib", choices=["auto", "off"], default="auto",
                    help="auto: rank Mathlib declaration names from the pinned offline index; off: placeholders only")
    ap.add_argument("--mathlib-index", help="SQLite declaration index (or set C2F_MATHLIB_INDEX)")
    ap.add_argument("--mathlib-k", type=int, default=20, help="how many claim-level candidates to keep (1–50, default 20)")
    ap.add_argument("--version", action="version", version=__version__)
    args = ap.parse_args(argv)
    text = sys.stdin.read() if args.claim == "-" else open(args.claim, encoding="utf-8").read()
    try:
        res = pipeline.run(text, args.out, name=args.name, lexicon_path=args.lexicon, lean_mode=args.lean, imports=args.imports,
                           lake_project=args.lake_project, lean_path=args.lean_path, mathlib=args.mathlib,
                           mathlib_index=args.mathlib_index, mathlib_k=args.mathlib_k)
    except pipeline.LeanRequired as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    d, lean = res["distance"], res["lean"]
    print(f"formal object : {args.out}/{args.name}.lean  ({len(res['gen']['theorems'])} theorem(s), all `sorry`; {len(res['gen']['placeholders'])} placeholder(s))")
    print(f"lean          : {lean['status']}" + (f" ({lean['lean_version']}; {lean['errors']} errors)" if lean["status"] != "not-run" else f" ({lean.get('reason')})"))
    h = d["headline"]
    print(f"distance      : {h['value']:.3f}  [{h['measure']}, placeholders {h['placeholders']}]" + ("" if d["faithful"] else "  LEXICAL PROXY - not the proof-distance-lean measurement"))
    for k, row in d["profile"].items():
        print(f"  {k:<11} matched {row['placeholders_matched']['jaccard_distance']:.3f}  strict {row['placeholders_strict']['jaccard_distance']:.3f}")
    cands = res["candidates"]
    if cands["status"] == "off":
        mathlib_line = "off"
    elif cands["status"] == "index-missing":
        mathlib_line = "index missing (placeholders only; no candidates)"
    else:
        tag = (cands.get("mathlib") or {}).get("tag") or "?"
        mathlib_line = f"{len(cands['ranked'])} unverified candidate(s) from Mathlib {tag} (not elaborated)"
    print(f"mathlib       : {mathlib_line}")
    print(f"note          : {args.out}/VERIFICATION.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
