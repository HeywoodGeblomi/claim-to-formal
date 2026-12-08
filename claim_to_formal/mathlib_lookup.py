"""Offline lookup of Mathlib declaration names.

The index is a SQLite FTS5 table built from a pinned Mathlib checkout
(see ``scripts/build_mathlib_index.py``). Search is BM25 over the tokenized
fully-qualified name and over the docstring plus the module path. Porter
stemming is the FTS5 tokenizer. Nothing here calls a model or the network.

Hits are unverified: the index is source text, not an elaborated environment.
The pipeline keeps placeholder axioms wherever the lexicon did not resolve a
term, whether or not a candidate name was found.
"""
from __future__ import annotations

import os
import re
import sqlite3
from typing import Any

from .mathlib_text import index_text, query_tokens

PIN_REPO = "https://github.com/leanprover-community/mathlib4"
PIN_TAG = "v4.35.0"
PIN_COMMIT = "56a005855ea17e0b0958f73ec801ae140b0a1679"
PIN_TOOLCHAIN = "leanprover/lean4:v4.35.0"
PIN_ROOTS = "Mathlib"

# A priori: a shared name component is stronger evidence than a shared
# docstring word. Not fitted to a benchmark.
NAME_WEIGHT = 5.0
DOC_WEIGHT = 1.0
# Equal to the docstring, not above it. Binders left of the colon and `[...]`
# instance arguments are stripped before this column is filled. The value 1.0
# is the dev-split choice in eval/dev_nl.json: among 0, 0.25, 0.5 and 1, hit@5
# was highest at 1 (15/40). hit@20 tied with 0.5 at 22/40, and hit@5 broke the
# tie. Name weight 5 and docstring weight 1 were not changed. The held-out 20
# were not used.
SIG_WEIGHT = 1.0
# Docstring tokens copied from definitions named in an empty-doc declaration's
# header, plus the head constant of a section variable the header mentions.
# Source text only; no synonyms. On the 120-row dev split the eligible setting
# with the highest MRR was weight 0.75 with every non-empty borrowed field
# padded to 40 tokens (MRR 0.339703, hit@1 30/120, baseline hit@1 11/120).
# The held-out 20 were not used.
REF_WEIGHT = 0.75
# Borrowed text kept in the index, in tokens, after the character cut below.
REF_TOKEN_CAP: int | None = 40
REF_PAD = True
REF_CHAR_CAP = 4000
_PAD_TOKEN = "c2fpad"
_REF_KINDS = frozenset({"def", "abbrev", "structure", "class", "inductive"})
_REF_SKIP = frozenset({
    "Prop", "Type", "Sort", "True", "False", "by", "if", "then", "else", "fun", "let",
    "where", "extends", "match", "with", "do", "have", "show", "from", "at", "in",
})
_REF_IDENT = re.compile(
    r"(?:[^\W\d_]|_)(?:[^\W\d_]|[0-9_]|')*(?:\.(?:[^\W\d_]|_)(?:[^\W\d_]|[0-9_]|')*)*"
)
DEFAULT_K = 20
CONCEPT_K = 5
MAX_K = 50
INDEX_DOC_CHARS = 1200
SNIPPET_CHARS = 240
SCHEMA = "claim-to-formal/mathlib-candidates/v1"

_UNVERIFIED = (
    "Ranked by BM25 over declaration names and docstrings from the pinned Mathlib "
    "source index. Not elaborated against Mathlib. A candidate is not a claim that "
    "it states the prose, and the stub still uses a placeholder axiom where the "
    "lexicon did not resolve a term."
)


def default_index_path() -> str:
    env = os.environ.get("C2F_MATHLIB_INDEX")
    if env:
        return env
    return os.path.join(os.path.dirname(__file__), "data", "mathlib-v4.35.0.sqlite")


def _resolve_path(index_path: str | None) -> str:
    return index_path or default_index_path()


def read_meta(path: str) -> dict[str, str] | None:
    if not path or not os.path.isfile(path):
        return None
    try:
        conn = sqlite3.connect(path)
    except sqlite3.Error:
        return None
    try:
        conn.execute("PRAGMA query_only = ON")
        rows = conn.execute("SELECT key, value FROM meta").fetchall()
    except sqlite3.Error:
        return None
    finally:
        conn.close()
    return {k: v for k, v in rows}


