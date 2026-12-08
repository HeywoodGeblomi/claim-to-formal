# Dev split for weight choices

Natural-language rows of LeanExplore Bench `queries/test.jsonl` (Hugging Face
`project-numina/lean-explore-bench`, commit `b57a1b2d03d9f1b6737fe1893299ac6b2d5c1962`).

Rule, fixed before the sweep:

1. Keep rows with `bucket == "natural language"`.
2. Sort by `id`.
3. Drop every id in `excluded_ids` (the 20 held-out ids). The held-out queries and labels are not in this file.
4. Draw 40 rows with `random.Random(20261208).sample`, then sort that draw by `id`.

The draw is 40 ids. The pool after the exclusion had 620 rows. Ids, queries, and expected names are in `dev_nl.json`.

Metric, fixed before the sweep: **hit@5**, the fraction of dev rows where any listed expected name is in the top 5. Tiebreak **hit@20**. If those still tie, pick the smaller weight. Name weight stays 5. Docstring weight stays 1.

Signature-column sweep on this split only:

| `search_sig` weight | hit@1 | hit@5 | hit@20 |
|---|---|---|---|
| 0 | 6/40 | 13/40 | 19/40 |
| 0.25 | 6/40 | 13/40 | 21/40 |
| 0.5 | 7/40 | 14/40 | 22/40 |
| 1 | 7/40 | 15/40 | 22/40 |

hit@5 is highest at 1 (15/40). hit@20 at 1 ties 0.5 (22/40), so hit@5 selects **1**. That was already the shipped weight, so the constant stays `1.0`.
