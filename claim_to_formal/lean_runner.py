"""Run Lean on a generated stub. Optional: everything else works without Lean."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from typing import Any

BEGIN, END = "C2F-DEPS-JSON-BEGIN", "C2F-DEPS-JSON-END"
DEPSETS = os.path.join(os.path.dirname(__file__), "lean", "DepSets.lean")
MSG = re.compile(r"^(?P<file>[^:\n]+):(?P<line>\d+):(?P<col>\d+): (?P<sev>error|warning|info)(?P<rest>.*)$", re.M)


def find_lean(lean: str | None = None) -> str | None:
    return lean or os.environ.get("C2F_LEAN") or shutil.which("lean")


def run(stub_text: str, theorem_names: list[str], prose_consts: list[str], *, lean: str | None = None,
        lake_project: str | None = None, lean_path: str | None = None, timeout: int = 900) -> dict[str, Any]:
    """Elaborate the stub with the dependency-set command appended; return status + parsed dependency sets."""
    exe = find_lean(lean)
    if exe is None:
        return {"status": "not-run", "reason": "no `lean` executable found (set C2F_LEAN or put lean on PATH)"}
    lake_project = lake_project or os.environ.get("C2F_LAKE_PROJECT")
    lean_path = lean_path or os.environ.get("C2F_LEAN_PATH")
    with open(DEPSETS, encoding="utf-8") as fh:
        deps_block = fh.read()
    cmd_line = "#c2f_deps [{}] [{}]\n".format(", ".join(theorem_names), ", ".join(json.dumps(c) for c in prose_consts))
    driver = stub_text.rstrip("\n") + "\n\n" + deps_block + "\n" + cmd_line
    env = dict(os.environ)
    if lean_path:
        env["LEAN_PATH"] = lean_path
    with tempfile.TemporaryDirectory(prefix="c2f_") as tmp:
        path = os.path.join(tmp, "Claim.lean")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(driver)
        if lake_project:
            lake = shutil.which("lake") or os.path.join(os.path.dirname(exe), "lake")
            argv, cwd = [lake, "env", exe, path], lake_project
        else:
            argv, cwd = [exe, path], tmp
        try:
            proc = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return {"status": "error", "reason": f"lean timed out after {timeout}s"}
        except OSError as exc:
            return {"status": "error", "reason": str(exc)}
    out = proc.stdout + proc.stderr
    version = None
    try:
        v = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=30)
        version = v.stdout.strip()
    except Exception:
        pass
    deps = None
    if BEGIN in out and END in out:
        blob = out.split(BEGIN, 1)[1].split(END, 1)[0].strip()
        try:
            deps = json.loads(blob)
        except json.JSONDecodeError:
            deps = None
        out_clean = out.split(BEGIN, 1)[0].rstrip() + "\n"
    else:
        out_clean = out
    msgs = [m.groupdict() for m in MSG.finditer(out_clean)]
    stub_lines = stub_text.count("\n") + 1
    # only messages from the stub region count for the compile verdict
    stub_msgs = [m for m in msgs if int(m["line"]) <= stub_lines]
    errors = [m for m in stub_msgs if m["sev"] == "error"]
    sorry_warn = [m for m in stub_msgs if m["sev"] == "warning" and "sorry" in m["rest"]]
    other_warn = [m for m in stub_msgs if m["sev"] == "warning" and "sorry" not in m["rest"]]
    log = re.sub(r"^[^:\n]*Claim\.lean", "Claim.lean", out_clean, flags=re.M)
    status = "elaborated" if not errors and deps is not None else "failed"
    return {"status": status, "returncode": proc.returncode, "lean_version": version, "errors": len(errors),
            "sorry_warnings": len(sorry_warn), "other_warnings": len(other_warn), "log": log.strip() + "\n",
            "deps": deps, "lake_project": bool(lake_project)}