def pin_view(meta: dict[str, str] | None) -> dict[str, str]:
    meta = meta or {}
    return {
        "repo": meta.get("repo", PIN_REPO),
        "tag": meta.get("tag", ""),
        "commit": meta.get("commit", ""),
        "lean_toolchain": meta.get("lean_toolchain", ""),
        "indexed_roots": meta.get("indexed_roots", ""),
        "decl_count": meta.get("decl_count", ""),
    }


def _snippet(doc: str) -> str:
    return " ".join((doc or "").split())[:SNIPPET_CHARS]


def _search_doc(doc: str, module: str) -> str:
    mod = module[len("Mathlib."):] if module.startswith("Mathlib.") else module
    return index_text(f"{(doc or '')[:INDEX_DOC_CHARS]} {mod}")


def _search_sig(signature: str) -> str:
    tokens = [tok for tok in index_text(signature or "").split() if len(tok) >= 2]
    return " ".join(tokens)


def indexed_ref(text: str, *, token_cap: int | None = None, pad: bool = False) -> str:
    """Tokens for ``search_ref``. ``token_cap`` bounds document length.

    ``pad`` extends a non-empty field to ``token_cap`` with a token that is not
    a query word, so every borrowed field has the same length and BM25's ``b``
    term does not prefer the shorter one. SQLite FTS5 hardcodes ``b = 0.75``.
    """
    tokens = [tok for tok in index_text(text or "").split() if len(tok) >= 2 and tok != _PAD_TOKEN]
    if token_cap is not None:
        tokens = tokens[:token_cap]
    if pad and token_cap and tokens and len(tokens) < token_cap:
        tokens.extend([_PAD_TOKEN] * (token_cap - len(tokens)))
    return " ".join(tokens)


def _shared_prefix(referrer: str, candidate: str) -> int:
    left, right = referrer.split("."), candidate.split(".")
    n = 0
    for a, b in zip(left, right):
        if a != b:
            break
        n += 1
    return n


def attach_referenced_docs(decls: list[dict[str, str]], *, limit: int = 8) -> None:
    """Fill ``ref_doc`` from docstrings of definitions named in an empty docstring.

    Only ``def``, ``abbrev``, ``structure``, ``class`` and ``inductive`` count.
    A bare name is used when one such declaration has that final component, or
    when one of several shares a strictly longer namespace prefix with the
    referrer. A section variable is followed to the head constant of its type,
    so ``variable (J : GrothendieckTopology C)`` contributes that structure when
    the statement mentions ``J``. No synonyms are introduced. Declarations that
    already have a docstring get an empty ``ref_doc``.
    """
    by_name: dict[str, str] = {}
    by_last: dict[str, list[tuple[str, str]]] = {}
    for decl in decls:
        doc = (decl.get("doc") or "").strip()
        if not doc or decl.get("kind") not in _REF_KINDS:
            continue
        by_name[decl["name"]] = doc
        by_last.setdefault(decl["name"].split(".")[-1], []).append((decl["name"], doc))
    for decl in decls:
        if (decl.get("doc") or "").strip():
            decl["ref_doc"] = ""
            continue
        source = decl.get("header") or decl.get("signature") or ""
        var_types = decl.get("var_types") or {}
        pieces: list[str] = []
        seen: set[str] = set()

        def take(ident: str) -> None:
            if len(pieces) >= limit or ident in _REF_SKIP or ident in seen or ident == decl.get("name"):
                return
            doc = by_name.get(ident)
            resolved = ident
            if doc is None and "." not in ident:
                cands = by_last.get(ident) or []
                if len(cands) == 1:
                    resolved, doc = cands[0]
                elif len(cands) > 1:
                    scored = [(_shared_prefix(decl.get("name") or "", name), name, text) for name, text in cands]
                    best = max(scored, key=lambda row: row[0])[0]
                    winners = [row for row in scored if row[0] == best and row[0] > 0]
                    if len(winners) == 1:
                        resolved, doc = winners[0][1], winners[0][2]
            if not doc or resolved in seen:
                return
            seen.add(resolved)
            seen.add(ident)
            pieces.append(doc)

        for match in _REF_IDENT.finditer(source):
            ident = match.group(0)
            take(ident)
            head = var_types.get(ident.split(".")[0])
            if head:
                take(head)
            if len(pieces) >= limit:
                break
        decl["ref_doc"] = " ".join(pieces)[:REF_CHAR_CAP]


