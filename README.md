# claim-to-formal

One command in, a formal object plus a distance out.

```
./c2f claim.txt --out out/
```

`claim.txt` is a prose claim: a paragraph from a paper, a clause from a spec, a sentence from a pitch. In `out/` you get:

| file | what |
|---|---|
| `extraction.json` | the claim's assertions as structure: quantifiers, objects, hypotheses, conclusion, undefined terms, low-confidence spans |
| `<Name>.lean` | a Lean 4 / Mathlib-style **stub**: one `theorem` per assertion, explicit hypotheses, every proof `sorry`, every unresolved term a named, marked `axiom` placeholder, plus a ranked list of unverified Mathlib declaration names |
| `mathlib_candidates.json` | the same ranked names, with scores, for the claim and for each unresolved term |
| `distance.json` | the proof-distance profile between the prose and the formal object (axioms / direct / transitive, two placeholder policies) |
| `VERIFICATION.md` | a plain-English note: what got formalized, what is still `sorry` or a placeholder, the Mathlib candidates, how to read the distance, what a human must check |
| `lean_check.log` | the Lean output, when Lean was run |

Deterministic and offline: no model calls, no network, no clock. Same input, same bytes out. Standard-library Python 3.10+;
Lean 4 is optional but needed for the faithful distance (see below).

## The seam it targets

A prose claim usually carries weight because of who said it or where it was printed. Between "the paper says X" and "a
machine has checked X" there is a seam: nobody has pinned down which objects, which hypotheses, and which conclusion the
sentence means. This repo targets that seam. It will not prove your claim and it does not make it true. What it does is
make the claim *machine-checkable*: force it into a form where every hypothesis is an explicit binder, every term the
author left undefined is a named, visible placeholder, every guess the parser made is flagged, and the gap between the
English and the formal object is a number anyone can recompute. A claim that has been through it stops depending on
authority and starts depending on an artifact you can run, diff and argue with.

It sits at the *correspondence* step that the paper below separates from formal correctness: "a proof assistant can
certify that a theorem follows from explicit assumptions, but not that the theorem faithfully expresses the
natural-language claim that motivated it" (Cheung et al., arXiv:2612.02458, §I). This tool produces the candidate formal
statement and measures how much it still leans on undefined terms; a human, or a later tool, judges the correspondence.

## Usage

```
./c2f claim.txt                          # writes ./out/
./c2f claim.txt --out out/ --name Foo    # Lean namespace / file name Foo
./c2f claim.txt --lexicon my.lexicon.json
python -m claim_to_formal claim.txt --out out/
echo "Every integer n is divisible by 1." | ./c2f - --out out/
```

Flags: `--lean auto|off|require` (default `auto`), `--mathlib auto|off` (default `auto`), `--mathlib-k N` (default 20),
`--mathlib-index PATH` / `C2F_MATHLIB_INDEX`, `--imports Mathlib` (comma-separated), `--lake-project DIR` /
`C2F_LAKE_PROJECT`, `--lean-path PATH` / `C2F_LEAN_PATH`; `C2F_LEAN` points at a specific `lean` binary.

### Lean

The Lean step elaborates the stub (sorry allowed) and measures the distance on the elaborated statements. It needs `lean`
(Lean 4.35.0, see `lean-toolchain`) and, for the default `import Mathlib`, Mathlib `v4.35.0` built somewhere:

```
./c2f claim.txt --lake-project /path/to/lake/project/with/mathlib       # uses `lake env lean`
C2F_LEAN_PATH=/pkg/a/.lake/build/lib/lean:/pkg/mathlib/.lake/build/lib/lean ./c2f claim.txt
./c2f claim.txt --imports Lean                                          # core only, no Mathlib
```

* `--lean auto`: use Lean if it can be found; otherwise the run still succeeds, the note says **"not run … must not be
  described as compiling"**, and the distance is a *labelled lexical proxy* (`"faithful": false`), not the
  proof-distance-lean measurement.
* `--lean require`: fail unless the stub elaborated.
* `--lean off`: never run Lean.

### Mathlib declaration lookup

After extraction, the tool ranks real Mathlib declaration names for the claim. The search is lexical BM25 (SQLite FTS5,
Porter stemmer) over declaration names and docstrings. No model is called and the lookup does not use the network.

The index is Mathlib **v4.35.0**, commit `56a005855ea17e0b0958f73ec801ae140b0a1679`, the tag whose `lean-toolchain` is
`leanprover/lean4:v4.35.0`. It is built from the `Mathlib/` sources and shipped at
`claim_to_formal/data/mathlib-v4.35.0.sqlite`. Rebuild with `scripts/build_mathlib_index.py`; the steps, the weights,
and what the parser does not see are in [`docs/MATHLIB_LOOKUP.md`](docs/MATHLIB_LOOKUP.md).

