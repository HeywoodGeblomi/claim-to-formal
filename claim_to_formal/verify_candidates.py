"""Mark a Mathlib candidate verified only when Lean resolves its name.

Gated by ``C2F_TEST_LEAN=1``. Without that flag, or when ``lean`` / Mathlib
v4.35.0 cannot be run, every candidate stays ``unverified``. A name is
``verified`` only if ``#check <name>`` succeeds after ``import Mathlib`` on
Lean 4.35.0. Resolving a name is not a claim that the declaration states the
prose.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from typing import Any

from . import lean_runner

PIN_TOOLCHAIN = "4.35.0"
_UNKNOWN_MODULE = re.compile(r"unknown module|unknown identifier|unknown constant", re.I)
# Lean 4.35 prints `error(lean.unknownIdentifier):`, not only `error:`.
_ERROR_AT = re.compile(r"Check\.lean:(\d+):\d+: error\b")


def enabled() -> bool:
    return os.environ.get("C2F_TEST_LEAN") == "1"


def annotate(candidates: dict[str, Any], *, lean: str | None = None, lake_project: str | None = None,
             lean_path: str | None = None) -> dict[str, Any]:
    """Return candidates with a per-hit ``resolution`` of ``verified`` or ``unverified``."""
    if not candidates or candidates.get("status") in ("off", "index-missing"):
        return candidates
    out = dict(candidates)
    if not enabled():
        out["resolution_check"] = "not-run"
        out["resolution_reason"] = "C2F_TEST_LEAN is not 1; candidates stay unverified"
        return _stamp(out, verified=set())
    exe = lean_runner.find_lean(lean)
    if exe is None:
        out["resolution_check"] = "not-run"
        out["resolution_reason"] = "C2F_TEST_LEAN=1 but no lean executable (set C2F_LEAN or PATH)"
        return _stamp(out, verified=set())
    version = _lean_version(exe)
    if version is None or PIN_TOOLCHAIN not in version:
        out["resolution_check"] = "not-run"
        out["resolution_reason"] = f"need Lean {PIN_TOOLCHAIN} for the pinned Mathlib; got {version or 'unknown'}"
        return _stamp(out, verified=set())
    names = _collect_names(out)
    if not names:
        out["resolution_check"] = "elaborated"
        out["resolution_reason"] = "no candidate names to check"
        return _stamp(out, verified=set())
    ok, reason = _check_names(names, exe, lake_project=lake_project or os.environ.get("C2F_LAKE_PROJECT"),
                              lean_path=lean_path or os.environ.get("C2F_LEAN_PATH"))
    out["resolution_check"] = "elaborated" if reason is None else "failed"
    out["resolution_reason"] = reason or f"#check against import Mathlib on {version}"
    return _stamp(out, verified=ok)


def _stamp(candidates: dict[str, Any], *, verified: set[str]) -> dict[str, Any]:
    def mark(hit: dict[str, Any]) -> dict[str, Any]:
        row = dict(hit)
        row["resolution"] = "verified" if hit.get("name") in verified else "unverified"
        return row

    out = dict(candidates)
    out["ranked"] = [mark(h) for h in candidates.get("ranked") or []]
    by_c = []
    for concept in candidates.get("by_concept") or []:
        item = dict(concept)
        item["ranked"] = [mark(h) for h in concept.get("ranked") or []]
        by_c.append(item)
    out["by_concept"] = by_c
    return out


def _collect_names(candidates: dict[str, Any]) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()
    for hit in candidates.get("ranked") or []:
        name = hit.get("name")
        if name and name not in seen:
            seen.add(name)
            names.append(name)
    for concept in candidates.get("by_concept") or []:
        for hit in concept.get("ranked") or []:
            name = hit.get("name")
            if name and name not in seen:
                seen.add(name)
                names.append(name)
    return names


def _lean_version(exe: str) -> str | None:
    try:
        proc = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return (proc.stdout or proc.stderr or "").strip() or None


def _check_names(names: list[str], exe: str, *, lake_project: str | None, lean_path: str | None) -> tuple[set[str], str | None]:
    """Return the names ``#check`` accepted, and a reason if the run itself failed."""
    lines = ["import Mathlib", ""]
    line_of: dict[int, str] = {}
    for name in names:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_'.]*", name):
            continue
        line_of[len(lines) + 1] = name
        lines.append(f"#check {name}")
    if not line_of:
        return set(), None
    env = dict(os.environ)
    if lean_path:
        env["LEAN_PATH"] = lean_path
    with tempfile.TemporaryDirectory(prefix="c2f_check_") as tmp:
        path = os.path.join(tmp, "Check.lean")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        if lake_project:
            lake = shutil.which("lake") or os.path.join(os.path.dirname(exe), "lake")
            argv, cwd = [lake, "env", exe, path], lake_project
        else:
            argv, cwd = [exe, path], tmp
        try:
            proc = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True, timeout=900)
        except subprocess.TimeoutExpired:
            return set(), "lean #check timed out after 900s"
        except OSError as exc:
            return set(), str(exc)
    log = proc.stdout + proc.stderr
    if re.search(r"unknown module", log, re.I):
        return set(), "import Mathlib failed (Mathlib v4.35.0 is not on LEAN_PATH or C2F_LAKE_PROJECT). " + _first_error(log)
    failed = _failed_lines(log)
    if proc.returncode != 0 and not failed and re.search(r"\berror\b", log):
        return set(), _first_error(log)
    ok = {name for line, name in line_of.items() if line not in failed}
    return ok, None


def _failed_lines(log: str) -> set[int]:
    return {int(match.group(1)) for match in _ERROR_AT.finditer(log)}


def _first_error(log: str) -> str:
    for line in log.splitlines():
        if re.search(r"\berror\b", line):
            return line.strip()[:300]
    return log.strip()[:300]
