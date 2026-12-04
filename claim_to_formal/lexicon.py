"""Lexicon loading/merging. A lexicon maps prose phrases to existing Lean constants."""
from __future__ import annotations

import json
import os
from typing import Any

_DEFAULT = os.path.join(os.path.dirname(__file__), "lexicon.json")


def load(extra_path: str | None = None) -> dict[str, Any]:
    with open(_DEFAULT, encoding="utf-8") as fh:
        lex = json.load(fh)
    if extra_path:
        with open(extra_path, encoding="utf-8") as fh:
            extra = json.load(fh)
        lex = merge(lex, extra)
    return lex


def merge(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    out = json.loads(json.dumps(base))
    for key, val in extra.items():
        if key.startswith("_"):
            continue
        if isinstance(val, dict) and isinstance(out.get(key), dict):
            out[key].update(val)
        elif isinstance(val, list) and isinstance(out.get(key), list):
            out[key] = out[key] + val
        else:
            out[key] = val
    return out


def sort_key(entry: dict[str, Any]) -> str:
    return entry.get("key") or entry["lean"]
