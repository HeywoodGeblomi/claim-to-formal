"""Proof-distance, adapted from HeywoodGeblomi/proof-distance-lean (after Nikolaou, arXiv:2611.31811).

The measure is the one in proof-distance-lean's `Extract.lean`: Jaccard distance d = 1 - |A∩B| / |A∪B| between
dependency sets of Lean constants, reported as a profile (axioms / direct / transitive), never as one number.
See docs/DISTANCE.md for exactly how prose is mapped to a dependency set.
"""
from __future__ import annotations

import re
from typing import Any

from . import names as nm

PAPER = "Nikolaou, How Far Apart Are Two Proofs?, arXiv:2611.31811"
SOURCE_IMPL = "HeywoodGeblomi/proof-distance-lean (Extract.lean)"
CAP = 200


def jaccard(a: set[str], b: set[str]) -> dict[str, Any]:
    """Exactly Extract.lean's `jac`: d = 1 - |A∩B|/|A∪B| (0.0 when both sets are empty)."""
    inter = len(a & b)
    union = len(a) + len(b) - inter
    d = 0.0 if union == 0 else 1.0 - inter / union
    return {"size_prose": len(a), "size_formal": len(b), "intersection": inter, "union": union,
            "symmetric_difference": union - inter, "jaccard_distance": round(d, 6)}


def ph(key: str) -> str:
    return f"placeholder:{key}"


def prose_sets(ex: dict[str, Any], lex: dict[str, Any], names: dict[tuple, str]) -> dict[str, Any]:
    """Prose-side dependency set P: the constants the extracted claim commits to (see docs/DISTANCE.md)."""
    sorts = {s["phrase"]: s for s in ex["sorts"]}
    resolved: set[str] = set()      # existing Lean constants
    phs: set[str] = set()           # placeholder keys (undefined terms)
    logic = lex["logic_consts"]
    ops = lex["term_ops"]

    def sort_dep(phrase: str) -> None:
        s = sorts[phrase]
        if s["resolved"]:
            resolved.update(s["consts"])
        else:
            phs.add(names[("sort", phrase)])

    def term_dep(t: dict[str, Any]) -> None:
        if "const" in t:
            phs.add(names[("const", t["const"])])
        elif "num" in t:
            resolved.add("OfNat.ofNat")
        elif "expr" in t:
            for op, c in ops.items():
                if op in t["expr"]:
                    resolved.add(c)
            if re.search(r"(?<![A-Za-z0-9_])\d", t["expr"]):
                resolved.add("OfNat.ofNat")

    for a in ex["assertions"]:
        if a["status"] != "formalized":
            continue
        for b in a["binders"]:
            sort_dep(b["sort"])
    for f in nm.iter_formulas(ex):
        for n in nm.iter_nodes(f):
            op = n["op"]
            if op == "and":
                resolved.add(logic["and"])
            elif op == "not":
                resolved.add(logic["not"])
            elif op in ("exists", "exists_unique", "none"):
                if op == "none":
                    resolved.update([logic["not"], logic["exists"]])
                else:
                    resolved.add(logic[op])
                sort_dep(n["sort"])
                if len(n["guards"]) + (0 if n["body"]["op"] == "true" else 1) >= 2:
                    resolved.add(logic["and"])  # guards and body are joined by `∧`
            elif op == "forall":
                sort_dep(n["sort"])
            elif op == "atom":
                if n["resolved"]:
                    resolved.update(n["resolved"]["consts"])
                else:
                    phs.add(names[("pred", n["pred"], len(n["args"]))])
                for t in n["args"]:
                    term_dep(t)
    # all-placeholder sets (axiom / transitive profile): every opaque sort, constant and predicate is an axiom
    all_ph = {names[k] for k in names}
    # unformalized clauses: lexicon trigger scan over their raw text only (see docs/DISTANCE.md)
    scan: set[str] = lexical_triggers(ex["claim_text"], lex, logic=False)
    for a in ex["assertions"]:
        if a["status"] == "unparsed":
            scan |= lexical_triggers(a["text"], lex, logic=True)
    resolved |= scan
    return {"resolved": resolved, "placeholders": phs, "all_placeholders": all_ph, "scanned": sorted(scan)}