def build_index(decls: list[dict[str, str]], path: str, meta: dict[str, str], *,
               ref_token_cap: int | None = None, ref_pad: bool = False) -> int:
    """Write a fresh index. Returns the number of distinct declaration names."""
    best: dict[str, dict[str, str]] = {}
    for decl in decls:
        name = decl["name"]
        prev = best.get(name)
        if prev is None:
            best[name] = decl
            continue
        # Same winner as the previous index (longer docstring, then module name).
        # A discarded duplicate may still donate a longer signature.
        new_doc = len(decl.get("doc") or "")
        old_doc = len(prev.get("doc") or "")
        take_new = new_doc > old_doc or (new_doc == old_doc and decl["module"] < prev["module"])
        if take_new:
            if len(decl.get("signature") or "") < len(prev.get("signature") or ""):
                decl = dict(decl)
                decl["signature"] = prev["signature"]
            best[name] = decl
        elif len(decl.get("signature") or "") > len(prev.get("signature") or ""):
            prev = dict(prev)
            prev["signature"] = decl["signature"]
            best[name] = prev
    rows = [best[name] for name in sorted(best)]
    attach_referenced_docs(rows)
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp = path + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    conn = sqlite3.connect(tmp)
    try:
        conn.execute("PRAGMA journal_mode = OFF")
        conn.execute("PRAGMA synchronous = OFF")
        conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
        conn.execute(
            "CREATE TABLE decl (id INTEGER PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, "
            "module TEXT NOT NULL, doc TEXT NOT NULL)"
        )
        conn.execute(
            "CREATE VIRTUAL TABLE decl_fts USING fts5("
            "search_name, search_doc, search_sig, search_ref, content='', tokenize='porter unicode61')"
        )
        meta_rows = dict(meta)
        meta_rows["decl_count"] = str(len(rows))
        conn.executemany("INSERT INTO meta VALUES (?, ?)", list(meta_rows.items()))
        conn.executemany(
            "INSERT INTO decl VALUES (?, ?, ?, ?, ?)",
            ((i, d["name"], d["kind"], d["module"], _snippet(d.get("doc") or ""))
             for i, d in enumerate(rows, start=1)),
        )
        conn.executemany(
            "INSERT INTO decl_fts(rowid, search_name, search_doc, search_sig, search_ref) VALUES (?, ?, ?, ?, ?)",
            ((i, index_text(d["name"]), _search_doc(d.get("doc") or "", d["module"]),
              _search_sig(d.get("signature") or ""),
              indexed_ref(d.get("ref_doc") or "", token_cap=ref_token_cap, pad=ref_pad))
             for i, d in enumerate(rows, start=1)),
        )
        conn.commit()
    finally:
        conn.close()
    os.replace(tmp, path)
    return len(rows)


