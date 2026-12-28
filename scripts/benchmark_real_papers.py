#!/usr/bin/env python3
"""Offline real-paper prose-to-declaration benchmark.

    python scripts/benchmark_real_papers.py
    python scripts/benchmark_real_papers.py --json --out out/real-papers
    python scripts/benchmark_real_papers.py --verify-source HeywoodGeblomi/qwe-lean=/path/to/qwe-lean

Every distance is a lexical proxy. The run never invokes Lean or the network.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from claim_to_formal import distance, lexicon, names, pipeline  # noqa: E402

DATA = ROOT / "eval" / "real_papers" / "cases.json"
EXPECTED = ROOT / "eval" / "real_papers" / "expected.json"
INDEX = ROOT / "claim_to_formal" / "data" / "mathlib-v4.35.0.sqlite"
SCHEMA = "claim-to-formal/real-paper-benchmark/v1"
UNICODE_SORTS = {"ℕ": "Nat", "ℤ": "Int", "ℚ": "Rat", "ℝ": "Real", "ℂ": "Complex"}


def dump(obj: Any) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False) + "\n"


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_json(path: Path) -> Any:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def validate(doc: dict[str, Any]) -> None:
    """Check the stored benchmark's structure, provenance fields, and content hashes."""
    if doc.get("schema") != SCHEMA:
        raise ValueError("unknown benchmark schema")
    cases = doc["cases"]
    if not cases:
        raise ValueError("benchmark has no cases")
    ids = set()
    for key, p in doc["papers"].items():
        arxiv = p["arxiv"]
        if not re.fullmatch(r"(?:\d{4}\.\d{4,5}|[a-z-]+/\d{7})v\d+", arxiv):
            raise ValueError(f"{key}: arXiv ID must be versioned")
        if p["url"] != "https://arxiv.org/abs/" + arxiv:
            raise ValueError(f"{key}: arXiv URL does not match ID")
        if not p["title"] or not p["authors"]:
            raise ValueError(f"{key}: missing paper metadata")
    for c in cases:
        cid = c["id"]
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", cid) or cid in ids:
            raise ValueError(f"invalid or duplicate case id: {cid}")
        ids.add(cid)
        if c["paper"] not in doc["papers"]:
            raise ValueError(f"{cid}: unknown paper")
        if not c["claim"].strip() or sha(c["claim"]) != c["claim_sha256"]:
            raise ValueError(f"{cid}: claim hash mismatch")
        if c["correspondence"] not in ("direct", "partial"):
            raise ValueError(f"{cid}: unknown correspondence label")
        if not c["declarations"]:
            raise ValueError(f"{cid}: no reference declarations")
        seen = set()
        for d in c["declarations"]:
            if d["name"] in seen:
                raise ValueError(f"{cid}: duplicate declaration {d['name']}")
            seen.add(d["name"])
            if not re.fullmatch(r"[0-9a-f]{40}", d["commit"]) or not re.fullmatch(r"[0-9a-f]{40}", d["git_blob"]):
                raise ValueError(f"{cid}: invalid Git object id")
            for field in ("file_sha256", "signature_sha256"):
                if not re.fullmatch(r"[0-9a-f]{64}", d[field]):
                    raise ValueError(f"{cid}: invalid {field}")
            path = Path(d["path"])
            if path.is_absolute() or ".." in path.parts or path.suffix != ".lean":
                raise ValueError(f"{cid}: invalid Lean path")
            if not isinstance(d["line"], int) or d["line"] < 1:
                raise ValueError(f"{cid}: invalid line number")
            url = f"https://github.com/{d['repo']}/blob/{d['commit']}/{d['path']}#L{d['line']}"
            if d["url"] != url:
                raise ValueError(f"{cid}: declaration URL does not match provenance")
            sig = d["signature"]
            short = d["name"].split(".")[-1]
            if not re.match(r"theorem\s+" + re.escape(short) + r"(?:\s|:|$)", sig) or ":=" in sig:
                raise ValueError(f"{cid}: signature does not match declaration {d['name']}")
            if sha(sig) != d["signature_sha256"]:
                raise ValueError(f"{cid}: signature hash mismatch")
    for ctl in doc["controls"]:
        if ctl["claim_case"] not in ids or ctl["reference_case"] not in ids:
            raise ValueError("control refers to an unknown case")
        if ctl["claim_case"] == ctl["reference_case"]:
            raise ValueError("control must pair different cases")


def verify_source(doc: dict[str, Any], repo: str, directory: Path) -> int:
    """Verify stored excerpts against a local copy of the pinned repository files."""
    checked = 0
    for c in doc["cases"]:
        for d in c["declarations"]:
            if d["repo"] != repo:
                continue
            b = (directory / d["path"]).read_bytes()
            blob = hashlib.sha1(b"blob " + str(len(b)).encode() + b"\0" + b).hexdigest()
            if hashlib.sha256(b).hexdigest() != d["file_sha256"] or blob != d["git_blob"]:
                raise ValueError(f"{c['id']}: {repo}/{d['path']} differs from the pinned file")
            lines = b.decode("utf-8").splitlines()
            sig = d["signature"].splitlines()
            start = d["line"] - 1
            actual = lines[start:start + len(sig)]
            if actual:
                actual[-1] = actual[-1].split(":=", 1)[0].rstrip()
            if actual != sig:
                raise ValueError(f"{c['id']}: signature differs from {repo}/{d['path']}")
            if "context" in d and d["context"] not in lines[:start]:
                raise ValueError(f"{c['id']}: context missing from {repo}/{d['path']}")
            checked += 1
    if not checked:
        raise ValueError(f"no benchmark declarations from repository {repo}")
    return checked


