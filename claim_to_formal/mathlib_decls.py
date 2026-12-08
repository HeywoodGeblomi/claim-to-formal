"""Parse public declaration names out of Mathlib Lean sources.

This follows Lean 4.35's scope rules closely enough to recover fully qualified
names without elaborating:

* `namespace A.B` pushes one scope per component (`Lean.Elab.Command.addScopes`).
* `end A.B` pops that many scopes when the headers match.
* A declaration name is `currentNamespace ++ shortName`, unless it starts with
  `_root_.` (`Lean.Elab.mkDeclName`).
* In a `module` file, a declaration is exported only inside a `public` section
  or when marked `public`, and never when marked `private`
  (`Visibility.isInferredPublic`).

Elaborator-generated names are not recovered: `to_additive` siblings, unnamed
instances, automatic structure `mk`, and notation macros. `local` declarations
are skipped (they are section-local). Nested comments and strings are blanked
before commands are recognised, so a `theorem` mentioned in a docstring is not
indexed.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass

_MODIFIER = re.compile(
    r"(private|protected|public|noncomputable|unsafe|partial|scoped|meta|nonrec|local)\b\s*"
)
_KEYWORD = re.compile(
    r"(theorem|lemma|def|abbrev|axiom|opaque|structure|class|inductive|instance|alias|"
    r"namespace|section|end|mutual|module|example)\b\s*(.*)$",
    re.S,
)
# Lean names include non-ASCII letters (`Sheaf.Γ`). Stopping at `Γ` would record
# that declaration as `Sheaf` and overwrite the real `abbrev Sheaf`.
_NAME = r"(?:[^\W\d_]|_)(?:[^\W\d_]|[0-9_]|')*"
_IDENT = re.compile(rf"(?:_root_\.)?(?:{_NAME}\.)*{_NAME}")
_DOTTED = re.compile(rf"{_NAME}(?:\.{_NAME})*")
_FIELD = re.compile(
    r"^(?P<indent>[ \t]+)(?P<mods>(?:protected[ \t]+|private[ \t]+|public[ \t]+)*)"
    r"\[?(?P<name>[A-Za-z_][A-Za-z0-9_']*)[ \t]*(?::|\(|\{|\[)"
)
_CUSTOM_CTOR = re.compile(r"^[ \t]+(?P<name>[A-Za-z_][A-Za-z0-9_']*)[ \t]*::")
_CTOR = re.compile(r"^[ \t]*\|[ \t]*(?P<name>[A-Za-z_][A-Za-z0-9_']*)\b")
_CTORS = re.compile(r"\|[ \t]*([A-Za-z_][A-Za-z0-9_']*)\b")

# Words that look like `name :` inside a structure default or a tactic script.
_NOT_A_FIELD = frozenset({
    "where", "extends", "deriving", "by", "if", "then", "else", "match", "with",
    "fun", "let", "have", "show", "intro", "intros", "exact", "apply", "simp",
    "rw", "cases", "obtain", "refine", "calc", "constructor", "ext", "use",
    "induction", "rename", "revert", "clear", "sorry", "trivial", "rfl",
    "assumption", "simp_rw", "simpa", "change", "conv", "all_goals", "any_goals",
    "focus", "swap", "skip", "done", "fail", "guard", "native_decide", "decide",
    "norm_num", "ring", "linarith", "omega", "aesop", "grind", "unfold", "delta",
    "dsimp", "erw", "rwa", "convert", "congr", "funext", "ext1", "subst", "inj",
    "injections", "exfalso", "contradiction", "absurd", "left", "right", "existsi",
    "use_arg", "pick_goal", "on_goal", "swap_var", "rename_i", "expose_names",
    "unhygienic", "return", "do", "for", "unless", "break", "continue",
})

_DECL_KINDS = frozenset({
    "theorem", "lemma", "def", "abbrev", "axiom", "opaque",
    "structure", "class", "inductive", "instance", "alias",
})
_PARENT_KINDS = frozenset({"structure", "class", "inductive"})

DOC_LIMIT = 2000


@dataclass
class _Frame:
    kind: str  # "namespace" or "section"
    header: str
    public: bool


def module_name(repo_root: str, path: str) -> str:
    rel = os.path.relpath(path, repo_root)
    if rel.endswith(".lean"):
        rel = rel[:-5]
    return rel.replace(os.sep, ".")


def _blank(src: str) -> tuple[str, dict[int, str]]:
    """Replace comments and strings with spaces. Newlines stay put.

    `docs` maps the 0-based line on which a `/-- ... -/` comment ends to its text.
    """
    chars = list(src)
    n = len(chars)
    docs: dict[int, str] = {}
    line = 0
    i = 0
    while i < n:
        c = chars[i]
        if c == "\n":
            line += 1
            i += 1
            continue
        if c == "-" and i + 1 < n and chars[i + 1] == "-":
            while i < n and chars[i] != "\n":
                chars[i] = " "
                i += 1
            continue
        if c == "/" and i + 1 < n and chars[i + 1] == "-":
            is_doc = i + 2 < n and chars[i + 2] == "-"
            if is_doc:
                j = src.find("-/", i + 3)
                j = n if j < 0 else j + 2
                end_line = line + src.count("\n", i, j)
                text = src[i + 3:j - 2].strip()
                if text:
                    docs[end_line] = re.sub(r"\s+", " ", text).strip()[:DOC_LIMIT]
                for k in range(i, j):
                    if chars[k] != "\n":
                        chars[k] = " "
                line = end_line
                i = j
                continue
            depth = 1
            chars[i] = " "
            chars[i + 1] = " "
            i += 2
            while i < n and depth:
                if chars[i] == "\n":
                    line += 1
                    i += 1
                    continue
                if chars[i] == "/" and i + 1 < n and chars[i + 1] == "-":
                    depth += 1
                    chars[i] = chars[i + 1] = " "
                    i += 2
                    continue
                if chars[i] == "-" and i + 1 < n and chars[i + 1] == "/":
                    depth -= 1
                    chars[i] = chars[i + 1] = " "
                    i += 2
                    continue
                chars[i] = " "
                i += 1
            continue
        if c == '"':
            chars[i] = " "
            i += 1
            while i < n:
                if chars[i] == "\\" and i + 1 < n:
                    chars[i] = " "
                    i += 1
                    if chars[i] == "\n":
                        line += 1
                    else:
                        chars[i] = " "
                    i += 1
                    continue
                if chars[i] == '"':
                    chars[i] = " "
                    i += 1
                    break
                if chars[i] == "\n":
                    line += 1
                else:
                    chars[i] = " "
                i += 1
            continue
        i += 1
    return "".join(chars), docs


def _strip_attrs(s: str) -> str:
    i = 0
    n = len(s)
    while True:
        while i < n and s[i].isspace():
            i += 1
        if not s.startswith("@[", i):
            break
        depth = 1
        i += 2
        while i < n and depth:
            if s[i] == "[":
                depth += 1
            elif s[i] == "]":
                depth -= 1
            i += 1
    return s[i:]


def _parse_header(content: str) -> tuple[set[str], str, str] | None:
    """Return (modifiers, keyword, rest) if `content` begins a command."""
    s = _strip_attrs(content).lstrip()
    if not s:
        return None
    mods: set[str] = set()
    while True:
        m = _MODIFIER.match(s)
        if not m:
            break
        mods.add(m.group(1))
        s = s[m.end():]
    m = _KEYWORD.match(s)
    if not m:
        return None
    return mods, m.group(1), m.group(2)


def _attr_only(content: str) -> bool:
    return content.lstrip().startswith("@[") and _strip_attrs(content).strip() == ""


def _classify(raw: str, *, prev_attr: bool, mutual_depth: int) -> tuple[set[str], str, str] | None:
    content = raw.lstrip()
    if not content:
        return None
    parsed = _parse_header(content)
    if not parsed:
        return None
    mods, kw, rest = parsed
    indent = len(raw) - len(content)
    if kw in ("namespace", "section", "end", "mutual", "module", "example"):
        return parsed if indent == 0 else None
    allowed = indent == 0 or prev_attr or (mutual_depth > 0 and 0 < indent <= 4)
    return parsed if allowed else None


def _dotted(rest: str) -> list[str]:
    rest = rest.strip()
    if not rest:
        return []
    m = _DOTTED.match(rest)
    if not m:
        return []
    return m.group(0).split(".")


def _skip_priority(s: str) -> str:
    s = s.lstrip()
    while s.startswith("(") and re.match(r"\(\s*priority\s*:=", s):
        depth = 0
        i = 0
        while i < len(s):
            if s[i] == "(":
                depth += 1
            elif s[i] == ")":
                depth -= 1
                if depth == 0:
                    i += 1
                    break
            i += 1
        s = s[i:].lstrip()
    return s


def _first_ident(text: str) -> str | None:
    m = _IDENT.search(text or "")
    return m.group(0) if m else None


def _binder_vars(text: str) -> dict[str, str]:
    """Map names introduced by a `variable` command to the head constant of their type.

    `(J : GrothendieckTopology C)` records ``J → GrothendieckTopology``. Instance
    binders in `[...]` have no name in the statement, so they are skipped.
    ``Type``, ``Sort`` and ``Prop`` are not definition names.
    """
    s = text.strip()
    if s.startswith("variable"):
        s = s[len("variable"):]
    out: dict[str, str] = {}
    i = 0
    n = len(s)
    while i < n:
        while i < n and s[i].isspace():
            i += 1
        if i >= n or s[i] not in "({[":
            if i < n:
                i += 1
            continue
        opener = s[i]
        closer = {"(": ")", "{": "}", "[": "]"}[opener]
        depth = 0
        k = i
        while k < n:
            if s[k] == opener:
                depth += 1
            elif s[k] == closer:
                depth -= 1
                if depth == 0:
                    k += 1
                    break
            k += 1
        inner = s[i + 1:k - 1]
        i = k
        if opener == "[":
            continue
        depth = 0
        colon = -1
        for p, ch in enumerate(inner):
            if ch in "({[":
                depth += 1
            elif ch in ")}]":
                depth = max(0, depth - 1)
            elif ch == ":" and depth == 0:
                nxt = inner[p + 1:p + 2]
                if nxt == "=":
                    continue
                colon = p
                break
        if colon < 0:
            continue
        head = _first_ident(inner[colon + 1:])
        if not head or head.split(".")[-1] in ("Type", "Sort", "Prop"):
            continue
        for nm in re.findall(rf"{_NAME}", inner[:colon]):
            out[nm] = head
    return out


def _variable_span(lines: list[str], start: int) -> tuple[str, int]:
    """The `variable` command plus indented continuation lines, and the next line index."""
    parts = [lines[start].strip()]
    base = len(lines[start]) - len(lines[start].lstrip())
    j = start + 1
    n = len(lines)
    while j < n:
        raw = lines[j]
        if not raw.strip():
            j += 1
            continue
        indent = len(raw) - len(raw.lstrip())
        if indent > base:
            parts.append(raw.strip())
            j += 1
            continue
        break
    return " ".join(parts), j


def _decl_name(rest: str) -> str | None:
    s = _skip_priority(rest)
    if not s or s[0] in ":[({«":
        return None
    m = _IDENT.match(s)
    if not m:
        return None
    return m.group(0)


def _alias_names(rest: str) -> list[str]:
    if ":=" not in rest:
        return []
    lhs = rest.split(":=", 1)[0].strip()
    if lhs.startswith("⟨"):
        end = lhs.find("⟩")
        inner = lhs[1:end if end >= 0 else None]
        names = []
        for part in inner.split(","):
            part = part.strip()
            if not part or part == "_":
                continue
            m = _IDENT.match(part)
            if m and m.group(0) == part:
                names.append(part)
        return names
    m = _IDENT.match(lhs)
    return [m.group(0)] if m else []


def _header_ctors(rest: str) -> list[str]:
    after = rest.split("where", 1)[1] if "where" in rest else rest
    if "|" not in after:
        return []
    return _CTORS.findall(after)


_SIG_LIMIT = 500


def _cut_header(text: str) -> str:
    """Drop the proof and the `where` field block. Binders' internal `:=` stay."""
    depth = 0
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c in "({[":
            depth += 1
        elif c in ")}]" and depth:
            depth -= 1
        elif depth == 0 and (text.startswith(":=", i) or text.startswith("where", i)):
            return text[:i]
        i += 1
    return text


