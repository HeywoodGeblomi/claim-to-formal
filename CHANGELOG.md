# Changelog

## Unreleased — prepared for release tag v0.2

- Added an offline real-paper benchmark: 10 excerpts from 4 arXiv papers paired with 15 pinned Lean 4 declarations
  (7 direct and 3 partial correspondences), plus 4 cross-paired controls.
  Run it with `python scripts/benchmark_real_papers.py`; CI runs it as well.
- Observed results: 7/14 clauses formalized, 7/14 unparsed, 79 placeholders.
  Mean lexical-proxy distances: stub strict 0.756169, stub matched 0.100000, reference strict 0.881219.
  These are lexical proxies, not Lean-elaborated distances. Two stub comparisons and one reference comparison
  score 0 because both sets are empty. Three of the four controls tie.
- Moved the `sorry-detect` fixture pin from `2a0d4770ac1fff6ffab41c230196308e7877a799` to `v0.1.2`
  (`80a287772f996eef961200c33584f560fc0dbf55`). The only vendored file, `matrix/fixtures.json`, is byte-identical
  at both commits (SHA-256 `1ef5650afe719ba47bddad9e5e10091b8eda7c2a631b44f3fc20ab61b4d53292`);
  the 31 files in the six fixture directories it references are also unchanged.
- Kept the Python package version at 0.3.0. It was already 0.3.0 at the `v0.1` release tag, so changing it to
  0.2.0 would be a downgrade.
