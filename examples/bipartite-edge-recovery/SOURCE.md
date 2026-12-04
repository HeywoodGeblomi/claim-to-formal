# Source of the worked-example claim

**Paper.** Bockman Cheung, Ryan Divan, Eli Perman, Justin M. Baker, Matthew Sottile, Andrea L. Bertozzi,
*Bipartite Edge Recovery in Formalized Mathematics*, arXiv:[2612.02458](https://arxiv.org/abs/2612.02458) [cs.LG],
v2, 3 Dec 2026 (first submitted 22 Oct 2026 per the arXiv listing).

**Where.** Page 4 of the PDF; Section V "Methods", subsection B "Maximum-Weight Bipartite Matching".

**Quote (verbatim; line breaks of the two-column PDF joined with single spaces):**

> Our solver approximates this correspondence relation by an asymmetric capacitated assignment: a flagged row may claim a second column, while every FL declaration keeps unit capacity across both assignment passes.

The sentence that follows it in the paper, *"Because FL declarations with several NL edges are rare (Table I), unit
column capacity costs little recall."*, is an empirical remark and is **not** part of `claim.txt`.

Context the quote relies on (from the same subsection, not quoted in `claim.txt`): the scores are arranged "in a cost
matrix with one row per NL statement and one column per FL declaration", and, on my reading (the paper does not
say so in that sentence), "this correspondence relation" is the NL-statement → FL-declaration `formalizes` relation of its
bipartite knowledge graph.

**How this was checked.** The PDF `https://arxiv.org/pdf/2612.02458` was downloaded on 2026-12-04
(sha256 `c2829322acae130a9c8f5739c36a089aaeaa3b9faa2b39348dd8d90d1f461ddf`, 10 pages), converted with
`pdftotext -f 4 -l 4`, and `claim.txt` was compared with the extracted text. The PDF itself is not committed.

**Why this claim.** It is a short, self-contained statement of a combinatorial structure (an assignment in which every
column has unit capacity and only flagged rows may take a second column), written in ordinary paper prose, with a
quantifier ("every"), a generic ("a flagged row"), a modal ("may"), an anaphor ("this correspondence relation") and several
undefined terms. That makes it a fair test of what the pipeline can and cannot pin down. It is also the paper's own
account of the very NL-FL cross-edge problem this repo's seam is about.

## The two runs

| directory | command | what it shows |
|---|---|---|
| `default/` | `./c2f claim.txt --out default --name BipartiteEdgeRecovery` | the pipeline as shipped: only generic mathematics is in the lexicon, so every term of the claim is an opaque placeholder |
| `with-context/` | `... --lexicon context.lexicon.json` | the same claim after a human wrote the setting of Sec. V-B into a small lexicon (rows, columns, passes, `flagged`, a reading of "unit capacity"). **`context.lexicon.json` is hand-written, not produced by the pipeline**, and has not been reviewed by the paper's authors. |

Both runs are elaborated by Lean 4.35.0 + Mathlib (`lean_check.log`: 0 errors, one `sorry` warning per theorem).