def _skip_group(text: str, i: int) -> int:
    """Advance past the bracket group that starts at `i`, including nested groups."""
    close_for = {"(": ")", "{": "}", "[": "]"}
    if i >= len(text) or text[i] not in close_for:
        return i + 1
    stack = [close_for[text[i]]]
    i += 1
    n = len(text)
    while i < n and stack:
        c = text[i]
        if c in close_for:
            stack.append(close_for[c])
        elif c == stack[-1]:
            stack.pop()
        i += 1
    return i


def _strip_instance_groups(text: str) -> str:
    """Remove `[...]` typeclass arguments so repeated instances do not pile up."""
    out = []
    i = 0
    n = len(text)
    while i < n:
        if text[i] == "[":
            i = _skip_group(text, i)
            out.append(" ")
            continue
        out.append(text[i])
        i += 1
    return "".join(out)


def statement_text(after_name: str) -> str:
    """Type to the right of the declaration colon, without left-of-colon binders.

    Mathlib's style guide puts parameters and instance hypotheses to the left of
    the colon (contribute/style.md, "Hypotheses Left of Colon"). Those groups,
    and any remaining `[...]` instance arguments, are dropped. The text that
    stays is the statement. `extends` clauses on structures are kept: they name
    the parent, which is part of the declaration rather than a proof binder.
    """
    text = _cut_header(after_name)
    extends = ""
    marked = re.search(r"\bextends\b", text)
    if marked:
        extends = text[marked.end():].strip()
        text = text[:marked.start()]
    i = 0
    n = len(text)
    conclusion = ""
    while i < n:
        while i < n and text[i].isspace():
            i += 1
        if i >= n:
            break
        if text.startswith(".{", i):
            i = _skip_group(text, i + 1)
            continue
        if text[i] in "({[":
            i = _skip_group(text, i)
            continue
        if text[i] == ":":
            conclusion = text[i + 1:]
            break
        break
    body = _strip_instance_groups(conclusion + (" " + extends if extends else ""))
    body = re.sub(r"\s+", " ", body).strip()
    return body[:_SIG_LIMIT]


