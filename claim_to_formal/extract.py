"""Rule/template-based extraction of the assertions in a prose claim.

No statistics, no models. A clause either matches one of the templates below
or it is reported as `unparsed` and listed under `low_confidence`. Every
heuristic guess lowers a confidence score; anything under LOW_CONF is flagged.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any

from . import __version__
from . import lexicon as lexmod

SCHEMA = "claim-to-formal/extraction/v1"
LOW_CONF = 0.7

DET = {
    "every": "forall", "each": "forall", "all": "forall", "any": "forall", "both": "forall",
    "some": "exists", "a": "generic", "an": "generic", "no": "none",
    "the": "definite", "this": "definite", "that": "definite", "these": "definite",
    "those": "definite", "our": "definite", "their": "definite", "its": "definite", "his": "definite", "her": "definite",
}
PREPS = {"across", "by", "in", "on", "for", "with", "to", "from", "over", "under", "between", "within", "into", "at", "via", "through", "of"}
COPULA = {"is", "are", "was", "were", "be"}
HAVE = {"has", "have", "had"}
MODAL = {"may", "can", "must", "might", "should", "will", "shall", "could", "would"}
AUX = COPULA | HAVE | MODAL | {"does", "do", "did", "holds", "hold"}
ADJ_WORDS = {"first", "second", "third", "unit", "new", "same", "other", "unique", "distinct", "single", "many", "several", "few", "final", "private", "null", "fixed", "primary", "secondary", "finite", "infinite", "small", "large", "least", "most"}
ADJ_SUFFIX = re.compile(r"(ed|ive|al|ic|ous|ary|ing|ible|able|ful|less)$")
DISCOURSE = re.compile(r"^(then|thus|hence|therefore|moreover|furthermore|also|in particular|consequently|so|we have|we get|it follows that|it holds that)\b[ ,]*", re.I)
SYMBOL_OPS = ["<=", ">=", "!=", "≤", "≥", "≠", "∣", "<", ">", "="]
TERM_RE = re.compile(r"^[A-Za-z0-9_₀-₉\s+\-*/^().]+$")
IDENT_RE = re.compile(r"[A-Za-z][A-Za-z0-9_₀-₉]*")
VAR_RE = re.compile(r"^[a-zA-Z](?:[0-9₀-₉]+|_[0-9a-z]+)?$")
STOP_NUM = {"one": "1", "two": "2", "three": "3"}


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize(text: str) -> str:
    text = text.replace("\u00ad", "").replace("’", "'").replace("“", '"').replace("”", '"')
    text = re.sub(r"-\s*\n\s*", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def split_sentences(text: str) -> list[tuple[str, int, int]]:
    out, start = [], 0
    for m in re.finditer(r"(?<=[.!?])\s+(?=[A-Z\\$])", text):
        out.append((text[start:m.start()], start, m.start()))
        start = m.end()
    if start < len(text):
        out.append((text[start:], start, len(text)))
    return [(s.strip(), a, b) for s, a, b in out if s.strip()]


def singular(w: str) -> str:
    lw = w.lower()
    if lw.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    if re.search(r"(sses|ches|shes|xes|zes)$", lw):
        return w[:-2]
    if lw.endswith("s") and not re.search(r"(ss|us|is)$", lw) and len(w) > 3:
        return w[:-1]
    return w


def words(text: str) -> list[str]:
    return re.findall(r"[A-Za-z][A-Za-z0-9_'’-]*|\d+(?:\.\d+)?|[^\sA-Za-z0-9]", text)


def is_adjective(tok: str) -> bool:
    if "-" in tok:
        return True
    low = tok.lower()
    if tok.isupper() and len(tok) > 1:
        return False
    return low in ADJ_WORDS or bool(ADJ_SUFFIX.search(low))


class Unsupported(Exception):
    """A construct the templates deliberately do not handle (reported, never guessed)."""


class Ctx:
    """Mutable extraction state shared by all assertions of one claim."""

    def __init__(self, lex: dict[str, Any]):
        self.lex = lex
        self.sorts: dict[str, dict[str, Any]] = {}
        self.vars: dict[str, str] = {}
        self.consts: dict[str, str] = {}
        self.undefined: dict[str, dict[str, Any]] = {}
        self.flags: list[dict[str, Any]] = []
        self.var_count: dict[str, int] = {}

    # -- registries ---------------------------------------------------------
    def sort(self, phrase: str) -> str:
        phrase = phrase.strip()
        if phrase not in self.sorts:
            ent = self.lex["sorts"].get(phrase)
            if ent:
                self.sorts[phrase] = {"phrase": phrase, "lean": ent["lean"], "key": lexmod.sort_key(ent),
                                      "consts": list(ent["consts"]), "resolved": True}
            else:
                self.sorts[phrase] = {"phrase": phrase, "lean": None, "key": None, "consts": [], "resolved": False}
                self.undefine(phrase, "sort", "no lexicon entry: introduced as an opaque type")
        return phrase

    def undefine(self, term: str, kind: str, reason: str) -> None:
        d = self.undefined.setdefault(term, {"term": term, "kind": kind, "reason": reason, "count": 0})
        d["count"] += 1

    def flag(self, span: str, reason: str, conf: float) -> None:
        self.flags.append({"span": span, "reason": reason, "confidence": round(conf, 2)})

    def fresh_var(self, sort_phrase: str, wanted: str | None = None) -> str:
        if wanted and wanted not in self.vars:
            return wanted
        base = (wanted or sort_phrase.split()[-1][0]).lower()
        n = self.var_count.get(base, 0)
        self.var_count[base] = n + 1
        name = base if n == 0 and base not in self.vars else f"{base}{n + 1}"
        while name in self.vars:
            n += 1
            self.var_count[base] = n + 1
            name = f"{base}{n + 1}"
        return name

    def sort_key_of(self, phrase: str) -> str | None:
        return self.sorts[phrase]["key"] if phrase in self.sorts else None


# -- noun phrases -------------------------------------------------------------
def parse_np(ts: list[str], ctx: Ctx) -> dict[str, Any] | None:
    """Parse a noun phrase token list into det/quantifier, modifiers, sort phrase, variable."""
    ts = [t for t in ts if t not in {",", ".", ";"}]
    if not ts:
        return None
    if len(ts) == 1 and VAR_RE.match(ts[0]) and ts[0] in ctx.vars:
        return {"det": None, "quant": None, "mods": [], "sort": ctx.vars[ts[0]], "var": ts[0], "plural": False,
                "conf": 1.0, "source": ts[0], "ref": True}
    det, quant = None, None
    lowered = [t.lower() for t in ts]
    # multiword determiners
    for pat, q in (("at most one", "at_most_one"), ("exactly one", "exists_unique"), ("at least one", "exists"),
                   ("a unique", "exists_unique"), ("one", "exists")):
        n = len(pat.split())
        if lowered[:n] == pat.split() and len(ts) > n:
            det, quant, ts = pat, q, ts[n:]
            break
    if det is None and lowered[0] in DET and len(ts) > 1:
        det, quant, ts = lowered[0], DET[lowered[0]], ts[1:]
    var = None
    # trailing "(u1)" or single-letter variable
    if len(ts) >= 4 and ts[-1] == ")" and ts[-3] == "(" and VAR_RE.match(ts[-2]):
        var, ts = ts[-2], ts[:-3]
    elif len(ts) >= 2 and VAR_RE.match(ts[-1]) and len(ts[-1]) <= 2 and ts[-1].islower():
        var, ts = ts[-1], ts[:-1]
    if not ts:
        return None
    if not re.match(r"^[A-Za-z]", ts[-1]):
        return None
    plural = singular(ts[-1]) != ts[-1]
    toks = ts[:-1] + [singular(ts[-1])]
    # longest lexicon sort suffix
    mods: list[str] = []
    sort_phrase = None
    for i in range(len(toks)):
        cand = " ".join(toks[i:]).lower()
        if cand in ctx.lex["sorts"]:
            sort_phrase, mods = cand, [t.lower() for t in toks[:i]]
            break
    conf = 1.0
    if sort_phrase is None:
        # heuristic: head = last token; noun-like tokens directly left of head are compound parts
        i = len(toks) - 1
        while i > 0 and not is_adjective(toks[i - 1]):
            i -= 1
        sort_toks, mods = toks[i:], toks[:i]
        keep_case = [t if (t.isupper() and len(t) > 1) else t.lower() for t in sort_toks]
        sort_phrase = " ".join(keep_case)
        mods = [m if (m.isupper() and len(m) > 1) else m.lower() for m in mods]
        if mods or len(sort_toks) > 1:
            conf = 0.75
    return {"det": det, "quant": quant, "mods": mods, "sort": sort_phrase, "var": var, "plural": plural,
            "conf": conf, "source": " ".join(ts)}


def mod_guards(ctx: Ctx, var: str, sort_phrase: str, mods: list[str], conf: float) -> list[dict[str, Any]]:
    guards = []
    for m in mods:
        guards.append(make_atom(ctx, m, [{"var": var}], source=m, conf=conf, kind_hint="predicate"))
    return guards


def make_atom(ctx: Ctx, phrase: str, args: list[dict[str, Any]], source: str, conf: float,
              kind_hint: str = "predicate", negated: bool = False) -> dict[str, Any]:
    lex = ctx.lex
    table = {"predicate": lex["predicates"], "relation": {**lex["relations"], **lex.get("negated_relations", {})}}
    ent = table["predicate" if len(args) == 1 and kind_hint == "predicate" else "relation"].get(phrase.lower())
    if ent is None and len(args) == 1:
        ent = lex["predicates"].get(phrase.lower())
    resolved = None
    if ent is not None:
        ok = True
        if "any" not in ent.get("sorts", ["any"]):
            for a in args:
                if "num" in a:
                    continue
                k = arg_sort_key(ctx, a)
                if k is None or k not in ent["sorts"]:
                    ok = False
        if ok:
            resolved = {"lean": ent["lean"], "consts": list(ent["consts"]), "phrase": phrase.lower()}
        else:
            ctx.flag(source, f"lexicon entry '{phrase}' needs argument sort in {ent['sorts']}; used placeholder instead", 0.5)
            conf = min(conf, 0.5)
    if resolved is None:
        ctx.undefine(phrase, "predicate", "no usable lexicon entry: introduced as an opaque predicate")
    atom = {"op": "atom", "pred": phrase, "args": args, "resolved": resolved, "source": source, "confidence": round(conf, 2)}
    if negated:
        return {"op": "not", "arg": atom}
    return atom


def arg_sort_key(ctx: Ctx, term: dict[str, Any]) -> str | None:
    if "var" in term:
        s = ctx.vars.get(term["var"])
        return ctx.sort_key_of(s) if s else None
    if "const" in term:
        s = ctx.consts.get(term["const"])
        return ctx.sort_key_of(s) if s else None
    if "expr" in term:
        keys = {arg_sort_key(ctx, {"var": v}) for v in term.get("vars", [])}
        keys.discard(None)
        return keys.pop() if len(keys) == 1 else None
    return None


def conj(parts: list[dict[str, Any]]) -> dict[str, Any]:
    parts = [p for p in parts if p]
    if len(parts) == 1:
        return parts[0]
    return {"op": "and", "args": parts}


def min_conf(f: dict[str, Any] | None) -> float:
    if not f:
        return 1.0
    vals = []
    def walk(n):
        if isinstance(n, dict):
            if "confidence" in n:
                vals.append(n["confidence"])
            for v in n.values():
                walk(v)
        elif isinstance(n, list):
            for v in n:
                walk(v)
    walk(f)
    return min(vals) if vals else 1.0


# -- the extractor -----------------------------------------------------------------
class Extractor:
    def __init__(self, lex: dict[str, Any]):
        self.ctx = Ctx(lex)
        self.assertions: list[dict[str, Any]] = []
        self.context_hyps: list[dict[str, Any]] = []
        self.context_binders: list[dict[str, Any]] = []

    # quantified NP -> (var/const term, wrapper function)
    def bind_np(self, np: dict[str, Any], scope_default: str = "forall") -> tuple[dict[str, Any], Any, float]:
        ctx = self.ctx
        quant = np["quant"]
        sort = ctx.sort(np["sort"])
        conf = np["conf"]
        if np["var"] and np["var"] in ctx.vars and not quant:
            # a reference to an already-declared variable
            return {"var": np["var"]}, (lambda body: body), conf
        if quant == "definite":
            key = np["sort"]
            ctx.consts.setdefault(key, sort)
            ctx.undefine(key, "constant", "definite description / possessive: introduced as an opaque constant (needs binding)")
            if np["det"] in ("this", "that", "these", "those"):
                ctx.flag(np["source"], f"anaphoric '{np['det']}': referent is not in the text", 0.6)
                conf = min(conf, 0.6)
            return {"const": key}, (lambda body: body), conf
        if quant is None:
            quant, conf = "forall", min(conf, 0.6)
            ctx.flag(np["source"], "bare noun phrase read as a generic universal", 0.6)
        elif quant == "at_most_one":
            raise Unsupported(f"'{np['det']}' (at-most-one) quantifier is not supported by the templates")
        elif quant == "generic":
            quant, conf = "forall", min(conf, 0.6)
            ctx.flag(np["source"], f"generic indefinite '{np['det']}' read as a universal quantifier", 0.6)
        var = ctx.fresh_var(sort, np["var"])
        ctx.vars[var] = sort
        guards = mod_guards(ctx, var, sort, np["mods"], np["conf"])
        term = {"var": var}

        def wrap(body, quant=quant, var=var, sort=sort, guards=guards):
            return {"op": quant, "var": var, "sort": sort, "guards": guards, "body": body}
        return term, wrap, conf

    # -- clause level -------------------------------------------------------------
    def parse_clause(self, text: str) -> dict[str, Any] | None:
        ctx = self.ctx
        t = DISCOURSE.sub("", text.strip().rstrip(".").strip())
        if not t:
            return None
        # "for every X, ..." / "for all X we have ..."
        m = re.match(r"^for (all|every|each|any|some) (.+?)(?:,\s*|\s+we have\s+|\s+it holds that\s+|\s+then\s+)(.+)$", t, re.I)
        if m:
            q = DET[m.group(1).lower()]
            np = parse_np(words(m.group(2)), ctx)
            if np:
                np["quant"], np["det"] = q, m.group(1).lower()
                term, wrap, c = self.bind_np(np)
                inner = self.parse_clause(m.group(3))
                return wrap(inner) if inner else None
        # "there exist(s)/is/are NP (such that CLAUSE)"
        m = re.match(r"^there (?:exists?|is|are) (.+?)(?: such that (.+))?$", t, re.I)
        if m:
            np = parse_np(words(m.group(1)), ctx)
            if np:
                if np["quant"] in (None, "generic", "forall"):
                    np["quant"] = "exists"
                term, wrap, c = self.bind_np(np)
                inner = self.parse_clause(m.group(2)) if m.group(2) else None
                return wrap(inner if inner else {"op": "true"})
        # boolean connectives on clauses
        m = re.match(r"^(.+?),? and (?=(?:every|each|all|there|no|some|if)\b)(.+)$", t, re.I)
        if m:
            a, b = self.parse_clause(m.group(1)), self.parse_clause(m.group(2))
            if a and b:
                return conj([a, b])
        # symbolic relation
        sym = self.parse_symbolic(t)
        if sym is not None:
            return sym
        return self.parse_np_vp(t)

    def guarded(self, wrap, guard, body):
        """Put an extra restriction on the quantified subject (e.g. 'every n greater than 2')."""
        node = wrap({"op": "true"})
        node["guards"] = node["guards"] + [guard]
        node["body"] = body
        return node

    def parse_term(self, s: str) -> dict[str, Any] | None:
        s = s.strip()
        if not s or not TERM_RE.match(s):
            return None
        idents = [i for i in IDENT_RE.findall(s)]
        if len(s) < 40 and re.fullmatch(r"\d+", s):
            return {"num": s}
        if len(idents) == 1 and re.fullmatch(r"\(?\s*" + re.escape(idents[0]) + r"\s*\)?", s):
            return {"var": idents[0]}
        return {"expr": re.sub(r"\s+", " ", s), "vars": idents}

    def parse_symbolic(self, t: str) -> dict[str, Any] | None:
        ctx = self.ctx
        for op in SYMBOL_OPS:
            if op in t:
                left, _, right = t.partition(op)
                lt, rt = self.parse_term(left), self.parse_term(right)
                if lt is None or rt is None:
                    return None
                for term in (lt, rt):
                    for v in ([term["var"]] if "var" in term else term.get("vars", [])):
                        if v not in ctx.vars:
                            sort = ctx.sort(f"{v} carrier")
                            ctx.vars[v] = sort
                            ctx.flag(v, f"variable '{v}' has no declared type in the text; opaque type introduced", 0.5)
                phrase = ctx.lex["symbols"][op]
                atom = make_atom(ctx, phrase, [lt, rt], source=t, conf=0.9, kind_hint="relation")
                return atom
        return None

    def parse_np_vp(self, t: str) -> dict[str, Any] | None:
        ctx = self.ctx
        ts = words(t)
        # find verb boundary: known auxiliaries first, then a heuristic 3rd-person verb
        k = next((i for i in range(1, len(ts)) if ts[i].lower() in AUX), None)
        verb_conf = 1.0
        if k is None:
            k = next((i for i in range(1, len(ts)) if re.search(r"[a-z]s$", ts[i]) and not re.search(r"(ss|us|is)$", ts[i])
                      and ts[i].lower() not in PREPS and not is_adjective(ts[i])), None)
            verb_conf = 0.65
            if k is not None:
                ctx.flag(ts[k], f"verb '{ts[k]}' guessed from its ending (no known verb/auxiliary found)", 0.65)
        if k is None:
            return None
        restriction = None
        low_ts = [x.lower() for x in ts[:k]]
        rels = sorted({**ctx.lex["relations"], **ctx.lex.get("negated_relations", {})}.keys(), key=len, reverse=True)
        for rel in rels:
            rw = rel.split()
            for i in range(1, k - len(rw) + 1):
                if low_ts[i:i + len(rw)] == rw and i + len(rw) < k:
                    restriction = (rel, ts[i + len(rw):k])
                    ts = ts[:i] + ts[k:]
                    k = i
                    break
            if restriction:
                break
        subj_np = parse_np(ts[:k], ctx)
        if subj_np is None:
            return None
        rest = ts[k:]
        modal, neg = None, False
        head = rest[0].lower()
        conf = verb_conf
        if head in MODAL:
            modal, rest = head, rest[1:]
            ctx.flag(" ".join(ts[k:k + 2]), f"modal '{modal}': permission vs possibility vs obligation is not decided; read as an opaque predicate", 0.6)
            conf = min(conf, 0.6)
        if rest and rest[0].lower() in {"not", "never"}:
            neg, rest = True, rest[1:]
        if not rest:
            return None
        subj_term, subj_wrap, sc = self.bind_np(subj_np)
        conf = min(conf, sc)
        body = self.parse_predicate(subj_term, rest, modal, neg, conf, t)
        if body is None:
            return None
        if restriction is not None and "var" in subj_term:
            rel, otoks = restriction
            obj = self.parse_term(" ".join(otoks))
            if obj is None:
                return None
            guard = make_atom(ctx, rel, [subj_term, obj], source=" ".join(otoks), conf=0.85, kind_hint="relation")
            return self.guarded(subj_wrap, guard, body)
        return subj_wrap(body)

    def parse_predicate(self, subj, rest, modal, neg, conf, source):
        ctx = self.ctx
        head = rest[0].lower()
        if head in COPULA and modal is None or (head == "be" and modal):
            comp = rest[1:]
            if comp and comp[0].lower() == "not":
                neg, comp = True, comp[1:]
            return self.parse_complement(subj, comp, neg, conf, source)
        # ordinary verb
        verb = rest[0].lower() if modal else self.lemma(rest[0])
        if rest[0].lower() in HAVE:
            verb = "have"
        pred_words = ([modal] if modal else []) + [verb]
        chunks = self.split_pp(rest[1:])
        obj_tokens, pps = chunks[0], chunks[1:]
        wrappers = []
        args = [subj]
        if obj_tokens:
            np = parse_np(obj_tokens, ctx)
            if np is None:
                return None
            if np["det"] is None and np["var"] is None:
                pred_words += (np["mods"] + [np["sort"]])  # bare object is part of the predicate phrase
                conf = min(conf, 0.75)
            else:
                if np["quant"] == "generic":
                    np["quant"] = "exists"
                term, wrap, c = self.bind_np(np)
                args.append(term)
                wrappers.append(wrap)
                conf = min(conf, c)
        for prep, ptoks in pps:
            np = parse_np(ptoks, ctx)
            if np is None:
                return None
            if np["det"] is None and np["var"] is None:
                pred_words += [prep] + np["mods"] + [np["sort"]]
                conf = min(conf, 0.75)
            else:
                if np["quant"] == "generic":
                    np["quant"] = "exists"
                term, wrap, c = self.bind_np(np)
                if "var" in term:
                    args.append(term)
                    wrappers.append(wrap)
                else:
                    args.append(term)
                conf = min(conf, c)
        phrase = " ".join(pred_words)
        atom = make_atom(ctx, phrase, args, source=source, conf=conf, kind_hint="relation", negated=neg)
        out = atom
        for wrap in reversed(wrappers):
            out = wrap(out)
        return out

    def lemma(self, verb: str) -> str:
        v = verb.lower()
        if v.endswith("ies") and len(v) > 4:
            return v[:-3] + "y"
        if re.search(r"(ches|shes|sses|xes|zes)$", v):
            return v[:-2]
        if v.endswith("s") and not v.endswith("ss"):
            return v[:-1]
        return v

    def split_pp(self, toks: list[str]) -> list[Any]:
        chunks: list[Any] = [[]]
        for tok in toks:
            if tok.lower() in PREPS and tok.lower() != "of" and chunks[-1] != [] or (tok.lower() in PREPS and tok.lower() != "of" and len(chunks) == 1):
                chunks.append((tok.lower(), []))
            elif len(chunks) == 1:
                chunks[0].append(tok)
            else:
                chunks[-1][1].append(tok)
        return [chunks[0]] + [c for c in chunks[1:] if c[1]]

    def parse_complement(self, subj, comp, neg, conf, source):
        ctx = self.ctx
        if not comp:
            return None
        # conjunction/disjunction of adjectives: "is sparse and many-to-many"
        text = re.sub(r"^(?i:both)\s+", "", " ".join(comp))
        parts = re.split(r"\s*,?\s+and\s+", text)
        if len(parts) > 1 and all(len(p.split()) <= 2 and not p.split()[0].lower() in DET for p in parts):
            atoms = [make_atom(ctx, p.strip().lower(), [subj], source=source, conf=min(conf, 0.85), negated=neg) for p in parts]
            return conj(atoms)
        # relation phrase from lexicon: "less than or equal to y", "divisible by n"
        low = " ".join(c.lower() for c in comp)
        rels = sorted({**ctx.lex["relations"], **ctx.lex.get("negated_relations", {})}.keys(), key=len, reverse=True)
        for rel in rels:
            if low.startswith(rel + " ") and len(comp) > len(rel.split()):
                obj_toks = comp[len(rel.split()):]
                obj_np = parse_np(obj_toks, ctx) if obj_toks else None
                obj = self.parse_term(" ".join(obj_toks))
                if obj is not None and (obj_np is None or obj_np["det"] is None):
                    for v in ([obj["var"]] if "var" in obj else obj.get("vars", [])):
                        if v not in ctx.vars:
                            ctx.vars[v] = ctx.sort(f"{v} carrier")
                            ctx.flag(v, f"variable '{v}' has no declared type in the text; opaque type introduced", 0.5)
                    return make_atom(ctx, rel, [subj, obj], source=source, conf=min(conf, 0.9), kind_hint="relation", negated=neg)
        # "is a/an/the NP [of NP2]"  or  adjective [prep NP2]
        pp = self.split_pp(comp)
        main, pps = pp[0], pp[1:]
        np = parse_np(main, ctx) if main else None
        if np is None:
            return None
        phrase_words = np["mods"] + [np["sort"]]
        if np["det"] is None and len(main) == 1:
            phrase_words = [main[0].lower()]
        args = [subj]
        wrappers = []
        for prep, ptoks in pps:
            np2 = parse_np(ptoks, ctx)
            if np2 is None:
                return None
            if np2["quant"] == "generic":
                np2["quant"] = "exists"
            term, wrap, c = self.bind_np(np2)
            args.append(term)
            if "var" in term:
                wrappers.append(wrap)
            phrase_words.append(prep)
            conf = min(conf, c)
        # "of" PP lives inside the NP tokens (split_pp does not split on "of")
        if "of" in [x.lower() for x in main]:
            i = [x.lower() for x in main].index("of")
            head_np = parse_np(main[:i], ctx)
            of_np = parse_np(main[i + 1:], ctx)
            if head_np and of_np:
                if of_np["quant"] == "generic":
                    of_np["quant"] = "exists"
                term, wrap, c = self.bind_np(of_np)
                args.insert(1, term)
                if "var" in term:
                    wrappers.insert(0, wrap)
                phrase_words = head_np["mods"] + [head_np["sort"], "of"]
                conf = min(conf, c, 0.8)
        phrase = " ".join(phrase_words)
        atom = make_atom(ctx, phrase, args, source=source, conf=min(conf, np["conf"]), negated=neg)
        out = atom
        for wrap in reversed(wrappers):
            out = wrap(out)
        return out

    # -- sentence level --------------------------------------------------------------------
    def parse_let(self, s: str) -> bool:
        ctx = self.ctx
        m = re.match(r"^(let|suppose|assume|fix|given)\s+(.*)$", s.rstrip("."), re.I)
        if not m:
            return False
        body = m.group(2)
        # Let x : T / Let x ∈ T
        mm = re.match(r"^([A-Za-z][A-Za-z0-9_₀-₉]*)\s*(?::|∈)\s*([^,]+?)(?:\s+be\s+(.+))?$", body)
        if mm:
            v, sort_sym, pred = mm.group(1), mm.group(2).strip(), mm.group(3)
            sort = self.sort_from_symbol(sort_sym)
            ctx.vars[v] = sort
            self.context_binders.append({"var": v, "sort": sort})
            if pred:
                self.context_hyps.append(make_atom(ctx, pred.strip().lower(), [{"var": v}], source=s, conf=0.8))
            return True
        # Let x be a/an NP
        mm = re.match(r"^([A-Za-z][A-Za-z0-9_₀-₉]*(?:\s*,\s*[A-Za-z][A-Za-z0-9_₀-₉]*)*)\s+(?:be|is|are)\s+(.+)$", body)
        if mm and re.match(r"^[A-Za-z]\w*(\s*,\s*[A-Za-z]\w*)*$", mm.group(1)):
            names = [x.strip() for x in mm.group(1).split(",")]
            comp = mm.group(2)
            np = parse_np(words(comp), ctx) if re.match(r"^(a|an|the)\b", comp, re.I) else None
            if np:
                sort = ctx.sort(np["sort"])
                for v in names:
                    ctx.vars[v] = sort
                    self.context_binders.append({"var": v, "sort": sort})
                    for g in mod_guards(ctx, v, sort, np["mods"], np["conf"]):
                        self.context_hyps.append(g)
                return True
            for v in names:
                if v not in ctx.vars:
                    ctx.vars[v] = ctx.sort(f"{v} carrier")
                    self.context_binders.append({"var": v, "sort": ctx.vars[v]})
                    ctx.flag(v, f"'{s}': variable '{v}' has no declared type; opaque type introduced", 0.5)
                f = self.parse_complement({"var": v}, words(comp), False, 0.8, s)
                if f:
                    self.context_hyps.append(f)
            return True
        # Suppose <clause>
        f = self.parse_clause(body)
        if f:
            self.context_hyps.append(f)
            return True
        return False

    def sort_from_symbol(self, sym: str) -> str:
        ctx = self.ctx
        syms = ctx.lex["sort_symbols"]
        if sym in syms:
            return ctx.sort(syms[sym])
        if "→" in sym or "->" in sym:
            parts = [p.strip() for p in re.split(r"→|->", sym)]
            if all(p in syms for p in parts):
                ctx.sorts[sym] = {"phrase": sym, "lean": " → ".join(ctx.lex["sorts"][syms[p]]["lean"] for p in parts),
                                  "key": sym, "consts": sorted({c for p in parts for c in ctx.lex["sorts"][syms[p]]["consts"]}), "resolved": True}
                return sym
        return ctx.sort(sym.lower())

    def add_assertion(self, text: str, span: tuple[int, int], formula: dict[str, Any] | None, flags_before: int) -> None:
        aid = f"A{len(self.assertions) + 1}"
        if formula is None:
            self.ctx.flag(text, "no template matched this clause; not formalized", 0.0)
            self.assertions.append({"id": aid, "text": text, "span": list(span), "status": "unparsed", "confidence": 0.0,
                                    "binders": [], "hypotheses": [], "conclusion": None, "flags": [f["reason"] for f in self.ctx.flags[flags_before:]]})
            return
        binders, hyps, concl = self.lift(formula)
        hyps = list(self.context_hyps) + hyps
        binders = [dict(b) for b in self.context_binders if self.used(b["var"], hyps, concl)] + binders
        have = {b["var"] for b in binders} | self.quantifier_bound(hyps + [concl])
        for v in self.referenced(hyps + [concl]):
            if v not in have and v in self.ctx.vars:
                binders.append({"var": v, "sort": self.ctx.vars[v]})
                have.add(v)
        seen = set()
        binders = [b for b in binders if not (b["var"] in seen or seen.add(b["var"]))]
        conf = min([min_conf(concl)] + [min_conf(h) for h in hyps] + [1.0])
        kind = "conditional" if hyps else ("existential" if concl.get("op") == "exists" else "universal" if binders else "atomic")
        self.assertions.append({"id": aid, "text": text, "span": list(span), "status": "formalized", "kind": kind,
                                "confidence": round(conf, 2), "binders": binders, "hypotheses": hyps, "conclusion": concl,
                                "flags": [f["reason"] for f in self.ctx.flags[flags_before:]]})

    def used(self, var: str, hyps, concl) -> bool:
        return var in self.referenced(hyps + [concl])

    @staticmethod
    def referenced(fs) -> list[str]:
        """Variables referenced anywhere in the formulas, in order of first appearance."""
        out: list[str] = []

        def walk(n):
            if isinstance(n, dict):
                if "var" in n and "op" not in n and isinstance(n["var"], str):
                    out.append(n["var"])
                for v in n.get("vars", []) if "expr" in n else []:
                    out.append(v)
                for k2, v in n.items():
                    if k2 not in ("var", "sort"):
                        walk(v)
            elif isinstance(n, list):
                for v in n:
                    walk(v)
        walk(fs)
        return list(dict.fromkeys(out))

    @staticmethod
    def quantifier_bound(f) -> set[str]:
        out: set[str] = set()

        def walk(n):
            if isinstance(n, dict):
                if n.get("op") in ("forall", "exists", "exists_unique", "none"):
                    out.add(n["var"])
                for v in n.values():
                    walk(v)
            elif isinstance(n, list):
                for v in n:
                    walk(v)
        walk(f)
        return out

    def lift(self, f: dict[str, Any]):
        binders, hyps = [], []
        while True:
            if f["op"] == "forall":
                binders.append({"var": f["var"], "sort": f["sort"]})
                hyps.extend(f["guards"])
                f = f["body"]
            elif f["op"] == "imp":
                hyps.extend(f["lhs"]["args"] if f["lhs"]["op"] == "and" else [f["lhs"]])
                f = f["rhs"]
            else:
                break
        return binders, hyps, f

    def run(self, text: str) -> None:
        ctx = self.ctx
        for sent, a, b in split_sentences(text):
            before = len(ctx.flags)
            if re.match(r"^(let|suppose|assume|fix|given)\b", sent, re.I):
                if self.parse_let(sent):
                    continue
            s = DISCOURSE.sub("", sent.rstrip(".").strip())
            # conditionals
            m = re.match(r"^if (.+?),? then (.+)$", s, re.I) or re.match(r"^if (.+?), (.+)$", s, re.I)
            m2 = re.match(r"^(.+?),? (?:if|whenever|provided that|as long as) (.+)$", s, re.I)
            if m or m2:
                hyp_s, con_s = (m.group(1), m.group(2)) if m else (m2.group(2), m2.group(1))
                try:
                    h, c = self.parse_clause(hyp_s), self.parse_clause(con_s)
                except Unsupported as exc:
                    ctx.flag(s, str(exc), 0.0)
                    h = c = None
                if h and c:
                    self.add_assertion(sent, (a, b), {"op": "imp", "lhs": h, "rhs": c}, before)
                else:
                    self.add_assertion(sent, (a, b), None, before)
                continue
            clauses = self.split_clauses(s)
            for cl, cspan in clauses:
                before_c = len(ctx.flags)
                try:
                    f = self.parse_clause(cl)
                except Unsupported as exc:
                    ctx.flag(cl, str(exc), 0.0)
                    f = None
                self.add_assertion(cl, (a + cspan[0], a + cspan[1]) if cspan else (a, b), f, before_c)

    def split_clauses(self, s: str) -> list[tuple[str, tuple[int, int] | None]]:
        # colon: lead-in clause + elaboration; semicolon / ", while" / ", whereas" / ", but": separate clauses
        parts = [s]
        for pat in (r":\s+(?=[A-Za-z])", r";\s*", r",\s*(?:while|whereas)\s+", r",\s*but\s+"):
            nxt = []
            for p in parts:
                if pat.startswith(":") and re.search(r"[≤≥<>=∈]", p.split(":")[0]):
                    nxt.append(p)
                    continue
                nxt.extend(x for x in re.split(pat, p) if x.strip())
            parts = nxt
        out, cursor = [], 0
        for p in parts:
            i = s.find(p, cursor)
            out.append((p.strip(), (i, i + len(p)) if i >= 0 else None))
            cursor = max(cursor, i + len(p)) if i >= 0 else cursor
        return out


def extract(text: str, lex: dict[str, Any] | None = None, name: str = "Claim") -> dict[str, Any]:
    lex = lex or lexmod.load()
    norm = normalize(text)
    ex = Extractor(lex)
    ex.run(norm)
    ctx = ex.ctx
    low = [f for f in ctx.flags if f["confidence"] < LOW_CONF]
    for a in ex.assertions:
        a["confidence"] = a.get("confidence", 0.0)
    formalized = [a for a in ex.assertions if a["status"] == "formalized"]
    return {
        "schema": SCHEMA,
        "tool_version": __version__,
        "name": name,
        "claim_text": norm,
        "claim_sha256": sha256(norm),
        "assertions": ex.assertions,
        "sorts": [ctx.sorts[k] for k in sorted(ctx.sorts)],
        "variables": ctx.vars,
        "constants": ctx.consts,
        "undefined_terms": sorted(ctx.undefined.values(), key=lambda d: (d["kind"], d["term"])),
        "low_confidence": low,
        "coverage": {"clauses": len(ex.assertions), "formalized": len(formalized),
                     "unparsed": len(ex.assertions) - len(formalized)},
        "confidence_threshold": LOW_CONF,
    }