def search(query: str, *, k: int = DEFAULT_K, index_path: str | None = None,
           use_signature: bool = True, use_naming: bool = True,
           sig_weight: float | None = None, ref_weight: float | None = None,
           use_ref: bool = True) -> list[dict[str, Any]]:
    """Ranked hits. ``score`` is ``-bm25`` so larger is better. Empty if nothing matches.

    ``use_signature=False`` and ``use_naming=False`` is the previous index behaviour
    (name weight 5, docstring weight 1, no statement column, no naming-guide expansion).
    """
    tokens = query_tokens(query, use_naming=use_naming)
    if not tokens or k < 1:
        return []
    path = _resolve_path(index_path)
    if not os.path.isfile(path):
        return []
    sig_w = (SIG_WEIGHT if sig_weight is None else sig_weight) if use_signature else 0.0
    ref_w = REF_WEIGHT if ref_weight is None else ref_weight
    # A zero weight turns the column off, including the MATCH, so borrowed tokens
    # cannot retrieve a row or change the other columns' ranking.
    if not use_ref or ref_w <= 0:
        use_ref = False
        ref_w = 0.0
    columns = ["search_name", "search_doc"]
    if use_signature:
        columns.append("search_sig")
    if use_ref:
        columns.append("search_ref")
    # An unrestricted MATCH is what the weight sweep measured. A disabled column
    # is left out of the query as well as given weight 0, so its tokens cannot
    # retrieve a row on their own.
    if len(columns) == 4:
        match = " OR ".join('"' + tok + '"' for tok in tokens)
    else:
        match = " OR ".join(
            "(" + " OR ".join(f'{col} : "{tok}"' for col in columns) + ")"
            for tok in tokens
        )
    weights = (NAME_WEIGHT, DOC_WEIGHT, sig_w, ref_w)
    conn = sqlite3.connect(path)
    try:
        conn.execute("PRAGMA query_only = ON")
        try:
            found = conn.execute(
                "SELECT d.name, d.kind, d.module, d.doc, bm25(decl_fts, ?, ?, ?, ?) AS score "
                "FROM decl_fts JOIN decl d ON d.id = decl_fts.rowid "
                "WHERE decl_fts MATCH ? ORDER BY score, d.name LIMIT ?",
                (*weights, match, k),
            ).fetchall()
        except sqlite3.OperationalError:
            return []
    finally:
        conn.close()
    out = []
    for rank, (name, kind, module, doc, score) in enumerate(found, start=1):
        out.append({
            "rank": rank,
            "name": name,
            "kind": kind,
            "module": module,
            "doc": doc,
            "score": round(-float(score), 6),
        })
    return out


def concepts_from_extraction(ex: dict[str, Any]) -> list[dict[str, str]]:
    """Undefined terms, in extraction order. These are the placeholder phrases."""
    out = []
    seen: set[str] = set()
    for term in ex.get("undefined_terms") or []:
        text = (term.get("term") or "").strip()
        key = text.lower()
        if not text or key in seen:
            continue
        seen.add(key)
        out.append({"concept": text, "kind": term.get("kind") or "predicate"})
    return out


def _empty(status: str, reason: str, meta: dict[str, str] | None, k: int) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "status": status,
        "status_reason": reason,
        "mathlib": pin_view(meta),
        "method": "bm25",
        "name_weight": NAME_WEIGHT,
        "doc_weight": DOC_WEIGHT,
        "k": k,
        "concept_k": CONCEPT_K,
        "query_tokens": [],
        "ranked": [],
        "by_concept": [],
    }


def lookup_claim(claim: str, concepts: list[dict[str, str]] | None = None, *, k: int = DEFAULT_K,
                 index_path: str | None = None, enabled: bool = True,
                 use_signature: bool = True, use_naming: bool = True,
                 use_ref: bool = True) -> dict[str, Any]:
    """Ranked candidates for a claim, plus a short list per unresolved concept."""
    if k < 1 or k > MAX_K:
        raise ValueError(f"mathlib k must be between 1 and {MAX_K}")
    concepts = concepts or []
    if not enabled:
        return _empty("off", "Mathlib lookup was turned off.", None, k)
    path = _resolve_path(index_path)
    meta = read_meta(path)
    if meta is None:
        return _empty(
            "index-missing",
            "No Mathlib declaration index was found. Unresolved terms stay placeholder axioms.",
            None, k)
    ranked = search(claim, k=k, index_path=path, use_signature=use_signature,
                    use_naming=use_naming, use_ref=use_ref)
    by_concept = []
    for concept in concepts:
        hits = search(concept["concept"], k=CONCEPT_K, index_path=path,
                      use_signature=use_signature, use_naming=use_naming, use_ref=use_ref)
        by_concept.append({"concept": concept["concept"], "kind": concept["kind"], "ranked": hits})
    return {
        "schema": SCHEMA,
        "status": "unverified",
        "status_reason": _UNVERIFIED,
        "mathlib": pin_view(meta),
        "method": "bm25",
        "name_weight": NAME_WEIGHT,
        "doc_weight": DOC_WEIGHT,
        "signature_weight": SIG_WEIGHT if use_signature else 0.0,
        "ref_weight": REF_WEIGHT if use_ref else 0.0,
        "naming": use_naming,
        "k": k,
        "concept_k": CONCEPT_K,
        "query_tokens": query_tokens(claim, use_naming=use_naming),
        "ranked": ranked,
        "by_concept": by_concept,
    }