def reference_set(declarations: list[dict[str, Any]], lex: dict[str, Any]) -> set[str]:
    """Lexicon constants written in the reference statements, excluding theorem names and proofs."""
    out: set[str] = set()
    for d in declarations:
        body = re.sub(r"^theorem\s+\S+", "", d["signature"], count=1)
        text = d.get("context", "") + "\n" + body
        # Lean's lambda/match arrow is not the greater-than relation.
        text = text.replace("=>", " ")
        for symbol, name in UNICODE_SORTS.items():
            text = text.replace(symbol, " " + name + " ")
        real, _ = distance.lexical_formal_set(text, lex, "Benchmark")
        out.update(real)
    return out


def reference_distance(prose: dict[str, Any], declarations: list[dict[str, Any]], lex: dict[str, Any]) -> dict[str, Any]:
    p_real = set(prose["resolved"])
    p_ph = set(prose["placeholders"])
    f_real = reference_set(declarations, lex)
    matched = distance.jaccard(p_real | {distance.ph(k) for k in p_ph}, f_real)
    strict = distance.jaccard(p_real | {distance.ph(k) + "@prose" for k in p_ph}, f_real)
    return {
        "placeholders_matched": matched,
        "placeholders_strict": strict,
        "shared": sorted(p_real & f_real),
        "only_in_prose": sorted(p_real - f_real),
        "only_in_reference": sorted(f_real - p_real),
        "prose_placeholders": sorted(p_ph),
    }


def mean(values: list[float]) -> float:
    return round(sum(values) / len(values), 6)


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "cases": len(rows),
        "clauses": sum(r["extraction"]["clauses"] for r in rows),
        "formalized_clauses": sum(r["extraction"]["formalized"] for r in rows),
        "unparsed_clauses": sum(r["extraction"]["unparsed"] for r in rows),
        "placeholders": sum(r["placeholders"] for r in rows),
        "mean_stub_strict": mean([r["stub"]["placeholders_strict"]["jaccard_distance"] for r in rows]),
        "mean_stub_matched": mean([r["stub"]["placeholders_matched"]["jaccard_distance"] for r in rows]),
        "mean_reference_strict": mean([r["reference"]["placeholders_strict"]["jaccard_distance"] for r in rows]),
        "stub_both_empty": sum(r["stub_both_empty"] for r in rows),
        "reference_both_empty": sum(r["reference"]["placeholders_strict"]["union"] == 0 for r in rows),
    }


def evaluate(doc: dict[str, Any], out_dir: Path | None = None) -> dict[str, Any]:
    validate(doc)
    if not INDEX.is_file():
        raise ValueError("the shipped Mathlib index is missing")
    lex = lexicon.load()
    rows = []
    prose_by_id = {}
    # The pipeline's optional candidate check is independent of lean_mode.
    # Disable it for this offline run and restore the caller's environment.
    saved = os.environ.pop("C2F_TEST_LEAN", None)
    try:
        with tempfile.TemporaryDirectory(prefix="c2f-real-papers-") as tmp:
            for c in doc["cases"]:
                cid = c["id"]
                target = Path(tmp) / cid
                res = pipeline.run(c["claim"], str(target), name="Benchmark", lean_mode="off",
                                   mathlib="auto", mathlib_index=str(INDEX), mathlib_k=20)
                dist = res["distance"]
                if dist["faithful"] or res["lean"]["status"] != "not-run":
                    raise ValueError(f"{cid}: expected a Lean-free lexical proxy")
                if res["candidates"]["status"] != "unverified":
                    raise ValueError(f"{cid}: Mathlib lookup did not return unverified candidates")
                ex = res["extraction"]
                prose = distance.prose_sets(ex, lex, names.assign(ex))
                prose_by_id[cid] = prose
                rows.append({
                    "id": cid,
                    "arxiv": doc["papers"][c["paper"]]["arxiv"],
                    "locator": c["locator"],
                    "correspondence": c["correspondence"],
                    "declarations": [d["name"] for d in c["declarations"]],
                    "extraction": dict(ex["coverage"]),
                    "low_confidence_spans": len(ex["low_confidence"]),
                    "placeholders": len(res["gen"]["placeholders"]),
                    "stub": dist["profile"]["direct"],
                    "stub_both_empty": dist["profile"]["direct"]["placeholders_strict"]["union"] == 0,
                    "reference": reference_distance(prose, c["declarations"], lex),
                    "mathlib_top5": [h["name"] for h in res["candidates"]["ranked"][:5]],
                })
            if out_dir is not None:
                out_dir.mkdir(parents=True, exist_ok=True)
                for c in doc["cases"]:
                    shutil.copytree(Path(tmp) / c["id"], out_dir / c["id"], dirs_exist_ok=True)
    finally:
        if saved is not None:
            os.environ["C2F_TEST_LEAN"] = saved

    by_id = {c["id"]: c for c in doc["cases"]}
    row_by_id = {r["id"]: r for r in rows}
    controls = []
    for ctl in doc["controls"]:
        a, b = ctl["claim_case"], ctl["reference_case"]
        ref = reference_distance(prose_by_id[a], by_id[b]["declarations"], lex)
        paired = row_by_id[a]["reference"]["placeholders_strict"]["jaccard_distance"]
        crossed = ref["placeholders_strict"]["jaccard_distance"]
        controls.append({
            "claim_case": a,
            "reference_case": b,
            "paired_strict": paired,
            "cross_paired_strict": crossed,
            "comparison": "paired lower" if paired < crossed else "cross-paired lower" if crossed < paired else "tie",
            "reference": ref,
        })
    return {
        "schema": "claim-to-formal/real-paper-results/v1",
        "method": "LEXICAL PROXY: direct Jaccard distance between lexicon-based sets; Lean was not run",
        "faithful": False,
        "dataset_sha256": sha(dump(doc)),
        "summary": summarize(rows),
        "by_correspondence": {
            label: summarize([r for r in rows if r["correspondence"] == label])
            for label in ("direct", "partial") if any(r["correspondence"] == label for r in rows)
        },
        "cases": rows,
        "controls": controls,
    }


