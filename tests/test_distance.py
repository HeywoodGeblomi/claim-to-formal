import unittest

from claim_to_formal import distance, lexicon, names, lean_gen
from claim_to_formal.extract import extract

LEX = lexicon.load()


class JaccardTests(unittest.TestCase):
    def test_matches_extract_lean_definition(self):
        # numbers from proof-distance-lean's README: |A|=46 |B|=35 |A∩B|=34 -> d = 1 - 34/47 = 0.277
        a = {f"a{i}" for i in range(46)}
        b = set(list(a)[:34]) | {f"b{i}" for i in range(1)}
        r = distance.jaccard(a, b)
        self.assertEqual((r["size_prose"], r["size_formal"], r["intersection"]), (46, 35, 34))
        self.assertAlmostEqual(r["jaccard_distance"], 1 - 34 / 47, places=6)

    def test_identical_and_disjoint_and_empty(self):
        self.assertEqual(distance.jaccard({"x"}, {"x"})["jaccard_distance"], 0.0)
        self.assertEqual(distance.jaccard({"x"}, {"y"})["jaccard_distance"], 1.0)
        self.assertEqual(distance.jaccard(set(), set())["jaccard_distance"], 0.0)

    def test_symmetric(self):
        a, b = {"p", "q", "r"}, {"q", "s"}
        self.assertEqual(distance.jaccard(a, b), {**distance.jaccard(b, a), "size_prose": 3, "size_formal": 2})


class ProseSetTests(unittest.TestCase):
    def test_resolved_claim_has_no_placeholders(self):
        r = extract("Let x be a real number. If x is positive, then x ≤ x + 1.", LEX)
        P = distance.prose_sets(r, LEX, names.assign(r))
        self.assertEqual(P["placeholders"], set())
        self.assertEqual(P["resolved"], {"Real", "LT.lt", "OfNat.ofNat", "LE.le", "HAdd.hAdd"})

    def test_quantifier_constants(self):
        r = extract("No natural number is both even and odd.", LEX)
        P = distance.prose_sets(r, LEX, names.assign(r))
        self.assertEqual(P["resolved"], {"Nat", "Not", "Exists", "And", "Even", "Odd"})

    def test_unparsed_clause_still_costs_distance(self):
        r = extract("There is at most one even natural number.", LEX)
        P = distance.prose_sets(r, LEX, names.assign(r))
        self.assertTrue({"Even", "Nat"} <= P["resolved"])  # concepts in the dropped clause remain on the prose side


class MeasureWithFakeLeanTests(unittest.TestCase):
    """The Lean-backed path is exercised with a fake Lean result so the arithmetic is tested without Lean."""

    def _run(self, formal_direct, placeholders=()):
        text = "Every natural number n is even."
        r = extract(text, LEX)
        gen = lean_gen.generate(r, LEX)
        deps = {"lean_version": "fake", "formal": {"theorems": [], "missing_theorems": [], "direct": formal_direct,
                                                    "direct_semantic": formal_direct, "transitive": formal_direct,
                                                    "axioms": ["sorryAx"]},
                "prose": {"direct": ["Nat", "Even"], "missing_in_env": [], "transitive": ["Nat", "Even"], "axioms": []}}
        return distance.measure(r, LEX, gen, {"status": "elaborated", "deps": deps})

    def test_faithful_formal_object_has_zero_distance(self):
        m = self._run(["Nat", "Even"])
        self.assertTrue(m["faithful"])
        self.assertEqual(m["profile"]["direct"]["placeholders_strict"]["jaccard_distance"], 0.0)
        self.assertEqual(m["profile"]["axioms"]["placeholders_strict"]["jaccard_distance"], 0.0)  # sorryAx excluded
        self.assertTrue(m["sorry_ax_in_formal_axioms"])

    def test_dropped_constant_shows_up(self):
        m = self._run(["Nat"])
        self.assertAlmostEqual(m["profile"]["direct"]["placeholders_matched"]["jaccard_distance"], 0.5)
        self.assertEqual(m["differences"]["direct"]["only_in_prose"], ["Even"])

    def test_no_lean_gives_labelled_proxy(self):
        r = extract("Every natural number n is even.", LEX)
        gen = lean_gen.generate(r, LEX)
        m = distance.measure(r, LEX, gen, {"status": "not-run", "reason": "test"})
        self.assertFalse(m["faithful"])
        self.assertIn("LEXICAL PROXY", m["method"])
        self.assertEqual(m["profile"]["direct"]["placeholders_matched"]["jaccard_distance"], 0.0)

    def test_block_comment_after_placeholders_is_not_a_dependency(self):
        r = extract("Every natural number n is even.", LEX)
        gen = lean_gen.generate(r, LEX)
        gen = dict(gen)
        gen["text"] = gen["text"].replace("end Placeholder\n", "end Placeholder\n\n/- Real -/\n", 1)
        m = distance.measure(r, LEX, gen, {"status": "not-run", "reason": "test"})
        self.assertEqual(m["profile"]["direct"]["placeholders_matched"]["jaccard_distance"], 0.0)
        self.assertNotIn("Real", m["differences"]["direct"]["only_in_formal"])


if __name__ == "__main__":
    unittest.main()