The index has three BM25 columns. Declaration names are weight 5. Docstrings are weight 1. The type
signature (the statement to the right of the colon, with parameters and `[...]` instance arguments removed)
is a third column, also weight 1, so binder boilerplate does not outrank a name. A structure or class
additionally carries the names of the fields declared in its `where` block. `extends` parents are not
elaborated, so inherited fields are not copied.

A small abbreviation table, taken only from Mathlib's naming guide, expands the query before stopwords
are removed. `multiplication` adds `mul`, `product` adds `prod`, `injective` adds `inj`, and the guide's
glosses `bounded exists` / `bounded forall` add `bex` / `ball`. Those atoms are ordinary query tokens, so
a match in the name column scores at the name weight. The guide does not define `cmp`, `dite`, `Comm`, or
`Hom` as those English words, so those pairs are not in the table. Sources and the weight are in
[`docs/MATHLIB_LOOKUP.md`](docs/MATHLIB_LOOKUP.md).

Hits are written to `mathlib_candidates.json` and into the stub as a `C2F MATHLIB CANDIDATES` comment. Every hit is
labelled **unverified**: the name was not elaborated against Mathlib, and the theorems do not use it. Where the lexicon
has no reading, the placeholder `axiom` stays. A candidate is a name to inspect, not a formalization of the claim. If
the index file is missing, the run still succeeds, the note says so, and nothing is added but placeholders.

```
./c2f claim.txt --mathlib off          # skip the lookup
./c2f claim.txt --mathlib-k 10         # how many claim-level names to keep (1–50)
C2F_TEST_LEAN=1 C2F_LAKE_PROJECT=/path/to/mathlib-v4.35.0 ./c2f claim.txt
```

`C2F_TEST_LEAN=1` asks Lean 4.35.0 to `#check` each candidate after `import Mathlib`.
A name is `resolution=verified` only when that check succeeds. Otherwise it stays
unverified. See [`docs/MATHLIB_LOOKUP.md`](docs/MATHLIB_LOOKUP.md).

## Worked example