def table(result: dict[str, Any]) -> str:
    lines = [
        "LEXICAL PROXY - not the proof-distance-lean measurement. Lower distance = more shared named constants.",
        "",
        "| Case | Correspondence | Formalized clauses | Placeholders | Stub strict | Stub matched | Reference strict |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for r in result["cases"]:
        e = r["extraction"]
        mark = " †" if r["stub_both_empty"] else ""
        lines.append(
            f"| {r['id']} | {r['correspondence']} | {e['formalized']}/{e['clauses']} | {r['placeholders']} | "
            f"{r['stub']['placeholders_strict']['jaccard_distance']:.6f}{mark} | "
            f"{r['stub']['placeholders_matched']['jaccard_distance']:.6f}{mark} | "
            f"{r['reference']['placeholders_strict']['jaccard_distance']:.6f}"
            + (" †" if r['reference']['placeholders_strict']['union'] == 0 else "") + " |")
    s = result["summary"]
    lines.append(
        f"| **All {s['cases']} (mean distances)** | | {s['formalized_clauses']}/{s['clauses']} | {s['placeholders']} | "
        f"{s['mean_stub_strict']:.6f} | {s['mean_stub_matched']:.6f} | {s['mean_reference_strict']:.6f} |")
    if any(r["stub_both_empty"] or r["reference"]["placeholders_strict"]["union"] == 0 for r in result["cases"]):
        lines += ["", "† Both dependency sets are empty; the Jaccard convention gives 0. This is not a successful formalization."]
    lines += ["", "| Cross-paired control | Paired reference strict | Cross-paired reference strict | Result |",
              "|---|---:|---:|---|"]
    for c in result["controls"]:
        lines.append(f"| {c['claim_case']} → {c['reference_case']} | {c['paired_strict']:.6f} | "
                     f"{c['cross_paired_strict']:.6f} | {c['comparison']} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, default=DATA, help="benchmark dataset (default: eval/real_papers/cases.json)")
    ap.add_argument("--expected", type=Path, default=None, help="expected results to compare against")
    ap.add_argument("--json", action="store_true", help="print the full result as JSON")
    ap.add_argument("--out", type=Path, help="also write per-case pipeline outputs and results.json here")
    ap.add_argument("--no-check", action="store_true", help="run without comparing against expected results")
    ap.add_argument("--verify-source", action="append", default=[], metavar="REPO=DIR",
                    help="verify excerpts against a local checkout of REPO at the pinned commit (repeatable)")
    args = ap.parse_args(argv)
    try:
        doc = read_json(args.data)
        validate(doc)
        for spec in args.verify_source:
            if "=" not in spec:
                raise ValueError("--verify-source expects REPO=DIR")
            repo, directory = spec.split("=", 1)
            n = verify_source(doc, repo, Path(directory))
            print(f"verified {n} declaration(s) from {repo}", file=sys.stderr)
        result = evaluate(doc, args.out)
        rendered = dump(result)
        if args.out is not None:
            (args.out / "results.json").write_text(rendered, encoding="utf-8")
        sys.stdout.write(rendered if args.json else table(result))
        expected = args.expected
        if expected is None and args.data.resolve() == DATA.resolve():
            expected = EXPECTED
        if not args.no_check and expected is not None:
            if read_json(expected) != result:
                print(f"error: benchmark results differ from {expected}", file=sys.stderr)
                return 1
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
