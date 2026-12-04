"""Deterministic Lean names for placeholders. Shared by the stub generator and the prose-side dependency set,
so both sides agree on what a placeholder is called."""
from __future__ import annotations

import re
from typing import Any, Iterator

RESERVED = {"fun", "at", "by", "do", "from", "have", "show", "then", "else", "if", "let", "match", "with", "where", "end",
            "open", "in", "theorem", "def", "lemma", "type", "sort", "prop", "Type", "Prop", "Sort", "universe", "instance",
            "class", "structure", "inductive", "import", "namespace", "section", "variable", "axiom", "opaque", "example",
            "abbrev", "deriving", "local", "private", "protected", "mutual", "forall", "exists", "this", "true", "false",
            "True", "False", "not", "and", "or", "iff", "of", "to", "is", "set", "calc", "unless", "for", "break", "return", "try", "catch"}


def _parts(phrase: str) -> list[str]:
    return [p for p in re.split(r"[^A-Za-z0-9]+", phrase) if p]


def upper_camel(phrase: str) -> str:
    out = "".join(p if (p.isupper() and len(p) > 1) else p[0].upper() + p[1:] for p in _parts(phrase))
    return _safe(out or "X")


def lower_camel(phrase: str) -> str:
    ps = _parts(phrase)
    if not ps:
        return "x"
    first = ps[0] if not (ps[0].isupper() and len(ps[0]) > 1) else ps[0].lower()
    first = first[0].lower() + first[1:]
    out = first + "".join(p if (p.isupper() and len(p) > 1) else p[0].upper() + p[1:] for p in ps[1:])
    return _safe(out)


def _safe(name: str) -> str:
    if name[0].isdigit():
        name = "n" + name
    return name + "_" if name in RESERVED else name


def iter_formulas(extraction: dict[str, Any]) -> Iterator[dict[str, Any]]:
    for a in extraction["assertions"]:
        if a["status"] != "formalized":
            continue
        for h in a["hypotheses"]:
            yield h
        yield a["conclusion"]


def iter_nodes(f: Any) -> Iterator[dict[str, Any]]:
    if isinstance(f, dict):
        if "op" in f:
            yield f
        for v in f.values():
            yield from iter_nodes(v)
    elif isinstance(f, list):
        for v in f:
            yield from iter_nodes(v)


def assign(extraction: dict[str, Any]) -> dict[tuple, str]:
    """Return {('sort', phrase): name, ('const', phrase): name, ('pred', phrase, arity): name}."""
    taken: set[str] = set()
    out: dict[tuple, str] = {}

    def give(key: tuple, base: str) -> None:
        name = base
        n = 2
        while name in taken:
            name = f"{base}_{n}"
            n += 1
        taken.add(name)
        out[key] = name

    for s in extraction["sorts"]:
        if not s["resolved"]:
            give(("sort", s["phrase"]), upper_camel(s["phrase"]))
    for phrase in extraction["constants"]:
        give(("const", phrase), lower_camel(phrase))
    for f in iter_formulas(extraction):
        for n in iter_nodes(f):
            if n["op"] == "atom" and n["resolved"] is None:
                key = ("pred", n["pred"], len(n["args"]))
                if key not in out:
                    give(key, lower_camel(n["pred"]))
    return out