`examples/bipartite-edge-recovery/`: one claim from *Bipartite Edge Recovery in Formalized Mathematics*
(arXiv:[2612.02458](https://arxiv.org/abs/2612.02458), §V-B, p. 4), quoted verbatim in `SOURCE.md`:

> Our solver approximates this correspondence relation by an asymmetric capacitated assignment: a flagged row may claim a
> second column, while every FL declaration keeps unit capacity across both assignment passes.

```
cd examples/bipartite-edge-recovery
../../c2f claim.txt --out default      --name BipartiteEdgeRecovery
../../c2f claim.txt --out with-context --name BipartiteEdgeRecovery --lexicon context.lexicon.json
```

* Extraction: 3 assertions (a framing clause `A1`, `A2` "a flagged row may claim a second column", `A3` "every FL
  declaration keeps unit capacity across both assignment passes"), 5 low-confidence spans (the anaphor "this", the modal
  "may", the generic "a flagged row", two verbs guessed from their endings), 0 unparsed.
* `default/`: nothing in the default lexicon covers this claim, so all 16 terms are placeholders. Direct distance 0.933
  (strict), 0.000 (matched).
* `with-context/`: after a human wrote the setting into `context.lexicon.json` (rows, columns, passes, `flagged`, one
  reading of unit capacity), 10 placeholders remain and the strict direct distance falls to 0.696. `A3` becomes
  `∀ d p, BER.UnitCapacity d p`, `A2` keeps `may claim` and `second` as placeholders because their meaning is not
  settled by the text.
* Both runs elaborate under Lean 4.35.0 + Mathlib with 0 errors and one `sorry` warning per theorem
  (`lean_check.log`). Nothing is proved. Those directories are the v0.1.0 transcripts, from before declaration lookup.
  A current run adds `mathlib_candidates.json` and a `C2F MATHLIB CANDIDATES` comment. That comment is not part of the
  dependency set, so it does not move the distance.

## Distance, in one paragraph

The measure is the dependency-set Jaccard distance of
[`proof-distance-lean`](https://github.com/HeywoodGeblomi/proof-distance-lean) (after Nikolaou,
[arXiv:2611.31811](https://arxiv.org/abs/2611.31811), §4.3), `d = 1 − |P∩F|/|P∪F|`, not a new metric. F is the set of Lean
constants in the stub's theorem *statements* (direct), their transitive closure, and their axioms (minus `sorryAx`),
computed by Lean with the same functions as `Extract.lean`. P is the set of constants the extracted claim *commits to*
when read through a lexicon (quantifiers → `Exists`/`And`/`Not`, "positive" → `LT.lt`, sorts → `Nat`/`Real`, …), plus a
placeholder key for each term the lexicon cannot resolve. Placeholders are scored two ways: `matched` (shared if both sides
carry the name; ≈0 whenever the stub is faithful to the extraction, so a consistency check) and `strict` (never shared;
falls as real definitions replace placeholders). **Read it as: how much of what the prose names is already a real Lean
dependency.** 0 = the same named things on both sides; 1 = nothing shared. Full definition, the exact prose→set mapping
and what the number is not: [`docs/DISTANCE.md`](docs/DISTANCE.md).

## Output formats

* `extraction.json`: schema `claim-to-formal/extraction/v1`; fields and formula grammar in
  [`docs/EXTRACTION.md`](docs/EXTRACTION.md). Every guess carries a `confidence`; anything below 0.7 is in
  `low_confidence`. Clauses no template matches get `"status": "unparsed"` and are *not* guessed at.
  The Lean file still contains a theorem for that clause, labelled `C2F CANDIDATES ONLY`, whose statement
  is `True` and whose docstring lists the lookup candidates. That theorem is not a formalization.
* `<Name>.lean`: header comment (what is and is not proved), then a `C2F MATHLIB CANDIDATES` block when lookup ran
  (ranked names, status `unverified`), then `namespace <Name>.Placeholder` with one `axiom` per unresolved term
  (docstring starts `C2F PLACEHOLDER`, and may list a few unverified names for that term), then one `theorem` per
  formalized assertion ending in `sorry`. An unparsed assertion gets `theorem <id>_candidates_only : True := by sorry`
  with the label `C2F CANDIDATES ONLY` and the lookup names in the docstring.
* `mathlib_candidates.json`: schema `claim-to-formal/mathlib-candidates/v1`. `status` is `unverified` (index was
  searched; names were not elaborated), `index-missing`, or `off`. `ranked` is the claim-level list. `by_concept` is a
  shorter list per unresolved term.
* `distance.json`: `profile.{axioms,direct_raw,direct,transitive}.{placeholders_matched,placeholders_strict}` with
  sizes and Jaccard distance; `differences` (what is only on one side); `headline`; `faithful`; `lean`.
* `VERIFICATION.md`: sections *The claim*, *At a glance*, *What got formalized*, *Not formalized*, *What is still `sorry` or
  a placeholder*, *Distance*, *What a human must check*.

## Real-paper benchmark

Ten excerpts from four arXiv papers are paired with 15 pinned Lean 4 declarations (7 direct and 3 partial
correspondences). See [eval/real_papers/README.md](eval/real_papers/README.md) for sources and scoring.

```
python scripts/benchmark_real_papers.py
```

The run is offline and uses the default lexicon with Lean disabled. **Every distance below is a lexical proxy**,
not a Lean-elaborated proof distance. "Reference strict" compares the prose with the actual reference declarations.

LEXICAL PROXY - not the proof-distance-lean measurement. Lower distance = more shared named constants.

| Case | Correspondence | Formalized clauses | Placeholders | Stub strict | Stub matched | Reference strict |
|---|---|---:|---:|---:|---:|---:|
| sun-t1 | direct | 1/2 | 9 | 0.900000 | 0.000000 | 1.000000 |
| sun-t2 | direct | 1/1 | 25 | 0.980392 | 0.000000 | 0.967742 |
| sun-t3 | direct | 1/2 | 3 | 0.857143 | 0.000000 | 1.000000 |
| sun-p1 | direct | 1/2 | 6 | 1.000000 | 0.000000 | 1.000000 |
| wei-t12 | direct | 0/2 | 0 | 1.000000 | 1.000000 | 1.000000 |
| wei-l13 | direct | 1/1 | 15 | 0.967742 | 0.000000 | 0.944444 |
| wei-l17 | partial | 1/1 | 6 | 0.923077 | 0.000000 | 0.900000 |
| wei-l18 | direct | 0/1 | 0 | 0.000000 † | 0.000000 † | 1.000000 |
| markov-shi-abstract | partial | 0/1 | 0 | 0.000000 † | 0.000000 † | 0.000000 † |
| aaronson-gottesman-abstract | partial | 1/1 | 15 | 0.933333 | 0.000000 | 1.000000 |
| **All 10 (mean distances)** | | 7/14 | 79 | 0.756169 | 0.100000 | 0.881219 |

† Both dependency sets are empty; the Jaccard convention gives 0. This is not a successful formalization.

| Cross-paired control | Paired reference strict | Cross-paired reference strict | Result |
|---|---:|---:|---|
| sun-t1 → wei-l13 | 1.000000 | 1.000000 | tie |
| sun-t2 → sun-t3 | 0.967742 | 1.000000 | paired lower |
| wei-t12 → sun-t1 | 1.000000 | 1.000000 | tie |
| wei-l18 → sun-t2 | 1.000000 | 1.000000 | tie |

The default parser formalized 7 of 14 clauses and produced 79 placeholders. This small, hand-selected set shows
the limits of the default lexicon: three of four cross-paired controls tie, so the distance does not reliably
identify the corresponding declaration.

## sorry-detect fixtures

`tests/data/sorry_detect_fixtures.json` is a byte-for-byte copy of `matrix/fixtures.json` from
[sorry-detect v0.1.2](https://github.com/HeywoodGeblomi/sorry-detect/tree/80a287772f996eef961200c33584f560fc0dbf55)
(`80a287772f996eef961200c33584f560fc0dbf55`). The file is unchanged from the previous pin, `2a0d477`.
See `tests/data/sorry_detect_fixtures.SOURCE.json`.

## Limitations (read these)

* **Not a theorem prover and not a semantic checker.** Every theorem is `sorry`. A Lean stub that elaborates says the
  statement is well-typed, not that it means what the prose means.
* **Extraction is a small grammar.** It handles the templates in `docs/EXTRACTION.md` and little else: no coreference, no
  scope ambiguity, no sentences with relative clauses beyond `greater than …`, no `at most one`, no definitions by
  example. Unmatched clauses are reported, not guessed. English the templates misread is misread silently if it still
  matches a template; the low-confidence flags are the only warning.
* **Placeholders are uninterpreted `axiom`s.** A theorem about an opaque predicate is true of every reading of it. The
  distance (strict) is high until a human defines them. Mathlib candidates do not replace them.
* **Mathlib candidates are a lexical search, not a semantic match.** They are names and docstring words from Mathlib
  v4.35.0 (`56a005855ea17e0b0958f73ec801ae140b0a1679`), labelled unverified until elaborated. The index does not include
  Lean core declarations that live outside `Mathlib/`, nor elaborator-generated names (`to_additive` twins, unnamed
  instances, many automatic `mk` constructors). See [`docs/MATHLIB_LOOKUP.md`](docs/MATHLIB_LOOKUP.md).
* **The distance cannot see extraction errors** (P and F agree about the same misreading) and **is not the paper's validated
  measure**: the paper's properties P1–P10 were not tested for the prose↔formal use. `transitive` is swamped by shared
  foundations. Do not optimise against it.
* **Distance without Lean is a lexical proxy**, labelled as such.
* The default lexicon is tiny (ℕ ℤ ℚ ℝ ℂ, a few predicates, `≤ < ≥ > = ≠ ∣`). Real domains need a `--lexicon`.
* English only. Modals ("may", "can") are not interpreted; they become opaque predicates and are flagged.
* Tested with Lean 4.35.0 / Mathlib v4.35.0 only. The declaration index is that same Mathlib tag.

## Tests

```
python -m unittest discover -s tests -t .
C2F_TEST_LEAN=1 python -m unittest tests.test_pipeline    # also runs Lean (needs Lean + Mathlib, see above)
```

The default run needs no Lean and no network. It covers extraction templates and flags, stub shape (every theorem `sorry`, placeholders
marked), the Jaccard arithmetic against proof-distance-lean's definition, the prose-side mapping, the Lean-less proxy label,
determinism, the declaration parser, BM25 ranking on a tiny index, unverified candidate comments, the placeholder fallback
when the index is missing or lookup is off, and a check that the package imports no network or model library. The shipped
index is checked for the v4.35.0 pin and for a handful of declarations read off the Mathlib sources while writing the parser.

## Related work

* Cheung, Divan, Perman, Baker, Sottile, Bertozzi, *Bipartite Edge Recovery in Formalized Mathematics*,
  [arXiv:2612.02458](https://arxiv.org/abs/2612.02458): the NL↔FL cross-edge problem; source of the worked example.
* Nikolaou, *How Far Apart Are Two Proofs? Measuring Proof Dissimilarity in a Proof Kernel and in Lean/Mathlib*,
  [arXiv:2611.31811](https://arxiv.org/abs/2611.31811): the distance family; Dependency-Jaccard is §4.3.
* [`HeywoodGeblomi/proof-distance-lean`](https://github.com/HeywoodGeblomi/proof-distance-lean) (private): the Lean
  extractor this repo's `DepSets.lean` is adapted from; plain-English companion
  [`proof-distance-explained`](https://github.com/HeywoodGeblomi/proof-distance-explained).
* [`HeywoodGeblomi/sorry-detect-v0`](https://github.com/HeywoodGeblomi/sorry-detect-v0) (private), `claims/`: the convention
  of keeping a prose claim next to the Lean file that pairs with it, with a `/-! … -/` header saying what is and is not
  proved, uninterpreted hypotheses as labelled `axiom`s, and `#print axioms` as the check. The stub layout follows it.
  Its finding that `#print axioms` is the checker that catches `sorry`/new axioms/`native_decide` is why placeholders are
  `axiom`s that show up there.

MIT licensed (`LICENSE`), as in Heywood's other public repos.
