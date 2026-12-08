# Extraction: templates, confidence, lexicon

Everything is rule/template based (regular expressions plus small word lists). There is no statistical model and no
network call. A clause either matches a template or is reported as `unparsed`; guesses lower a confidence score and
anything under `0.7` is listed in `low_confidence`.

## Templates

| English | read as | confidence note |
|---|---|---|
| `Let x be a real number.` / `Let f : ℝ → ℂ` / `Suppose …` / `Assume …` | context: typed variables and hypotheses | |
| `If A then B` / `B if A` / `B whenever A` / `B provided that A` | hypotheses `A`, conclusion `B` | |
| `every / each / all / any N …`, `for every N, …` | universal (theorem binder + explicit hypotheses for modifiers) | |
| `a / an N …` as subject | universal (generic indefinite) | 0.6, flagged |
| bare plural / bare noun as subject | universal | 0.6, flagged |
| `there exists N (such that …)`, `some N`, object `a N` | existential | |
| `exactly one` / `a unique` | `∃!` | |
| `no N …` | `¬∃` | |
| `the / this / our N` | opaque constant (needs binding) | `this`/`that`: 0.6, flagged |
| `N is/are [not] ADJ`, `N is a/the N2 [of N3]` | unary / binary predicate | |
| `N may/can/must VERB …` | opaque predicate named `may VERB` | 0.6, flagged (permission vs possibility not decided) |
| `N VERB [obj] [PP]` | opaque (or lexicon) relation; bare objects fold into the predicate name; `both/all/each N` in a PP is a ∀ | 0.65 if the verb was guessed from its ending |
| `a < b`, `=`, `≠`, `≤`, `≥`, `∣` | lexicon relation | undeclared variable: opaque type, 0.5, flagged |
| `N greater than 2 …` (relation phrase inside the subject) | extra hypothesis on the quantified variable | |
| `…: …`, `…; …`, `…, while …`, `…, but …` | separate clauses (the colon's lead-in is its own assertion) | |
| `at most one`, anything unmatched | **not formalized** (`unparsed`), reported, never guessed. The Lean file still gets a theorem labelled `C2F CANDIDATES ONLY` whose statement is `True` and whose docstring lists the lookup candidates | |

Noun phrases: the head is the last word; adjectival modifiers (suffixes `-ed -ive -al -ic -ous …`, hyphenated words, a
short ordinal/quantity list) become unary predicates on the variable; other leading words and acronyms (`FL declaration`)
form a compound type name. This is a heuristic (confidence 0.75 for any phrase with modifiers).

## Output schema (`extraction.json`)

```
schema, tool_version, name, claim_text, claim_sha256
assertions[]: id, text, span[start,end], status ("formalized"|"unparsed"), kind, confidence,
              binders[{var, sort}], hypotheses[formula], conclusion(formula), flags[]
sorts[]: phrase, lean, key, consts, resolved      # resolved = found in the lexicon
variables{}, constants{}
undefined_terms[]: term, kind (sort|predicate|constant), reason, count
low_confidence[]: span, reason, confidence
coverage: clauses, formalized, unparsed
```

A formula is one of `atom {pred, args, resolved, confidence}`, `and`, `not`, `true`, `forall|exists|exists_unique|none
{var, sort, guards, body}`. `args` are `{var}`, `{const}`, `{num}` or `{expr, vars}`.

## Lexicon

`claim_to_formal/lexicon.json` is the default (naturals, integers, rationals, reals, complexes; a few predicates and the
order/equality/divisibility relations). `--lexicon extra.json` merges over it. Entries:

```json
{"sorts":      {"row":     {"lean": "BER.Row", "consts": ["BER.Row"], "key": "BER.Row"}},
 "predicates": {"flagged": {"lean": "BER.flagged {0}", "consts": ["BER.flagged"], "sorts": ["BER.Row"]}},
 "relations":  {"keep unit capacity": {"lean": "BER.UnitCapacity {0} {1}", "consts": ["BER.UnitCapacity"], "sorts": ["BER.Column", "BER.Pass"]}},
 "preamble":   ["namespace BER", "axiom Row : Type", "end BER"]}
```

* `lean` is a template (`{0}`, `{1}` are the arguments); `consts` are the constants it elaborates to, used for the prose
  side of the distance; `sorts` restricts where the template applies (otherwise the phrase becomes a placeholder and is
  flagged, so `0 < x` is never produced for a `Row`).
* `preamble` lines are copied into the stub before the placeholders (definitions the template needs). A lexicon is the
  seam where a human's knowledge goes in; `examples/bipartite-edge-recovery/context.lexicon.json` shows one.
