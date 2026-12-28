# Real-paper prose-to-declaration benchmark

Ten short excerpts from four arXiv papers, paired with 15 Lean 4 theorem declarations at pinned commits.
Seven pairings are labelled **direct** and three **partial**. These labels are manual judgments made by comparing
the paper text with the Lean statements; they are not machine-checked equivalences.

`cases.json` stores each excerpt, its location, the reference signatures, and SHA-256 hashes.
`expected.json` stores the complete expected result.

## Run

From the repository root (Python 3.10+, standard library only):

```
python scripts/benchmark_real_papers.py
python scripts/benchmark_real_papers.py --json --out out/real-papers
python -m unittest tests.test_real_papers -v
```

The command exits 0 when the result matches `expected.json`, 1 when it differs, and 2 on invalid input or another error.
It uses the default lexicon and the shipped Mathlib index, with Lean disabled. It does not use the network.

To check the stored Lean excerpts against a local checkout at the pinned commit:

```
python scripts/benchmark_real_papers.py --verify-source HeywoodGeblomi/qwe-lean=/path/to/qwe-lean
```

## Sources

- Shaotong Sun, *Linear-Attention Transformers Are Turing Complete: A Machine-Checked Proof in Lean 4*, [arXiv:2612.39772v1](https://arxiv.org/abs/2612.39772v1).
- Fuchuan Wei, Zhengyi Han, Austin Yubo He, Zimu Li, Zi-Wen Liu, *Theory of low-weight quantum codes*, [arXiv:2601.19848v2](https://arxiv.org/abs/2601.19848v2).
- Igor L. Markov, Yaoyun Shi, *Simulating quantum computation by contracting tensor networks*, [arXiv:quant-ph/0511069v7](https://arxiv.org/abs/quant-ph/0511069v7).
- Scott Aaronson, Daniel Gottesman, *Improved Simulation of Stabilizer Circuits*, [arXiv:quant-ph/0406196v5](https://arxiv.org/abs/quant-ph/0406196v5).

| Case | Paper location | Reference Lean declaration(s) | Correspondence |
|---|---|---|---|
| sun-t1 | [arXiv:2612.39772v1](https://arxiv.org/abs/2612.39772v1), Theorem 1, PDF p. 8 | [`LinAttnTC.D5`](https://github.com/sauceeeeage/linearTransformer_turingCompleteness/blob/59270549521095d01fa71e21f858f9300bc19fa6/Minsky/Unconditional.lean#L23), [`LinAttnTC.D5_delta`](https://github.com/sauceeeeage/linearTransformer_turingCompleteness/blob/59270549521095d01fa71e21f858f9300bc19fa6/Minsky/Unconditional.lean#L27), [`LinAttnTC.D5_normalized`](https://github.com/sauceeeeage/linearTransformer_turingCompleteness/blob/59270549521095d01fa71e21f858f9300bc19fa6/Minsky/Unconditional.lean#L31) | direct |
| sun-t2 | [arXiv:2612.39772v1](https://arxiv.org/abs/2612.39772v1), Theorem 2, PDF p. 8 | [`LinAttnTC.D6`](https://github.com/sauceeeeage/linearTransformer_turingCompleteness/blob/59270549521095d01fa71e21f858f9300bc19fa6/Minsky/Unconditional.lean#L36), [`LinAttnTC.D6_delta`](https://github.com/sauceeeeage/linearTransformer_turingCompleteness/blob/59270549521095d01fa71e21f858f9300bc19fa6/Minsky/Unconditional.lean#L46), [`LinAttnTC.D6_normalized`](https://github.com/sauceeeeage/linearTransformer_turingCompleteness/blob/59270549521095d01fa71e21f858f9300bc19fa6/Minsky/Unconditional.lean#L56) | direct |
| sun-t3 | [arXiv:2612.39772v1](https://arxiv.org/abs/2612.39772v1), Theorem 3, PDF p. 8 | [`Minsky.minskyUniversality`](https://github.com/sauceeeeage/linearTransformer_turingCompleteness/blob/59270549521095d01fa71e21f858f9300bc19fa6/Minsky/Universality.lean#L152) | direct |
| sun-p1 | [arXiv:2612.39772v1](https://arxiv.org/abs/2612.39772v1), Proposition 1, PDF p. 8 | [`LinAttnTC.Statements.D2`](https://github.com/sauceeeeage/linearTransformer_turingCompleteness/blob/59270549521095d01fa71e21f858f9300bc19fa6/LinAttnTC/Statements.lean#L123) | direct |
| wei-t12 | [arXiv:2601.19848v2](https://arxiv.org/abs/2601.19848v2), Theorem 12, PDF p. 14 | [`QWE.weight3_characterization`](https://github.com/HeywoodGeblomi/qwe-lean/blob/591e4dc61cce764a11eb866788e2aad355b6e2e7/QWE/Weight3.lean#L69), [`QWE.weight3_rate`](https://github.com/HeywoodGeblomi/qwe-lean/blob/591e4dc61cce764a11eb866788e2aad355b6e2e7/QWE/Weight3.lean#L75) | direct |
| wei-l13 | [arXiv:2601.19848v2](https://arxiv.org/abs/2601.19848v2), Lemma 13, PDF p. 14 | [`QWE.weight3_distance_le_two`](https://github.com/HeywoodGeblomi/qwe-lean/blob/591e4dc61cce764a11eb866788e2aad355b6e2e7/QWE/Weight3.lean#L63) | direct |
| wei-l17 | [arXiv:2601.19848v2](https://arxiv.org/abs/2601.19848v2), Lemma 17, PDF p. 16 | [`QWE.lemma17_arith`](https://github.com/HeywoodGeblomi/qwe-lean/blob/591e4dc61cce764a11eb866788e2aad355b6e2e7/QWE/Weight3.lean#L32) | partial |
| wei-l18 | [arXiv:2601.19848v2](https://arxiv.org/abs/2601.19848v2), Lemma 18, PDF p. 17 | [`QWE.Code412.exists_412_weight3`](https://github.com/HeywoodGeblomi/qwe-lean/blob/591e4dc61cce764a11eb866788e2aad355b6e2e7/QWE/Examples/Code412.lean#L63) | direct |
| markov-shi-abstract | [arXiv:quant-ph/0511069v7](https://arxiv.org/abs/quant-ph/0511069v7), Abstract | [`PvsBQP.TreewidthUniform.treewidth_in_uniformP`](https://github.com/HeywoodGeblomi/p-equals-bqp/blob/9d1f795b26b92653764e41c2e4667cd115a0313c/TreewidthUniform.lean#L14263) | partial |
| aaronson-gottesman-abstract | [arXiv:quant-ph/0406196v5](https://arxiv.org/abs/quant-ph/0406196v5), Abstract | [`PvsBQP.CliffordUniform.toffoliFree_in_uniformP`](https://github.com/HeywoodGeblomi/p-equals-bqp/blob/9d1f795b26b92653764e41c2e4667cd115a0313c/CliffordUniform.lean#L806) | partial |

The excerpts preserve the source text, with line breaks and repeated whitespace collapsed. PDF excerpts retain
the text extractor's rendering of subscripts and superscripts; abstract excerpts retain the arXiv metadata's LaTeX.
Only short excerpts are stored, not the papers or the full Lean files.

- **sun-t1**: The paper names all three declarations in the Theorem 1 heading. Each covers one attention type.
- **sun-t2**: The paper names all three declarations in the Theorem 2 heading. The PDF text extraction renders the superscript in the unary prompt as 'an'.
- **sun-t3**: The paper names Minsky.minskyUniversality in the Theorem 3 heading.
- **sun-p1**: The paper labels this proposition D2; the stored declaration is the restatement in LinAttnTC/Statements.lean.
- **wei-t12**: The first declaration states d = 2 and the equivalent integer rate bound 4k ≤ n; the second states the rational rate bound.
- **wei-l13**: The Lean docstring identifies this declaration as Lemma 13.
- **wei-l17**: The Lean declaration is only the arithmetic core of Lemma 17 and takes the incidence-counting relations as hypotheses. The PDF text extraction renders the subscript as n0.
- **wei-l18**: The declaration exhibits the [[4, 1, 2; 3]] code used in the paper's proof of Lemma 18.
- **markov-shi-abstract**: Related result only: the Lean theorem concerns decision languages of P-uniform polynomial-size LogTreewidth families. It does not state the paper's graph-treewidth bound or its runtime expression.
- **aaronson-gottesman-abstract**: Related result only: the Lean theorem concerns decision languages of P-uniform polynomial-size Toffoli-free {X, CNOT, H} families, not the paper's full set of stabilizer circuits.

## Scoring

Both comparisons use the existing Jaccard distance, `1 − |P ∩ F| / |P ∪ F|` (see [DISTANCE.md](../../docs/DISTANCE.md)).
Lower means more shared named constants.

- **Stub strict / stub matched**: the unchanged `claim-to-formal` pipeline, comparing the prose with the Lean stub it generates.
- **Reference strict**: the same prose-side set compared with the union of the actual reference theorem statements.
  The reference set is read with the pipeline's existing lexical scanner, after removing the theorem name,
  normalizing `ℕ ℤ ℚ ℝ ℂ` to `Nat Int Rat Real Complex`, and ignoring Lean's `=>` arrow.
  Section-level `variable` declarations needed by a statement are included. Proofs and definitions referenced by
  the statement are not expanded.
- **Cross-paired controls**: four claims are also compared with reference declarations from a different case.

All of these are **lexical proxies** (`faithful: false`), not Lean-elaborated proof distances.

## Results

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

## Limitations

- This is a small, hand-selected regression set, not a held-out or representative sample. It records a baseline
  for the default tool; the extraction and scoring code were not tuned to these cases.
- The default lexicon covers only generic mathematics. Domain-specific definitions are not unfolded, so most
  reference distances are at or near 1, and three of the four cross-paired controls tie. These distances do not
  reliably distinguish corresponding declarations from unrelated ones.
- Two stub comparisons and one reference comparison have two empty sets. Their distance is 0 by convention,
  which lowers the reported means and does not indicate a good formalization.
- The offline tests check internal hashes and reproducibility. They cannot independently establish that an excerpt
  came from the cited paper or repository; use `--verify-source` for the Lean files.
- The benchmark does not compile the reference declarations or replay their proofs. The generated stubs all end in `sorry`.
