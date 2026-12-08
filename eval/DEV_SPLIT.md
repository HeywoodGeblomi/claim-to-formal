# Dev split for weight choices

Natural-language rows of LeanExplore Bench `queries/test.jsonl` (Hugging Face
`project-numina/lean-explore-bench`, commit `b57a1b2d03d9f1b6737fe1893299ac6b2d5c1962`).

Rule, fixed before the sweep:

1. Keep rows with `bucket == "natural language"`.
2. Sort by `id`.
3. Drop every id in `excluded_ids` (the 20 held-out ids). The held-out queries and labels are not in this file.
4. Draw 40 rows with `random.Random(20261208).sample`, then sort that draw by `id`.

The first draw is 40 ids (seed `20261208`). The pool after the exclusion had 620 rows. Those 40 stay. From the 580 rows still left, `random.Random(20261209).sample` draws 80 more. The union is 120 ids, sorted by id. Ids, queries, and expected names are in `dev_nl.json`.

The signature-weight metric below was fixed before that sweep, on the original 40 only: **hit@5**, then **hit@20**, then the smaller weight. Name weight stays 5. Docstring weight stays 1. The extra 80 rows were not used to choose the signature weight.

Signature-column sweep on this split only:

| `search_sig` weight | hit@1 | hit@5 | hit@20 |
|---|---|---|---|
| 0 | 6/40 | 13/40 | 19/40 |
| 0.25 | 6/40 | 13/40 | 21/40 |
| 0.5 | 7/40 | 14/40 | 22/40 |
| 1 | 7/40 | 15/40 | 22/40 |

hit@5 is highest at 1 (15/40). hit@20 at 1 ties 0.5 (22/40), so hit@5 selects **1**. That was already the shipped weight, so the constant stays `1.0`.

Referenced-docstring rule, fixed before the sweep on the 120-row split. Signature weight held at 1. Name weight 5. Docstring weight 1. Naming expansion on.

**MRR** is the mean of `1/rank` of the best expected name. Rank cutoff 1000; a miss is 0. The no-propagation baseline turns the referenced column off (`use_ref` false) on the same index. A setting is eligible only when its hit@1 is at least that baseline. Among eligible settings, pick the highest MRR. Ties break by higher hit@5, then the smaller weight, then the tighter length cap. If no positive-weight setting is eligible and better on MRR than the baseline, the column stays off.

SQLite 3.45.1 FTS5 hardcodes BM25 `b = 0.75`. The length control available for one column is a cap on the borrowed tokens, which bounds that column's document length. Caps swept: 16, 40, 80, and 200 tokens, plus the previous 1500-character cut with no token cap. An equal-length variant pads every non-empty borrowed field to 40 tokens with a non-query token, so the length term no longer distinguishes those fields (the `b → 0` case for that column). Weights swept: 0.1, 0.25, 0.5, 0.75, and 1. Weight 0 in the table is the column turned off on that same index. Turning the column off does not reproduce one shared baseline, because the borrowed tokens still sit in the FTS table; eligibility uses each index's own off row.

| length | weight | hit@1 | hit@5 | hit@20 | MRR |
|---|---|---|---|---|---|
| 1500 characters | off | 12/120 | 24/120 | 47/120 | 0.162726 |
| 1500 characters | 0.1 | 22/120 | 43/120 | 75/120 | 0.284564 |
| 1500 characters | 0.25 | 25/120 | 45/120 | 78/120 | 0.305380 |
| 1500 characters | 0.5 | 28/120 | 48/120 | 78/120 | 0.324596 |
| 1500 characters | 0.75 | 29/120 | 51/120 | 82/120 | 0.331099 |
| 1500 characters | 1 | 28/120 | 50/120 | 81/120 | 0.329339 |
| 16 tokens | off | 14/120 | 33/120 | 57/120 | 0.201129 |
| 16 tokens | 0.1 | 28/120 | 51/120 | 74/120 | 0.324326 |
| 16 tokens | 0.25 | 27/120 | 53/120 | 74/120 | 0.325335 |
| 16 tokens | 0.5 | 25/120 | 55/120 | 77/120 | 0.320685 |
| 16 tokens | 0.75 | 26/120 | 57/120 | 78/120 | 0.326834 |
| 16 tokens | 1 | 26/120 | 55/120 | 78/120 | 0.327314 |
| 40 tokens | off | 14/120 | 29/120 | 51/120 | 0.183340 |
| 40 tokens | 0.1 | 25/120 | 45/120 | 74/120 | 0.302512 |
| 40 tokens | 0.25 | 26/120 | 48/120 | 77/120 | 0.313180 |
| 40 tokens | 0.5 | 28/120 | 49/120 | 81/120 | 0.331926 |
| 40 tokens | 0.75 | 29/120 | 51/120 | 80/120 | 0.331253 |
| 40 tokens | 1 | 29/120 | 50/120 | 81/120 | 0.331715 |
| 80 tokens | off | 12/120 | 24/120 | 48/120 | 0.164294 |
| 80 tokens | 0.1 | 22/120 | 43/120 | 75/120 | 0.285946 |
| 80 tokens | 0.25 | 24/120 | 46/120 | 76/120 | 0.302697 |
| 80 tokens | 0.5 | 26/120 | 49/120 | 80/120 | 0.316437 |
| 80 tokens | 0.75 | 28/120 | 51/120 | 83/120 | 0.328499 |
| 80 tokens | 1 | 27/120 | 51/120 | 82/120 | 0.323264 |
| 200 tokens | off | 12/120 | 24/120 | 47/120 | 0.162974 |
| 200 tokens | 0.1 | 22/120 | 43/120 | 75/120 | 0.284387 |
| 200 tokens | 0.25 | 25/120 | 45/120 | 78/120 | 0.305660 |
| 200 tokens | 0.5 | 28/120 | 48/120 | 78/120 | 0.324714 |
| 200 tokens | 0.75 | 29/120 | 51/120 | 82/120 | 0.331546 |
| 200 tokens | 1 | 28/120 | 50/120 | 81/120 | 0.329754 |
| 40 tokens, equal length | off | 11/120 | 25/120 | 47/120 | 0.154929 |
| 40 tokens, equal length | 0.1 | 25/120 | 45/120 | 74/120 | 0.304487 |
| 40 tokens, equal length | 0.25 | 28/120 | 48/120 | 77/120 | 0.321593 |
| 40 tokens, equal length | 0.5 | 28/120 | 47/120 | 81/120 | 0.326874 |
| 40 tokens, equal length | 0.75 | 30/120 | 48/120 | 81/120 | 0.339703 |
| 40 tokens, equal length | 1 | 28/120 | 50/120 | 80/120 | 0.328063 |

Every positive weight is above its own off row on hit@1. The highest MRR is **0.339703**, at weight 0.75 with the 40-token equal-length field (hit@1 30/120, against that index's off row of 11/120). That is the shipped setting. `REF_WEIGHT` is `0.75`.