def _header_blob(lines: list[str], start: int, mutual_depth: int) -> str:
    """Declaration header only, stopping at `:=` or `where` so proofs are not copied."""
    nxt = _next_command(lines, start, mutual_depth)
    parts: list[str] = []
    depth = 0
    for j in range(start, nxt):
        line = lines[j].strip()
        if not line:
            continue
        kept: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            c = line[i]
            if c in "({[":
                depth += 1
                kept.append(c)
                i += 1
                continue
            if c in ")}]" and depth:
                depth -= 1
                kept.append(c)
                i += 1
                continue
            if depth == 0 and line.startswith(":=", i):
                parts.append("".join(kept))
                return " ".join(parts)
            if depth == 0 and line.startswith("where", i) and (i == 0 or not line[i - 1].isalnum()):
                parts.append("".join(kept))
                return " ".join(parts)
            kept.append(c)
            i += 1
        parts.append(line)
    return " ".join(parts)


def signature_of_command(lines: list[str], start: int, mutual_depth: int) -> tuple[str, str]:
    """Return ``(raw header after the name, statement with binders stripped)``.

    The raw header still contains the parameter list, so a later pass can see
    definition names that occur only as binder types (for example `Sheaf`).
    """
    blob = _cut_header(_header_blob(lines, start, mutual_depth))
    parsed = _parse_header(blob)
    if not parsed:
        return "", ""
    _mods, _kw, rest = parsed
    rest = _skip_priority(rest)
    name = _decl_name(rest) or ""
    if name and rest.startswith(name):
        rest = rest[len(name):]
    raw = re.sub(r"\s+", " ", rest).strip()[:800]
    return raw, statement_text(rest)


