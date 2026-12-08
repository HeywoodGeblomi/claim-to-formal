"""claim text -> out/ directory: extraction.json, <Name>.lean, distance.json, VERIFICATION.md, lean_check.log."""
from __future__ import annotations

import hashlib
import json
import os
from typing import Any

from . import (__version__, distance, extract as ex_mod, lean_gen, lean_runner, lexicon, mathlib_lookup, names as nm,
               note, verify_candidates)


class LeanRequired(RuntimeError):
    """--lean require was given and the stub did not elaborate."""


def _dump(obj: Any) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False) + "\n"


def run(claim_text: str, out_dir: str, *, name: str = "Claim", lexicon_path: str | None = None, lean_mode: str = "auto",
        imports: str = "Mathlib", lean: str | None = None, lake_project: str | None = None,
        lean_path: str | None = None, mathlib: str = "auto", mathlib_index: str | None = None,
        mathlib_k: int = mathlib_lookup.DEFAULT_K, use_signature: bool = True,
        use_naming: bool = True) -> dict[str, Any]:
    if lean_mode not in ("auto", "off", "require"):
        raise ValueError("lean_mode must be auto|off|require")
    if mathlib not in ("auto", "off"):
        raise ValueError("mathlib must be auto|off")
    lex = lexicon.load(lexicon_path)
    lex_sha = hashlib.sha256(json.dumps(lex, sort_keys=True).encode()).hexdigest()
    extraction = ex_mod.extract(claim_text, lex, name=name)
    candidates = mathlib_lookup.lookup_claim(
        extraction["claim_text"], mathlib_lookup.concepts_from_extraction(extraction),
        k=mathlib_k, index_path=mathlib_index, enabled=mathlib != "off",
        use_signature=use_signature, use_naming=use_naming)
    candidates = verify_candidates.annotate(candidates, lean=lean, lake_project=lake_project, lean_path=lean_path)
    gen = lean_gen.generate(extraction, lex, ns=name, imports=imports, candidates=candidates)
    names = nm.assign(extraction)
    prose = distance.prose_sets(extraction, lex, names)
    if lean_mode == "off":
        lean_res: dict[str, Any] = {"status": "not-run", "reason": "--lean off"}
    else:
        lean_res = lean_runner.run(gen["text"], [t["lean_name"] for t in gen["theorems"]], sorted(prose["resolved"]),
                                   lean=lean, lake_project=lake_project, lean_path=lean_path)
    dist = distance.measure(extraction, lex, gen, lean_res)
    dist["lean"] = {k: v for k, v in lean_res.items() if k not in ("log", "deps")}
    md = note.render(extraction, gen, dist, lean_res, lex_sha, candidates)
    os.makedirs(out_dir, exist_ok=True)
    files = {
        "extraction.json": _dump(extraction),
        f"{name}.lean": gen["text"],
        "distance.json": _dump(dist),
        "VERIFICATION.md": md,
        "mathlib_candidates.json": _dump(candidates),
    }
    if lean_res.get("log"):
        files["lean_check.log"] = (f"# lean {lean_res.get('lean_version')}  (stub elaborated with the dependency-set command appended; "
                                   f"line numbers match {name}.lean)\n" + lean_res["log"].replace("Claim.lean", f"{name}.lean"))
    for fn, content in files.items():
        with open(os.path.join(out_dir, fn), "w", encoding="utf-8") as fh:
            fh.write(content)
    if lean_mode == "require" and lean_res["status"] != "elaborated":
        raise LeanRequired("Lean elaboration required but status is %s: %s (outputs were still written to %s)" % (
            lean_res["status"], (lean_res.get("reason") or lean_res.get("log", ""))[:1500].strip(), out_dir))
    return {"out_dir": out_dir, "files": sorted(files), "extraction": extraction, "gen": gen, "distance": dist,
            "candidates": candidates,
            "lean": {k: v for k, v in lean_res.items() if k not in ("log", "deps")}}
