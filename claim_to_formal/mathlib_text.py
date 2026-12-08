"""Token text shared by the Mathlib index builder and the lookup.

CamelCase and snake_case are split before indexing so a docstring token and a
declaration-name component land in the same bucket. Accents are stripped so
"Fréchet" and "frechet" meet. The stemmer is SQLite FTS5's Porter tokenizer,
applied later; this module does not stem.
"""
from __future__ import annotations

import re
import unicodedata

# A priori English function words plus the FTS5 operators. Not fitted to any
# benchmark query. Single-character tokens are dropped by the caller.
STOPWORDS = frozenset({
    "a", "an", "the", "of", "to", "and", "or", "not", "near", "in", "on", "for",
    "with", "by", "is", "are", "was", "were", "be", "been", "being", "as", "at",
    "from", "into", "over", "under", "than", "then", "if", "when", "whenever",
    "that", "this", "these", "those", "it", "its", "their", "there", "no", "nor",
    "but", "so", "such", "also", "only", "both", "each", "every", "any", "all",
    "some", "via", "per", "within", "across", "between", "through", "without",
    "using", "onto", "upon", "about", "above", "below", "up", "down", "out", "off",
    "do", "does", "did", "done", "having", "have", "has", "had", "can", "may",
    "might", "must", "shall", "should", "will", "would", "could", "we", "our",
    "you", "your", "they", "them", "his", "her", "she", "he", "who", "whom",
    "which", "what", "where", "while", "whereas", "because", "given", "let",
    "suppose", "assume", "exactly", "just", "more", "most", "other", "another",
    "same", "its",
})

_CAMEL_BOUNDARY = re.compile(r"([a-z0-9])([A-Z])")
_ACRONYM_BOUNDARY = re.compile(r"([A-Z]+)([A-Z][a-z])")
_NON_ALNUM = re.compile(r"[^A-Za-z0-9]+")

# Cap how many distinct query tokens are sent to FTS. Long enough for a
# paragraph, short enough that a pasted page cannot build a giant OR query.
QUERY_TOKEN_LIMIT = 64


def fold_accents(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in folded if not unicodedata.combining(ch))


def index_tokens(text: str) -> list[str]:
    """Lowercase tokens after accent folding and camelCase / separator splits."""
    text = fold_accents(text)
    text = _CAMEL_BOUNDARY.sub(r"\1 \2", text)
    text = _ACRONYM_BOUNDARY.sub(r"\1 \2", text)
    text = text.lower()
    return [tok for tok in _NON_ALNUM.split(text) if tok]


def index_text(text: str) -> str:
    return " ".join(index_tokens(text))


def query_tokens(text: str, limit: int = QUERY_TOKEN_LIMIT, *, use_naming: bool = True) -> list[str]:
    """Distinct content tokens in first-seen order, for an FTS OR query.

    Naming-guide phrases are matched on the token stream before stopwords are
    removed, and their Lean atoms are kept. ``use_naming=False`` is the
    pre-table query, for comparison.
    """
    raw = index_tokens(text)
    extra: list[str] = []
    if use_naming:
        from .naming import expansions_for
        extra = expansions_for(raw)
    out: list[str] = []
    seen: set[str] = set()
    for tok in raw:
        if len(tok) < 2 or tok in STOPWORDS or tok in seen:
            continue
        seen.add(tok)
        out.append(tok)
    for tok in extra:
        if len(tok) < 2 or tok in STOPWORDS or tok in seen:
            continue
        seen.add(tok)
        out.append(tok)
    return out[:limit]
