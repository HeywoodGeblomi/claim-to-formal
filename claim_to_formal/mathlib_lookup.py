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


def build_index(decls: list[dict[str, str]], path: str, meta: dict[str, str]) -> int:
    """Write a fresh index. Returns the number of distinct declaration names."""
    best: dict[str, dict[str, str]] = {}
    for decl in decls:
        name = decl["name"]
        prev = best.get(name)
        if prev is None:
            best[name] = decl
            continue
        new_doc = len(decl.get("doc") or "")
        old_doc = len(prev.get("doc") or "")
        if new_doc > old_doc or (new_doc == old_doc and decl["module"] < prev["module"]):
            best[name] = decl
    rows = [best[name] for name in sorted(best)]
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
            "search_name, search_doc, content='', tokenize='porter unicode61')"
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
            "INSERT INTO decl_fts(rowid, search_name, search_doc) VALUES (?, ?, ?)",
            ((i, index_text(d["name"]), _search_doc(d.get("doc") or "", d["module"]))
             for i, d in enumerate(rows, start=1)),
        )
        conn.commit()
    finally:
        conn.close()
    os.replace(tmp, path)
    return len(rows)


def search(query: str, *, k: int = DEFAULT_K, index_path: str | None = None) -> list[dict[str, Any]]:
    """Ranked hits. ``score`` is ``-bm25`` so larger is better. Empty if nothing matches."""
    tokens = query_tokens(query)
    if not tokens or k < 1:
        return []
    path = _resolve_path(index_path)
    if not os.path.isfile(path):
        return []
    match = " OR ".join('"' + tok + '"' for tok in tokens)
    conn = sqlite3.connect(path)
    try:
        conn.execute("PRAGMA query_only = ON")
        try:
            found = conn.execute(
                "SELECT d.name, d.kind, d.module, d.doc, bm25(decl_fts, ?, ?) AS score "
                "FROM decl_fts JOIN decl d ON d.id = decl_fts.rowid "
                "WHERE decl_fts MATCH ? ORDER BY score, d.name LIMIT ?",
                (NAME_WEIGHT, DOC_WEIGHT, match, k),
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
                 index_path: str | None = None, enabled: bool = True) -> dict[str, Any]:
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
    ranked = search(claim, k=k, index_path=path)
    by_concept = []
    for concept in concepts:
        hits = search(concept["concept"], k=CONCEPT_K, index_path=path)
        by_concept.append({"concept": concept["concept"], "kind": concept["kind"], "ranked": hits})
    return {
        "schema": SCHEMA,
        "status": "unverified",
        "status_reason": _UNVERIFIED,
        "mathlib": pin_view(meta),
        "method": "bm25",
        "name_weight": NAME_WEIGHT,
        "doc_weight": DOC_WEIGHT,
        "k": k,
        "concept_k": CONCEPT_K,
        "query_tokens": query_tokens(claim),
        "ranked": ranked,
        "by_concept": by_concept,
    }
