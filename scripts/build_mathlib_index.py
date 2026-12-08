#!/usr/bin/env python3
"""Build the shipped Mathlib declaration index from a pinned checkout.

The index is source text (names, kinds, modules, docstring snippets). It is
not an elaborated environment. Rebuild:

    curl -L -o mathlib-v4.35.0.tar.gz \\
        https://github.com/leanprover-community/mathlib4/archive/refs/tags/v4.35.0.tar.gz
    tar -xzf mathlib-v4.35.0.tar.gz
    python scripts/build_mathlib_index.py mathlib4-4.35.0

That tag is commit 56a005855ea17e0b0958f73ec801ae140b0a1679 and its
``lean-toolchain`` file is ``leanprover/lean4:v4.35.0``. The script refuses
any other toolchain. It writes ``claim_to_formal/data/mathlib-v4.35.0.sqlite``.

Only ``Mathlib/**/*.lean`` is indexed. Lean core (Init / Prelude) is not in
this tree. ``private`` and ``local`` declarations are dropped. Names that the
elaborator generates and that do not appear as syntax (``to_additive`` twins,
unnamed instances, most automatic ``mk`` constructors) are absent.
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from claim_to_formal.mathlib_decls import parse_file  # noqa: E402
from claim_to_formal.mathlib_lookup import (  # noqa: E402
    DOC_WEIGHT, NAME_WEIGHT, PIN_COMMIT, PIN_REPO, PIN_ROOTS, PIN_TAG, PIN_TOOLCHAIN, REF_PAD,
    REF_TOKEN_CAP, REF_WEIGHT, SIG_WEIGHT, build_index,
)

# Names read off the v4.35.0 sources while writing the parser. A miss means the
# parser lost a real declaration, not that a ranker weight should move.
REQUIRED = (
    "Nat.succ_injective",
    "Nat.fast_choose",
    "Nat.choose_le_succ_of_lt_half_left",
    "Function.Embedding.some",
    "Function.Embedding.toFun",
    "Equiv.toEmbedding",
    "IsAzumaya.matrix",
    "CategoryTheory.Iso.toAlgEquiv",
    "List.smul_sum",
    "AlgHom.mulLeftRightMatrix_inv",
)
# Private in Mathlib/Data/Nat/Find.lean (`namespace Nat` / `private def lbp`).
ABSENT = (
    "Nat.lbp",
    "Nat.choose_le_middle_of_le_half_left",
)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python scripts/build_mathlib_index.py /path/to/mathlib4", file=sys.stderr)
        return 2
    repo = os.path.abspath(argv[1])
    toolchain = os.path.join(repo, "lean-toolchain")
    mathlib = os.path.join(repo, "Mathlib")
    if not os.path.isdir(mathlib) or not os.path.isfile(toolchain):
        print(f"error: {repo} does not look like a mathlib4 checkout", file=sys.stderr)
        return 2
    got = open(toolchain, encoding="utf-8").read().strip()
    if got != PIN_TOOLCHAIN:
        print(f"error: lean-toolchain is {got!r}, expected {PIN_TOOLCHAIN!r}", file=sys.stderr)
        return 2
    files = []
    for dirpath, _dirs, names in os.walk(mathlib):
        for name in names:
            if name.endswith(".lean"):
                files.append(os.path.join(dirpath, name))
    files.sort()
    decls: list[dict[str, str]] = []
    errors = 0
    for n, path in enumerate(files, start=1):
        try:
            decls.extend(parse_file(path, repo))
        except Exception as exc:  # noqa: BLE001 — one bad file should not hide the rest
            errors += 1
            print(f"error: {path}: {exc}", file=sys.stderr)
        if n % 2000 == 0:
            print(f"parsed {n}/{len(files)} files, {len(decls)} declarations so far", file=sys.stderr)
    names = {d["name"] for d in decls}
    missing = [name for name in REQUIRED if name not in names]
    present = [name for name in ABSENT if name in names]
    if missing or present:
        print(f"error: parser check failed; missing {missing}; unexpectedly present {present}", file=sys.stderr)
        return 1
    out = os.path.join(ROOT, "claim_to_formal", "data", "mathlib-v4.35.0.sqlite")
    count = build_index(decls, out, {
        "repo": PIN_REPO,
        "tag": PIN_TAG,
        "commit": PIN_COMMIT,
        "lean_toolchain": PIN_TOOLCHAIN,
        "indexed_roots": PIN_ROOTS,
        "method": "bm25-fts5-porter",
        "name_weight": str(NAME_WEIGHT),
        "doc_weight": str(DOC_WEIGHT),
        "signature_weight": str(SIG_WEIGHT),
        "ref_weight": str(REF_WEIGHT),
        "ref_token_cap": "" if REF_TOKEN_CAP is None else str(REF_TOKEN_CAP),
        "ref_pad": "1" if REF_PAD else "0",
        "parser": "claim_to_formal.mathlib_decls",
    }, ref_token_cap=REF_TOKEN_CAP, ref_pad=REF_PAD)
    print(f"wrote {out} ({count} declarations, {len(files)} files, {errors} file errors)")
    return 0 if errors == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
