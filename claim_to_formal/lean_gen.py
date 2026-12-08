"""Lean 4 / Mathlib-style stub generation from an extraction.

Every theorem ends in `sorry`. Every term the lexicon could not resolve is a named `axiom`
under `<Name>.Placeholder`, with a docstring that says so. Nothing is proved here.
"""
from __future__ import annotations

import re
from typing import Any

from . import __version__
from . import names as nm

ATOMIC = {"atom", "true"}


class Gen:
    def __init__(self, ex: dict[str, Any], lex: dict[str, Any], ns: str):
        self.ex, self.lex, self.ns = ex, lex, ns
        self.names = nm.assign(ex)
        self.sorts = {s["phrase"]: s for s in ex["sorts"]}
        self.vars = ex["variables"]
        self.consts = ex["constants"]
        self.decls: dict[str, dict[str, Any]] = {}   # lean short name -> decl info
        self.order: list[str] = []

    # -- sorts / terms -------------------------------------------------------------
    def sort_lean(self, phrase: str) -> str:
        s = self.sorts[phrase]
        if s["resolved"]:
            return s["lean"]
        name = self.names[("sort", phrase)]
        self.declare(name, "sort", f"Type", phrase, f"undefined term \"{phrase}\" (introduced as an opaque type)")
        return f"Placeholder.{name}"

    def term(self, t: dict[str, Any]) -> str:
        if "var" in t:
            return t["var"]
        if "const" in t:
            phrase = t["const"]
            name = self.names[("const", phrase)]
            self.declare(name, "const", self.sort_lean(self.consts[phrase]), phrase,
                         f"undefined term \"{phrase}\" (definite description / possessive, introduced as an opaque constant)")
            return f"Placeholder.{name}"
        if "num" in t:
            return t["num"]
        return t["expr"]

    def term_sort(self, t: dict[str, Any]) -> str:
        if "var" in t:
            return self.sort_lean(self.vars[t["var"]])
        if "const" in t:
            return self.sort_lean(self.consts[t["const"]])
        for v in t.get("vars", []):
            if v in self.vars:
                return self.sort_lean(self.vars[v])
        return "Nat"

    def declare(self, name: str, kind: str, typ: str, phrase: str, why: str) -> None:
        if name not in self.decls:
            self.decls[name] = {"kind": kind, "type": typ, "phrase": phrase, "why": why}
            self.order.append(name)

    # -- formulas -----------------------------------------------------------------
    def fm(self, f: dict[str, Any]) -> str:
        op = f["op"]
        if op == "true":
            return "True"
        if op == "atom":
            return self.atom(f)
        if op == "not":
            inner = self.fm(f["arg"])
            return f"¬{inner}" if f["arg"]["op"] == "atom" and " " not in inner else f"¬({inner})"
        if op == "and":
            return " ∧ ".join(self.paren(a) for a in f["args"])
        if op in ("forall", "exists", "exists_unique", "none"):
            sort = self.sort_lean(f["sort"])
            guards = [self.fm(g) for g in f["guards"]]
            body = self.fm(f["body"]) if f["body"]["op"] != "true" else None
            if op == "forall":
                inner = self.paren(f["body"])
                for g in reversed(guards):
                    inner = f"{g} → {inner}"
                return f"∀ {f['var']} : {sort}, {inner}"
            parts = [self.paren(g) for g in f["guards"]] + ([self.paren(f["body"])] if body else [])
            inner = " ∧ ".join(parts) if parts else "True"
            if op == "exists":
                return f"∃ {f['var']} : {sort}, {inner}"
            if op == "exists_unique":
                return f"∃! {f['var']} : {sort}, {inner}"
            return f"¬∃ {f['var']} : {sort}, {inner}"
        raise ValueError(f"cannot render {op}")

    def paren(self, f: dict[str, Any]) -> str:
        s = self.fm(f)
        if f["op"] == "true" or (f["op"] == "atom" and not f["resolved"]) or (f["op"] == "not" and f["arg"]["op"] == "atom"):
            return s
        return f"({s})"

    def atom(self, f: dict[str, Any]) -> str:
        args = f["args"]
        if f["resolved"]:
            rendered = [self.term(a) if ("var" in a or "num" in a) else f"({self.term(a)})" if "expr" in a else self.term(a) for a in args]
            return f["resolved"]["lean"].format(*rendered)
        name = self.names[("pred", f["pred"], len(args))]
        typ = " → ".join([self.term_sort(a) for a in args] + ["Prop"])
        self.declare(name, "pred", typ, f["pred"], f"undefined term \"{f['pred']}\" (introduced as an opaque predicate)")
        rendered = [self.term(a) if "var" in a or "num" in a or "const" in a else f"({self.term(a)})" for a in args]
        return " ".join([f"Placeholder.{name}"] + rendered)

    # -- theorems ---------------------------------------------------------------------
    def theorem(self, a: dict[str, Any]) -> tuple[str, str]:
        slug = "_".join(re.findall(r"[A-Za-z0-9]+", a["text"])[:5]).lower()
        tname = f"{a['id']}_{slug}"
        binders = " ".join(f"({b['var']} : {self.sort_lean(b['sort'])})" for b in a["binders"])
        hyps = " ".join(f"(h{i + 1} : {self.fm(h)})" for i, h in enumerate(a["hypotheses"]))
        concl = self.fm(a["conclusion"])
        sig = " ".join(x for x in (binders, hyps) if x)
        doc = (f"/-- {a['id']} (extraction confidence {a['confidence']:.2f}). Source: \"{a['text'].replace('-/', '- /')}\" -/")
        text = f"{doc}\ntheorem {tname}{(' ' + sig) if sig else ''} :\n    {concl} := by\n  sorry\n"
        return tname, text

    def candidate_stub(self, a: dict[str, Any], candidates: dict[str, Any] | None) -> tuple[str, str]:
        """A theorem that only carries lookup hits when no template matched.

        The conclusion is ``True``. The docstring is labelled ``C2F CANDIDATES ONLY``
        and lists the claim-level candidates. It is not a formalization of the clause.
        """
        tname = f"{a['id']}_candidates_only"
        ranked = []
        if candidates and candidates.get("status") == "unverified":
            ranked = list(candidates.get("ranked") or [])
        if ranked:
            shown = " ; ".join(str(hit["name"]).replace("-/", "- /") for hit in ranked)
        elif not candidates or candidates.get("status") == "off":
            shown = "lookup off"
        elif candidates.get("status") == "index-missing":
            shown = "no index"
        else:
            shown = "none"
        src = a["text"].replace("-/", "- /")
        doc = (
            f"/-- {a['id']} C2F CANDIDATES ONLY (no template matched). "
            f"This theorem is not a formalization of the clause. "
            f"Lookup candidates (unverified, not elaborated): {shown}. "
            f"Source: \"{src}\" -/"
        )
        text = f"{doc}\ntheorem {tname} :\n    True := by\n  sorry\n"
        return tname, text