def _phrase_re(phrase: str) -> "re.Pattern[str]":
    parts = [re.escape(w) + r"(?:s|es)?" for w in phrase.lower().split()]
    return re.compile(r"(?<![A-Za-z])" + r"\s+".join(parts) + r"(?![A-Za-z])")


def lexical_triggers(text: str, lex: dict[str, Any], logic: bool = True) -> set[str]:
    """Raw-text scan: constants of every lexicon phrase that occurs in `text` (independent of the extraction).
    With logic=True also the constants of quantifier words (used only for clauses that failed to parse)."""
    low = text.lower()
    out: set[str] = set()
    for table in ("predicates", "relations", "negated_relations", "sorts"):
        for phrase, ent in lex.get(table, {}).items():
            if _phrase_re(phrase).search(low):
                out.update(ent["consts"])
    if logic:
        if re.search(r"\bthere (exist|exists|is|are)\b|\bsome\b", low):
            out.add(lex["logic_consts"]["exists"])
        if re.search(r"\bunique\b|\bexactly one\b", low):
            out.add(lex["logic_consts"]["exists_unique"])
    return out


def _split(names_set: set[str], ns: str) -> tuple[set[str], set[str]]:
    prefix = f"{ns}.Placeholder."
    real = {n for n in names_set if not n.startswith(prefix)}
    keys = {n[len(prefix):] for n in names_set if n.startswith(prefix)}
    return real, keys


def _profile_row(p_real: set[str], p_ph: set[str], f_real: set[str], f_ph: set[str]) -> dict[str, Any]:
    lenient = jaccard(p_real | {ph(k) for k in p_ph}, f_real | {ph(k) for k in f_ph})
    strict = jaccard(p_real | {ph(k) + "@prose" for k in p_ph}, f_real | {ph(k) + "@formal" for k in f_ph})
    return {"placeholders_matched": lenient, "placeholders_strict": strict}


def _only(p_real, p_ph, f_real, f_ph, cap=None):
    P = p_real | {ph(k) for k in p_ph}
    F = f_real | {ph(k) for k in f_ph}
    a, b = sorted(P - F), sorted(F - P)
    if cap and (len(a) > cap or len(b) > cap):
        return {"only_in_prose": a[:cap], "only_in_formal": b[:cap], "truncated": True,
                "only_in_prose_count": len(a), "only_in_formal_count": len(b)}
    return {"only_in_prose": a, "only_in_formal": b}


