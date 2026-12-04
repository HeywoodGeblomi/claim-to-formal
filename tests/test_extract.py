import unittest

from claim_to_formal import lexicon
from claim_to_formal.extract import extract

LEX = lexicon.load()


def ex(text):
    return extract(text, LEX)


class ExtractTests(unittest.TestCase):
    def test_hypothesis_and_conclusion(self):
        r = ex("Let x be a real number. If x is positive, then x ≤ x + 1.")
        (a,) = r["assertions"]
        self.assertEqual(a["status"], "formalized")
        self.assertEqual([b["var"] for b in a["binders"]], ["x"])
        self.assertEqual(r["variables"]["x"], "real number")
        self.assertEqual(a["hypotheses"][0]["pred"], "positive")
        self.assertEqual(a["hypotheses"][0]["resolved"]["lean"], "0 < {0}")
        self.assertEqual(a["conclusion"]["pred"], "less than or equal to")
        self.assertEqual(r["undefined_terms"], [])
        self.assertEqual(r["low_confidence"], [])

    def test_restriction_becomes_hypotheses(self):
        r = ex("Every prime natural number greater than 2 is odd.")
        (a,) = r["assertions"]
        self.assertEqual([h["pred"] for h in a["hypotheses"]], ["prime", "greater than"])
        self.assertEqual(a["conclusion"]["pred"], "odd")

    def test_existential_and_negative_quantifiers(self):
        a = ex("There exists a real number x such that x > 0.")["assertions"][0]
        self.assertEqual(a["conclusion"]["op"], "exists")
        a = ex("No natural number is both even and odd.")["assertions"][0]
        self.assertEqual(a["conclusion"]["op"], "none")

    def test_unknown_terms_are_placeholders_not_guesses(self):
        r = ex("The flux capacitor converges quickly.")
        terms = {t["term"] for t in r["undefined_terms"]}
        self.assertIn("converge quickly", terms)
        self.assertTrue(any("guessed" in f["reason"] for f in r["low_confidence"]))

    def test_unsupported_construct_is_flagged_unparsed(self):
        r = ex("There is at most one blue widget.")
        self.assertEqual(r["assertions"][0]["status"], "unparsed")
        self.assertEqual(r["coverage"]["unparsed"], 1)
        self.assertTrue(r["low_confidence"])

    def test_lexicon_sort_mismatch_falls_back_to_placeholder(self):
        r = ex("Every widget is even.")
        a = r["assertions"][0]
        self.assertIsNone(a["conclusion"]["resolved"])
        self.assertTrue(any("needs argument sort" in f["reason"] for f in r["low_confidence"]))

    def test_colon_and_while_split_clauses(self):
        r = ex("Our solver approximates this correspondence relation by an asymmetric capacitated assignment: "
               "a flagged row may claim a second column, while every FL declaration keeps unit capacity across both assignment passes.")
        self.assertEqual([a["id"] for a in r["assertions"]], ["A1", "A2", "A3"])
        a3 = r["assertions"][2]
        self.assertEqual([b["sort"] for b in a3["binders"]], ["FL declaration", "assignment pass"])
        self.assertEqual(a3["conclusion"]["pred"], "keep unit capacity")
        a2 = r["assertions"][1]
        self.assertEqual(a2["conclusion"]["body"]["pred"], "may claim")
        self.assertEqual(a2["conclusion"]["op"], "exists")
        self.assertEqual(a2["hypotheses"][0]["pred"], "flagged")
        reasons = " ".join(f["reason"] for f in r["low_confidence"])
        self.assertIn("modal 'may'", reasons)
        self.assertIn("anaphoric 'this'", reasons)

    def test_deterministic(self):
        t = "Every integer n is divisible by 1."
        self.assertEqual(ex(t), ex(t))


if __name__ == "__main__":
    unittest.main()