def _candidate_lines(candidates: dict[str, Any] | None) -> list[str]:
    """File-level comment. Names here are retrieval hits, not terms in the theorems."""
    if not candidates or candidates.get("status") == "off":
        return []
    status = candidates["status"]
    lines = ["/-", "C2F MATHLIB CANDIDATES", f"status: {status}"]
    mathlib = candidates.get("mathlib") or {}
    if mathlib.get("tag"):
        commit = mathlib.get("commit") or ""
        short = commit[:12]
        lines.append(f"mathlib: {mathlib['tag']} ({short})")
    lines.append("Ranked by BM25 over declaration names and docstrings from the pinned Mathlib source index.")
    lines.append("A candidate stays unverified unless `resolution=verified`, which is set only when")
    lines.append("`#check` of that name succeeds under `C2F_TEST_LEAN=1` on Lean 4.35.0 with Mathlib.")
    lines.append("The theorems below do not use these names.")
    lines.append("A placeholder axiom remains where the lexicon did not resolve a term.")
    ranked = candidates.get("ranked") or []
    if status == "index-missing":
        lines.append("No index file was found, so there are no candidates.")
    elif not ranked:
        lines.append("No indexed declaration matched this claim.")
    else:
        for hit in ranked:
            # Declaration names do not contain `-/`; keep the comment well-formed if one ever does.
            name = str(hit["name"]).replace("-/", "- /")
            resolution = hit.get("resolution") or "unverified"
            lines.append(
                f"{hit['rank']}. {name}  score={hit['score']:.6f}  kind={hit['kind']}  "
                f"module={hit['module']}  resolution={resolution}"
            )
    lines.append("-/")
    lines.append("")
    return lines


