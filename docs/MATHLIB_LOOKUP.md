# Mathlib declaration lookup

claim-to-formal turns unresolved prose into placeholder `axiom`s. This step also
names real Mathlib declarations the claim might be talking about. It does not
prove the claim, and it does not replace the placeholders.

## Pin

| | |
|---|---|
| Repository | https://github.com/leanprover-community/mathlib4 |
| Tag | `v4.35.0` |
| Commit | `56a005855ea17e0b0958f73ec801ae140b0a1679` |
| `lean-toolchain` | `leanprover/lean4:v4.35.0` (same as this repo's `lean-toolchain`) |
| Indexed tree | `Mathlib/**/*.lean` only |
| Shipped index | `claim_to_formal/data/mathlib-v4.35.0.sqlite` |

The commit is the tag object returned by the GitHub git refs API for `v4.35.0`.
The checkout's `lean-toolchain` file was checked before the index was built.

## Rebuild

```
curl -L -o mathlib-v4.35.0.tar.gz \
    https://github.com/leanprover-community/mathlib4/archive/refs/tags/v4.35.0.tar.gz
tar -xzf mathlib-v4.35.0.tar.gz
python scripts/build_mathlib_index.py mathlib4-4.35.0
```

The script refuses a tree whose `lean-toolchain` is not `leanprover/lean4:v4.35.0`.
It also refuses to write the index if a fixed list of declarations, read off the
v4.35.0 sources while the parser was written, is missing, or if two `private`
declarations (`Nat.lbp`, `Nat.choose_le_middle_of_le_half_left`) leak in.
That list is not a benchmark. Runtime lookup never downloads anything.

## What is indexed

A source parser walks each file with comments and strings blanked, tracks
`namespace` / `section` / `end` the way Lean 4.35's command elaborator does
(`addScopes`: one scope frame per name component; `end A.B` pops that many
frames when the headers match), and records a declaration as
`currentNamespace ++ shortName`, unless the name starts with `_root_.`.

In a `module` file a declaration is kept only when it is in a `public` section
or marked `public`, and it is dropped when marked `private` or `local`. Kinds
kept: `theorem`, `lemma`, `def`, `abbrev`, `axiom`, `opaque`, `structure`,
`class`, `inductive`, named `instance`, `alias`, structure/class fields, and
inductive constructors written with `|` or `name ::`.

The docstring immediately above a declaration (the `/-- ... -/` comment, with
only attributes between them) is stored, truncated, and indexed.

Not indexed, on purpose:

* Lean core / Init / Prelude. Those sources are not in the Mathlib tree. Many
  `Nat.*` lemmas now live there.
* Names the elaborator creates and that do not occur as syntax: `to_additive`
  siblings, unnamed instances, most automatic structure `mk` constructors,
  derived instances.
* `Archive/` and `Counterexamples/`.
* Declarations inside `example`, and notation / macro / syntax commands.

A name in the index is a name that occurs in the pinned sources. It has not
been checked by elaborating this environment.

## Search

SQLite FTS5, tokenizer `porter unicode61`. Each declaration is four fields:

* `search_name`, weight **5**: the fully qualified name, split on `.`, `_`,
  and camelCase (`hasFDerivAt` → `has`, `f`, `deriv`, `at`).
* `search_doc`, weight **1**: the docstring (first 1200 characters) plus the
  module path with the leading `Mathlib.` removed.
* `search_ref`, weight **0.75** (below the docstring): when a declaration's
  own docstring is empty, tokens from the docstrings of definitions it names.
  The names are read from the declaration header, including parameters to the
  left of the colon, so a binder such as `(F : Sheaf J (Type v))` is visible.
  A section variable is included too: `variable (J : GrothendieckTopology C)`
  contributes `GrothendieckTopology` when the header mentions `J`. Only `def`,
  `abbrev`, `structure`, `class` and `inductive` contribute. A dotted name must
  match a fully qualified name. A bare name is used when exactly one such
  declaration has that final component, or when exactly one of several shares a
  strictly longer namespace prefix with the referrer. Otherwise the name is
  skipped. At most eight referenced docstrings are copied and cut at 4000
  characters, then the first 40 tokens are kept and the field is padded to 40
  tokens so BM25's length term does not prefer a shorter borrow. Nothing is
  paraphrased: the text is the referenced
  docstring. `cmpUsing_eq_eq` therefore carries the docstring of `cmpUsing`,
  and `CategoryTheory.GrothendieckTopology.yonedaEquiv_symm_map` carries the
  docstring of `CategoryTheory.Sheaf` and of `GrothendieckTopology`. A
  declaration that already has a docstring gets an empty `search_ref`.
  Declaration names keep non-ASCII letters, so `Sheaf.ΓNatIsoLim` is not stored
  as `Sheaf` and does not replace the `abbrev Sheaf` docstring.
* `search_sig`, weight **1** (the same as the docstring, not higher): the
  type signature. Parameters and instance arguments to the left of the colon
  are dropped, following the style guide's preference for hypotheses left of
  the colon, and any remaining `[...]` group is dropped so a repeated
  typeclass does not amplify a generic word. What remains is the statement.
  For a `structure` or `class`, the names of the fields written in the `where`
  block are appended, and an `extends` clause is kept. Inherited fields of the
  parent are not recovered, because that would require elaboration.
  `LieRinehartAlgebra.Hom` therefore carries `map_smul_apply'` and `apply_lie'`,
  which are the fields in its `where` block. `anchor` is a separate definition,
  not a field of `Hom`, so it is not copied onto the structure.

Name weight 5 and docstring weight 1 are unchanged. The signature weight was
re-checked on the dev split in `eval/DEV_SPLIT.md` (seed `20261208`, 40
natural-language rows, disjoint from the held-out ids). Among 0, 0.25, 0.5
and 1, hit@5 was highest at 1 (15/40), so the weight stays **1**.

The referenced-docstring weight and length were chosen later, on the 120-row
split in `eval/DEV_SPLIT.md`, after the signature weight was frozen. The rule
was maximum MRR among settings whose hit@1 did not fall below the
no-propagation baseline on the same index. The chosen setting is weight
**0.75** with the borrowed field padded to 40 tokens (MRR 0.339703, hit@1
30/120; that index's baseline hit@1 was 11/120).

Accents are stripped before indexing and before the query (`Fréchet` and
`frechet` meet). Porter stemming is left to FTS5, so `derivatives` and
`derivative` share a stem. The query is an OR of the distinct content tokens
of the claim, in first-seen order, capped at 64. Tokens of length 1 and a
fixed English stopword list (including the FTS operators `AND` / `OR` / `NOT`
/ `NEAR`) are dropped. Stopwords and the weights were chosen as ordinary
retrieval defaults. They were not fitted to LeanExplore Bench, and not to the
held-out 20 queries in particular.

### Naming-guide abbreviations

Before stopwords are removed, phrases from Mathlib's naming guide are expanded
and the Lean name atom is added to the query. The match is query-side: the
atom is just another query term, so if it occurs in the declaration name it
scores at weight 5. Expanding on the index instead would duplicate every
synonym onto every declaration, and would not see a phrase made of stopwords.

The table is `claim_to_formal/naming.py`. Every entry cites:

<https://github.com/leanprover-community/mathlib-landing/blob/a5e3090b50b79cd15ab8074d93b65fdae25f2ec1/community/templates/contribute/naming.md>

(`a5e3090b50b79cd15ab8074d93b65fdae25f2ec1`; the naming page was last edited in
`37d0a511204d2f96eb88784d1e4e33acfd145cf2` and is unchanged at the pin).

| query phrase | atom added | where the guide says so |
|---|---|---|
| bounded exists | `bex` | Logic table, ∃: "`bex` stands for bounded exists" |
| bounded forall | `ball` | Logic table, ∀: "`ball` stands for bounded forall" |
| injective | `inj` | Axiomatic descriptions: `inj` (injective) |
| multiplication | `mul` | Algebra table: `*` is named `mul`, glossed as multiplication on `mul_left_cancel` |
| product | `prod` | Algebra table: `∏` (`\prod`) is named `prod` |

The same file lists the rest of the symbol dictionary (including `•` named
`smul`) without an English phrase, because the guide does not give one.
`cmp`, `dite`, `Comm`, and `Hom` are not defined there as comparison,
dependent if-then-else, commutative, or morphism, so they are not entries.
A trailing `s` on the last word of a phrase (`products`) is accepted; nothing
else is inflected.

The score reported to users is `-bm25(...)`, so a larger score is a stronger
lexical match. Ties break by fully qualified name, so the order is
deterministic.

The claim-level list is the ranking (`--mathlib-k`, default 20, at most 50).
Each unresolved term is also searched on its own and up to 5 names are
attached to that placeholder. The placeholder `axiom` is still what the
theorem uses.

## Honesty

`mathlib_candidates.json` uses schema `claim-to-formal/mathlib-candidates/v1`.

| `status` | meaning |
|---|---|
| `unverified` | the index was searched; names were **not** elaborated against Mathlib |
| `index-missing` | no index file; ranked list empty; placeholders only |
| `off` | `--mathlib off` |

`unverified` is the status whenever the tool itself found the names. Matching
an entry in this index is not elaboration, and it is not a claim that the
declaration states the prose. The verification note says the same thing. The
candidate comment is ignored by the lexical distance proxy (it is stripped
with other block comments, and the claim-level list sits before
`end Placeholder`).

A single candidate is marked `resolution=verified` only when `C2F_TEST_LEAN=1`
and `#check <name>` succeeds after `import Mathlib` on Lean 4.35.0 (the pin
in `lean-toolchain`). The check uses `C2F_LAKE_PROJECT` or `C2F_LEAN_PATH` /
`LEAN_PATH` the same way the distance step does. Without the flag, or if
`lean` or Mathlib is missing, or if the Lean version is not 4.35.0, the
candidate stays `unverified`. Resolving a name does not mean the declaration
states the prose.

To run the check locally you need Lean 4.35.0 and Mathlib v4.35.0:

```
elan toolchain install leanprover/lean4:v4.35.0
# Lake project with require mathlib from git ".../mathlib4" @ "v4.35.0"
lake exe cache get
C2F_TEST_LEAN=1 C2F_LAKE_PROJECT=/path/to/that/project ./c2f claim.txt --out out/
```

## Dev rows

Weights and the parser were not adjusted against the held-out 20, and they
were not adjusted after the sanity check below either.

The check used other natural-language rows of LeanExplore Bench
(`queries/test.jsonl` at Hugging Face commit `b57a1b2d`, `bucket == "natural language"`),
file order, skipping every id in the held-out 20. That is the next five rows:

| id | form |
|---|---|
| `07f9f60a10db` | prose+names |
| `08191c9b3748` | prose |
| `084bc21cf8fb` | prose |
| `0872a1499d6b` | prose+names |
| `089265236bbb` | prose |

Expected answers for these rows were not read and were not used to change the
ranker. The check was only that the top names were about the same subject as
the sentence (Hopf algebra, functor arguments, generalized eigenspaces, right
exact functors) rather than empty or unrelated. One prose query about a
product measure on finite types was pulled toward iterated wreath products by
the shared words "product" and "iterated"; that miss was left as is.