def _qualify(ns: str, name: str) -> str:
    if name.startswith("_root_."):
        return name[len("_root_."):]
    return f"{ns}.{name}" if ns else name


def _doc_before(lines: list[str], docs: dict[int, str], idx: int) -> str:
    j = idx - 1
    while j >= 0:
        raw = lines[j]
        if j in docs and not raw.strip():
            return docs[j]
        if not raw.strip():
            j -= 1
            continue
        content = raw.lstrip()
        indent = len(raw) - len(content)
        if content.startswith("@[") or (indent > 0 and _parse_header(content) is None):
            j -= 1
            continue
        break
    return ""


def _referenceable(mods: set[str], *, is_module: bool, in_public: bool) -> bool:
    if "private" in mods or "local" in mods:
        return False
    if "public" in mods:
        return True
    if not is_module:
        return True
    return in_public


def _current_ns(stack: list[_Frame]) -> str:
    return ".".join(fr.header for fr in stack if fr.kind == "namespace" and fr.header)


def _in_public(stack: list[_Frame], is_module: bool) -> bool:
    if stack:
        return stack[-1].public
    return not is_module


def _push(stack: list[_Frame], kind: str, parts: list[str], make_public: bool, is_module: bool) -> None:
    public = _in_public(stack, is_module) or make_public
    if kind == "section" and not parts:
        stack.append(_Frame("section", "", public))
        return
    for part in parts:
        stack.append(_Frame(kind, part, public))


