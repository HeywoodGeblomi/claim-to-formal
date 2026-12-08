"""Abbreviations taken from Mathlib's naming guide.

Source (one commit for every entry; the file is unchanged between the commit
that last edited it and this pin):

https://github.com/leanprover-community/mathlib-landing/blob/a5e3090b50b79cd15ab8074d93b65fdae25f2ec1/community/templates/contribute/naming.md

Pin: ``a5e3090b50b79cd15ab8074d93b65fdae25f2ec1`` (mathlib-landing ``main``,
2026-12-02). The naming page itself was last edited in ``37d0a511204d2f96eb88784d1e4e33acfd145cf2``
(2026-11-09); the bytes at the pin match that revision.

The guide's "Names of symbols" tables and the notes under them are the only
source. An English phrase is expanded only when those notes or a row say which
Lean name atom to use. In particular the guide does not define ``cmp`` as
comparison, ``dite`` as dependent if-then-else, ``Comm`` as commutative, or
``Hom`` as morphism, so none of those pairs is in this table.

Expansion is query-side. The phrase is matched on the token stream before
stopwords are removed, and the Lean atom is added to the query. A hit on that
atom in a declaration name is then a name-column match (weight 5), not only a
docstring match. Index-side expansion would copy every synonym onto every
declaration and would not see a phrase whose words are stopwords.
"""
from __future__ import annotations

SOURCE_URL = (
    "https://github.com/leanprover-community/mathlib-landing/blob/"
    "a5e3090b50b79cd15ab8074d93b65fdae25f2ec1/community/templates/contribute/naming.md"
)
SOURCE_COMMIT = "a5e3090b50b79cd15ab8074d93b65fdae25f2ec1"
SOURCE_FILE_COMMIT = "37d0a511204d2f96eb88784d1e4e33acfd145cf2"

# Symbol dictionary, "Names of symbols". ``lean`` is the name atom the guide
# prescribes. ``english`` is set only when the guide itself gives those words.
SYMBOLS: tuple[dict[str, str], ...] = (
    {"symbol": "∨", "lean": "or", "section": "Logic"},
    {"symbol": "∧", "lean": "and", "section": "Logic"},
    {"symbol": "→", "lean": "of / imp", "section": "Logic"},
    {"symbol": "↔", "lean": "iff", "section": "Logic"},
    {"symbol": "¬", "lean": "not", "section": "Logic"},
    {"symbol": "∃", "lean": "exists / bex", "section": "Logic"},
    {"symbol": "∀", "lean": "all / forall / ball", "section": "Logic"},
    {"symbol": "=", "lean": "eq", "section": "Logic"},
    {"symbol": "≠", "lean": "ne", "section": "Logic"},
    {"symbol": "∘", "lean": "comp", "section": "Logic"},
    {"symbol": "∈", "lean": "mem", "section": "Set"},
    {"symbol": "∉", "lean": "notMem", "section": "Set"},
    {"symbol": "∪", "lean": "union", "section": "Set"},
    {"symbol": "∩", "lean": "inter", "section": "Set"},
    {"symbol": "⋃", "lean": "iUnion / biUnion", "section": "Set"},
    {"symbol": "⋂", "lean": "iInter / biInter", "section": "Set"},
    {"symbol": "⋃₀", "lean": "sUnion", "section": "Set"},
    {"symbol": "⋂₀", "lean": "sInter", "section": "Set"},
    {"symbol": "\\", "lean": "sdiff", "section": "Set"},
    {"symbol": "ᶜ", "lean": "compl", "section": "Set"},
    {"symbol": "{x | p x}", "lean": "setOf", "section": "Set"},
    {"symbol": "{x}", "lean": "singleton", "section": "Set"},
    {"symbol": "{x, y}", "lean": "pair", "section": "Set"},
    {"symbol": "0", "lean": "zero", "section": "Algebra"},
    {"symbol": "+", "lean": "add", "section": "Algebra"},
    {"symbol": "-", "lean": "neg / sub", "section": "Algebra"},
    {"symbol": "1", "lean": "one", "section": "Algebra"},
    {"symbol": "*", "lean": "mul", "section": "Algebra"},
    {"symbol": "^", "lean": "pow", "section": "Algebra"},
    {"symbol": "/", "lean": "div", "section": "Algebra"},
    {"symbol": "•", "lean": "smul", "section": "Algebra"},
    {"symbol": "⁻¹", "lean": "inv", "section": "Algebra"},
    {"symbol": "⅟", "lean": "invOf", "section": "Algebra"},
    {"symbol": "∣", "lean": "dvd", "section": "Algebra"},
    {"symbol": "∑", "lean": "sum", "section": "Algebra"},
    {"symbol": "∏", "lean": "prod", "section": "Algebra"},
    {"symbol": "<", "lean": "lt / gt", "section": "Lattices"},
    {"symbol": "≤", "lean": "le / ge", "section": "Lattices"},
    {"symbol": "⊔", "lean": "sup", "section": "Lattices"},
    {"symbol": "⊓", "lean": "inf", "section": "Lattices"},
    {"symbol": "⨆", "lean": "iSup / biSup / ciSup", "section": "Lattices"},
    {"symbol": "⨅", "lean": "iInf / biInf / ciInf", "section": "Lattices"},
    {"symbol": "⊥", "lean": "bot", "section": "Lattices"},
    {"symbol": "⊤", "lean": "top", "section": "Lattices"},
)

# (phrase tokens, lean atoms added to the query, where the guide says so).
# Longer phrases are matched first.
EXPANSIONS: tuple[tuple[tuple[str, ...], tuple[str, ...], str], ...] = (
    (
        ("bounded", "exists"),
        ("bex",),
        "Logic table, ∃: `bex` stands for \"bounded exists\"",
    ),
    (
        ("bounded", "forall"),
        ("ball",),
        "Logic table, ∀: `ball` stands for \"bounded forall\"",
    ),
    (
        ("injective",),
        ("inj",),
        "Axiomatic descriptions: `inj` (injective)",
    ),
    (
        ("multiplication",),
        ("mul",),
        "Algebra table: `*` is named `mul`; the mul_left_cancel example glosses it as multiplication",
    ),
    (
        ("product",),
        ("prod",),
        "Algebra table: `∏` (`\\prod`) is named `prod`",
    ),
)


def expansions_for(tokens: list[str]) -> list[str]:
    """Lean atoms for naming-guide phrases in `tokens` (stopwords still present).

    The last token of a phrase also matches a simple plural (``product`` /
    ``products``). That is the only inflection. Phrases are not stemmed.
    """
    found: list[str] = []
    seen: set[str] = set()
    n = len(tokens)
    phrases = sorted(EXPANSIONS, key=lambda row: len(row[0]), reverse=True)
    for phrase, lean, _cite in phrases:
        width = len(phrase)
        for i in range(n - width + 1):
            window = tokens[i:i + width]
            if _phrase_match(window, phrase):
                for atom in lean:
                    if atom not in seen:
                        seen.add(atom)
                        found.append(atom)
                break
    return found


def _phrase_match(window: list[str], phrase: tuple[str, ...]) -> bool:
    if len(window) != len(phrase):
        return False
    for got, want in zip(window, phrase):
        if got == want or (got == want + "s"):
            continue
        return False
    return True