def _concept_note(candidates: dict[str, Any] | None, phrase: str) -> str:
    if not candidates or candidates.get("status") != "unverified":
        return ""
    hits = []
    for concept in candidates.get("by_concept") or []:
        if concept.get("concept") == phrase:
            hits = concept.get("ranked") or []
            break
    if not hits:
        return " C2F CANDIDATES (unverified, not elaborated): none."
    shown = " ; ".join(
        f"{str(h['name']).replace('-/', '- /')} ({h['score']:.6f})" for h in hits
    )
    return f" C2F CANDIDATES (unverified, not elaborated): {shown}."


def generate(ex: dict[str, Any], lex: dict[str, Any], ns: str = "Claim", imports: str = "Mathlib",
             candidates: dict[str, Any] | None = None) -> dict[str, Any]:
    g = Gen(ex, lex, ns)
    thms, thm_text, skipped = [], [], []
    for a in ex["assertions"]:
        if a["status"] != "formalized":
            skipped.append(a)
            tname, text = g.candidate_stub(a, candidates)
            thms.append({
                "id": a["id"], "lean_name": f"{ns}.{tname}", "source": a["text"],
                "candidates_only": True,
            })
            thm_text.append(text)
            continue
        tname, text = g.theorem(a)
        thms.append({"id": a["id"], "lean_name": f"{ns}.{tname}", "source": a["text"]})
        thm_text.append(text)
    lines = []
    for imp in [i.strip() for i in imports.split(",") if i.strip()]:
        lines.append(f"import {imp}")
    lines.append("")
    lines.append("/-!")
    lines.append(f"# {ns}: Lean stub generated by claim-to-formal {__version__}")
    lines.append("")
    lines.append(f"Prose claim (sha256 {ex['claim_sha256'][:16]}…):")
    lines.append("")
    lines.append(f"> {ex['claim_text'].replace('-/', '- /')}")
    lines.append("")
    lines.append("## What this file is")
    lines.append("")
    lines.append("A *stub*: each assertion extracted from the claim is stated as a `theorem` whose proof is `sorry`.")
    lines.append("Nothing in this file is proved. Hypotheses are explicit binders.")
    lines.append("")
    lines.append("## Placeholders")
    lines.append("")
    n_ph = len(g.order)
    lines.append(f"{n_ph} term(s) could not be resolved to existing Lean/Mathlib constants and are `axiom`s in")
    lines.append(f"`{ns}.Placeholder` (marked `C2F PLACEHOLDER`). They are uninterpreted: a theorem about them says")
    lines.append("nothing until a human replaces them with real definitions.")
    lines.append("A `C2F MATHLIB CANDIDATES` comment, when present, lists unverified retrieval hits from a pinned")
    lines.append("Mathlib index. Those names are not elaborated and are not used by the theorems.")
    if skipped:
        lines.append("")
        lines.append("## Not formalized")
        lines.append("")
        lines.append("No template matched the clauses below. Each one still has a theorem labelled")
        lines.append("`C2F CANDIDATES ONLY`. Its statement is `True` and its docstring lists the lookup")
        lines.append("candidates. That theorem is not a formalization of the clause.")
        lines.append("")
        for a in skipped:
            lines.append(f"* {a['id']}: \"{a['text'].replace('-/', '- /')}\" (no template matched)")
    lines.append("-/")
    lines.append("")
    lines.extend(_candidate_lines(candidates))
    for pl in lex.get("preamble", []):
        lines.append(pl)
    if lex.get("preamble"):
        lines.append("")
    lines.append(f"namespace {ns}")
    lines.append("")
    lines.append("namespace Placeholder")
    lines.append("")
    for n in g.order:
        d = g.decls[n]
        kind = {"pred": "predicate", "const": "constant", "sort": "type"}[d["kind"]]
        note = _concept_note(candidates, d["phrase"])
        lines.append(f"/-- C2F PLACEHOLDER ({kind}): {d['why']}.{note} -/")
        lines.append(f"axiom {n} : {d['type'].replace('Placeholder.', '')}")
        lines.append("")
    lines.append("end Placeholder")
    lines.append("")
    lines.extend("\n".join(thm_text).split("\n"))
    lines.append(f"end {ns}")
    text = "\n".join(lines).rstrip() + "\n"
    ph = [{"name": f"{ns}.Placeholder.{n}", "key": n, "kind": g.decls[n]["kind"], "type": g.decls[n]["type"].replace("Placeholder.", ""),
           "term": g.decls[n]["phrase"]} for n in g.order]
    return {"text": text, "theorems": thms, "placeholders": ph, "skipped": [a["id"] for a in skipped], "namespace": ns,
            "imports": imports}
