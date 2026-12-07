# Distance: how prose is mapped to a dependency set

This repo does **not** introduce a new metric. It reuses the one in
[`HeywoodGeblomi/proof-distance-lean`](https://github.com/HeywoodGeblomi/proof-distance-lean) (private; its plain-English
companion is [`proof-distance-explained`](https://github.com/HeywoodGeblomi/proof-distance-explained)), which in turn
follows Nikolaou, *How Far Apart Are Two Proofs? Measuring Proof Dissimilarity in a Proof Kernel and in Lean/Mathlib*,
[arXiv:2611.31811](https://arxiv.org/abs/2611.31811), §4.3 "Dependency-Jaccard": *the Jaccard distance between the
transitive dependency closures (lemmas plus foundation nodes)*.

## What proof-distance-lean computes

For two Lean proofs A and B of one theorem, `Extract.lean` builds three constant sets per proof and reports
`d = 1 − |A∩B| / |A∪B|` for each (0 when both are empty):

| set | definition in `Extract.lean` |
|---|---|
| axioms | `collectAxioms` of the theorem |
| direct | `Expr.getUsedConstants` of the proof **value** |
| transitive | closure of the direct constants over the **type and value** of every constant reached (down to core Lean) |

It is reported as a profile, never as one number: on the same pair the three can disagree wildly (their README: 0.28 / 0.95
for direct, 0.0005 for transitive), which is the paper's advice to report a profile.

## What changes when one side is prose

Prose has no proof term, no kernel and no constants. So the "proof of the theorem" on side A is replaced by the
*claim*, and the question becomes: **do the prose and the formal statement depend on the same named things?**

* **Side F (formal)**: the generated stub's theorems. Because the proofs are `sorry` (they carry no information), the
  sets are taken from each theorem's **statement** (its type), not its value. `direct` = `Expr.getUsedConstants` of the
  statement types, unioned over the stub's theorems. `transitive` = the *same* `closure` function as `Extract.lean`,
  started from those constants. `axioms` = `collectAxioms`, **minus `sorryAx`** (reported separately as
  `sorry_ax_in_formal_axioms`). The code is `claim_to_formal/lean/DepSets.lean`, adapted line-for-line from `Extract.lean`;
  Lean computes it on the elaborated stub.
* **Side P (prose)**: the set of Lean constants the *extracted claim commits to*, read through the lexicon
  (`claim_to_formal/lexicon.json`, plus any `--lexicon` file). It is built from the extraction JSON, **not** from the
  generated Lean text:
  1. each quantifier/connective contributes the constant it elaborates to: `exists` → `Exists`, unique → `ExistsUnique`,
     `no` → `Not`+`Exists`, `and` → `And`, negation → `Not`; `∀` and `→` are binders, so they contribute nothing (in Lean
     they are `Pi`, not constants);
  2. each atom resolved by the lexicon contributes the constants listed for that phrase (e.g. "positive" → `LT.lt`,
     `OfNat.ofNat`; "prime" → `Nat.Prime`); numerals contribute `OfNat.ofNat`, arithmetic symbols their `HAdd.hAdd`-style
     operators;
  3. each quantified variable contributes its sort (`Nat`, `Real`, …);
  4. each term the lexicon cannot resolve contributes a **placeholder key** (`placeholder:<name>`);
  5. a raw-text scan adds the constants of every lexicon phrase that occurs anywhere in the claim, independently of the
     parser; for a clause the parser could not handle (status `unparsed`) the scan also adds quantifier words. So
     content the parser dropped is **not free**: it stays on side P and is missing on side F;
  6. `transitive` and `axioms` for P apply the *same* `closure` / `collectAxioms` functions, inside Lean, to the resolved
     constants of P (checked to exist in the environment; a lexicon name that does not exist is reported under
     `prose_constants_missing_in_env` and dropped).

## Placeholders: two policies, both reported

A placeholder is a prose term that exists on both sides only as a name. Two readings of "shared":

* `placeholders_matched`: the term counts as shared if prose and formal object both carry it. Near 0 by construction when
  the stub is faithful to the extraction; it works as a consistency check (a dropped hypothesis or a changed relation shows
  up) and nothing more.
* `placeholders_strict`: an undefined term **never** counts as shared, because it is not a real dependency yet. This is the
  informative number: it falls as placeholders are replaced by real definitions and Mathlib constants.

The headline reported by the CLI is `direct` + `strict`.

## The instance filter

`direct_raw` is `Extract.lean`'s direct set verbatim. `direct` additionally drops constants Lean registers as typeclass
instances (`Meta.instanceExtension`): elaboration inserts them, no prose mentions them, and proof-distance-lean calls the
same effect "bureaucracy". This is a stated normalization, not a different metric; both rows are reported.

## Output

`distance.json` holds, per measure, both policies' `|P|, |F|, |P∩F|, |P∪F|, |PΔF|` and the Jaccard distance, the
`only_in_prose` / `only_in_formal` lists (capped at 200 for `transitive`), the Lean version, and whether the measurement
was done by Lean (`"faithful": true`).

## No Lean? A labelled proxy, not the measurement

Without Lean the pipeline still runs, but F can only be read off the stub's text (symbols and `Placeholder.*` names). That
is reported as `"faithful": false`, method `LEXICAL PROXY`, with only a `direct` row, and the verification note says so.
Do not quote it as the proof-distance-lean measurement. The scan reads the text after `end Placeholder` and drops
block comments, so a `C2F MATHLIB CANDIDATES` list is not a formal dependency.

## What the number is not

* It is not the paper's validated measure. The paper's properties P1–P10 (§5) were **not** tested for this use, and the
  paper's closure is over lemmas plus foundation nodes, ours over Lean constants (as in proof-distance-lean, which makes
  the same caveat).
* It does not say whether the Lean statement means what the prose means. It measures overlap of named dependencies. Two
  statements with identical constants can differ (swapped arguments, a different binder order).
* It cannot see extraction errors: if the parser misreads the English, P and F agree about the misreading.
* `transitive` is dominated by thousands of shared core/Mathlib constants and is near 0 whenever the same foundations are
  used. This is the granularity effect proof-distance-lean documents, not evidence of faithfulness.
* Goodhart: do not optimise a stub against this number (paper §9.6, as noted in proof-distance-lean).