def _pop_end(stack: list[_Frame], name: str | None) -> None:
    if not name:
        if stack and stack[-1].header == "":
            stack.pop()
        return
    parts = name.split(".")
    if len(stack) < len(parts):
        return
    headers = [stack[-1 - i].header for i in range(len(parts))]
    if headers == list(reversed(parts)):
        del stack[-len(parts):]


def _next_command(lines: list[str], start: int, mutual_depth: int) -> int:
    k = start + 1
    n = len(lines)
    while k < n:
        raw = lines[k]
        content = raw.lstrip()
        if not content:
            k += 1
            continue
        indent = len(raw) - len(content)
        if content.startswith("variable"):
            return k
        if indent == 0 and content.startswith("@["):
            return k
        if _classify(raw, prev_attr=False, mutual_depth=mutual_depth):
            return k
        k += 1
    return n


def parse_source(src: str, module: str) -> list[dict[str, str]]:
    """Public declarations in one Lean source string.

    Each item is ``{"name", "kind", "module", "doc", "signature"}``. ``doc`` is a
    single line, truncated, and may be empty. ``signature`` is the statement
    text (and, for a structure or class, its declared field names).
    """
    blanked, docs = _blank(src)
    lines = blanked.split("\n")
    stack: list[_Frame] = []
    decls: list[dict[str, str]] = []
    is_module = False
    mutual_depth = 0
    prev_attr = False
    # var_frames[0] is the file. Each later frame belongs to one scope on `stack`.
    var_frames: list[dict[str, str]] = [{}]
    i = 0
    n = len(lines)

    def sync_vars() -> None:
        target = len(stack) + 1
        while len(var_frames) < target:
            var_frames.append({})
        if len(var_frames) > target:
            del var_frames[target:]

    def merged_vars() -> dict[str, str]:
        merged: dict[str, str] = {}
        for frame in var_frames:
            merged.update(frame)
        return merged

    def add(short: str, kind: str, doc: str, mods: set[str], signature: str = "",
            header: str = "") -> dict[str, str] | None:
        if not short or not _referenceable(mods, is_module=is_module, in_public=_in_public(stack, is_module)):
            return None
        full = _qualify(_current_ns(stack), short)
        decl = {"name": full, "kind": kind, "module": module, "doc": doc,
                "signature": signature, "header": header, "var_types": merged_vars()}
        decls.append(decl)
        return decl

    while i < n:
        raw = lines[i]
        content = raw.lstrip()
        if not content:
            i += 1
            continue
        if content.startswith("variable"):
            blob, i = _variable_span(lines, i)
            var_frames[-1].update(_binder_vars(blob))
            prev_attr = False
            continue
        parsed = _classify(raw, prev_attr=prev_attr, mutual_depth=mutual_depth)
        if not parsed:
            prev_attr = bool(content.startswith("@["))
            i += 1
            continue
        prev_attr = False
        mods, kw, rest = parsed
        if kw == "module":
            is_module = True
        elif kw == "mutual":
            mutual_depth += 1
        elif kw == "namespace":
            parts = _dotted(rest)
            if parts:
                _push(stack, "namespace", parts, False, is_module)
                sync_vars()
        elif kw == "section":
            _push(stack, "section", _dotted(rest), "public" in mods, is_module)
            sync_vars()
        elif kw == "end":
            parts = _dotted(rest)
            name = ".".join(parts) if parts else None
            if name is None and mutual_depth > 0:
                mutual_depth -= 1
            else:
                _pop_end(stack, name)
                sync_vars()
        elif kw == "example":
            pass
        elif kw in _DECL_KINDS:
            doc = _doc_before(lines, docs, i)
            raw_header, sig = signature_of_command(lines, i, mutual_depth) if kw != "alias" else ("", "")
            full = None
            parent = None
            if kw == "alias":
                for short in _alias_names(rest):
                    add(short, "alias", doc, mods)
            else:
                short = _decl_name(rest)
                if short:
                    parent = add(short, kw, doc, mods, sig, raw_header)
                    full = parent["name"] if parent else None
            if kw in _PARENT_KINDS and full and parent is not None:
                seen = set()
                for ctor in _header_ctors(rest):
                    if ctor not in seen and ctor not in _NOT_A_FIELD:
                        seen.add(ctor)
                        decls.append({
                            "name": f"{full}.{ctor}", "kind": "constructor",
                            "module": module, "doc": "",
                        })
                nxt = _next_command(lines, i, mutual_depth)
                base_indent: int | None = None
                field_names: list[str] = []
                for j in range(i + 1, nxt):
                    line = lines[j]
                    custom = _CUSTOM_CTOR.match(line)
                    if custom:
                        ctor = custom.group("name")
                        if ctor not in seen and ctor not in _NOT_A_FIELD:
                            seen.add(ctor)
                            decls.append({
                                "name": f"{full}.{ctor}", "kind": "constructor",
                                "module": module, "doc": _doc_before(lines, docs, j),
                            })
                        continue
                    cm = _CTOR.match(line)
                    if cm:
                        ctor = cm.group("name")
                        if ctor not in seen and ctor not in _NOT_A_FIELD:
                            seen.add(ctor)
                            decls.append({
                                "name": f"{full}.{ctor}", "kind": "constructor",
                                "module": module, "doc": _doc_before(lines, docs, j),
                            })
                        continue
                    if kw == "inductive":
                        continue
                    fm = _FIELD.match(line)
                    if not fm:
                        continue
                    fname = fm.group("name")
                    fmods = fm.group("mods")
                    if fname in _NOT_A_FIELD or "private" in fmods:
                        continue
                    ind = len(fm.group("indent").expandtabs(8))
                    if base_indent is None:
                        base_indent = ind
                    if ind != base_indent:
                        continue
                    field_names.append(fname)
                    decls.append({
                        "name": f"{full}.{fname}", "kind": "field",
                        "module": module, "doc": _doc_before(lines, docs, j),
                        "signature": statement_text(lines[j][fm.end("name"):]),
                    })
                if field_names and kw in ("structure", "class"):
                    parent["signature"] = (parent.get("signature") or "")
                    parent["signature"] = (parent["signature"] + " " + " ".join(field_names)).strip()
                i = nxt
                continue
        i += 1
    return decls


def parse_file(path: str, repo_root: str) -> list[dict[str, str]]:
    with open(path, encoding="utf-8") as fh:
        return parse_source(fh.read(), module_name(repo_root, path))