def measure(ex: dict[str, Any], lex: dict[str, Any], gen: dict[str, Any], lean_result: dict[str, Any]) -> dict[str, Any]:
    names = nm.assign(ex)
    P = prose_sets(ex, lex, names)
    ns = gen["namespace"]
    base = {"paper": PAPER, "metric_source": SOURCE_IMPL,
            "definition": "d = 1 - |P ∩ F| / |P ∪ F| (Jaccard) between the prose-side set P and the formal-side set F",
            "placeholder_policies": {
                "placeholders_matched": "an undefined term counts as shared if prose and formal object both carry it",
                "placeholders_strict": "an undefined term never counts as shared (it is not a real dependency yet)"},
            "prose_resolved_constants": sorted(P["resolved"]), "prose_placeholders": sorted(P["placeholders"]),
            "unparsed_trigger_scan": P["scanned"]}
    deps = (lean_result or {}).get("deps")
    if deps and lean_result.get("status") == "elaborated":
        pdeps = deps["prose"]
        missing = pdeps["missing_in_env"]
        p_direct = (P["resolved"] - set(missing))
        f_direct_raw, f_direct_ph_raw = _split(set(deps["formal"]["direct"]), ns)
        f_direct_sem, f_direct_ph_sem = _split(set(deps["formal"]["direct_semantic"]), ns)
        f_trans, f_trans_ph = _split(set(deps["formal"]["transitive"]), ns)
        f_ax, f_ax_ph = _split(set(deps["formal"]["axioms"]) - {"sorryAx"}, ns)
        p_trans_real, _ = _split(set(pdeps["transitive"]), ns)
        p_ax_real, _ = _split(set(pdeps["axioms"]), ns)
        # placeholders on the prose side are all those the extraction introduced; direct = those in the statement
        rows = {
            "axioms": _profile_row(p_ax_real, P["all_placeholders"], f_ax, f_ax_ph),
            "direct_raw": _profile_row(p_direct, P["placeholders"], f_direct_raw, f_direct_ph_raw),
            "direct": _profile_row(p_direct, P["placeholders"], f_direct_sem, f_direct_ph_sem),
            "transitive": _profile_row(p_trans_real, P["all_placeholders"], f_trans, f_trans_ph),
        }
        diffs = {
            "direct": _only(p_direct, P["placeholders"], f_direct_sem, f_direct_ph_sem),
            "direct_raw": _only(p_direct, P["placeholders"], f_direct_raw, f_direct_ph_raw),
            "axioms": _only(p_ax_real, P["all_placeholders"], f_ax, f_ax_ph),
            "transitive": _only(p_trans_real, P["all_placeholders"], f_trans, f_trans_ph, cap=CAP),
        }
        headline = rows["direct"]["placeholders_strict"]["jaccard_distance"]
        return {**base, "method": "proof-distance-lean dependency-set Jaccard, computed by Lean on the elaborated stub",
                "faithful": True, "lean_version": deps["lean_version"],
                "profile": rows, "differences": diffs, "headline": {"measure": "direct", "placeholders": "strict",
                                                                    "value": headline},
                "sorry_ax_in_formal_axioms": "sorryAx" in set(deps["formal"]["axioms"]),
                "prose_constants_missing_in_env": missing,
                "set_sizes": {"formal_direct": len(f_direct_raw) + len(f_direct_ph_raw),
                              "formal_transitive": len(f_trans) + len(f_trans_ph)}}
    # lexical proxy (no Lean): NOT the proof-distance-lean measurement
    f_real, f_ph = lexical_formal_set(gen["text"], lex, ns)
    p_real = P["resolved"]
    p_ph = P["placeholders"]
    row = _profile_row(p_real, p_ph, f_real, f_ph)
    return {**base, "method": "LEXICAL PROXY: formal side read off the stub's text, not elaborated by Lean",
            "faithful": False,
            "reason": (lean_result or {}).get("reason") or (lean_result or {}).get("status", "lean not run"),
            "profile": {"direct": row}, "differences": {"direct": _only(p_real, p_ph, f_real, f_ph)},
            "headline": {"measure": "direct (lexical proxy)", "placeholders": "strict",
                         "value": row["placeholders_strict"]["jaccard_distance"]}}


def lexical_formal_set(text: str, lex: dict[str, Any], ns: str) -> tuple[set[str], set[str]]:
    """Weak fallback: scan theorem statements in the stub text for constants and placeholder names."""
    body = text.split("end Placeholder", 1)[1] if "end Placeholder" in text else text
    # Docstrings, then block comments. The Mathlib candidate list is a block comment;
    # it is not part of any theorem statement and must not change the proxy.
    body = re.sub(r"/--.*?-/", " ", body, flags=re.S)
    body = re.sub(r"/-.*?-/", " ", body, flags=re.S)
    stmts = body.replace(":=", " ")
    real: set[str] = set()
    keys: set[str] = set(re.findall(r"Placeholder\.([A-Za-z_][A-Za-z0-9_']*)", stmts))
    sym = {"∃!": "ExistsUnique", "∧": "And", "¬": "Not", "∨": "Or", "↔": "Iff"}
    stmts2 = stmts
    for s, c in sym.items():
        if s in stmts2:
            real.add(c)
            stmts2 = stmts2.replace(s, " ")
    if "∃" in stmts2:
        real.add("Exists")
    for table in ("predicates", "relations", "negated_relations"):
        for ent in lex.get(table, {}).values():
            head = ent["lean"].replace("{0}", "").replace("{1}", "").strip()
            if head and head in stmts and re.fullmatch(r"[^\s]+", head):
                real.update(ent["consts"])
    for ent in lex["sorts"].values():
        if ent["lean"] in stmts:
            real.update(ent["consts"])
    if re.search(r"(?<![A-Za-z0-9_])\d", stmts):
        real.add("OfNat.ofNat")
    return real, keys
