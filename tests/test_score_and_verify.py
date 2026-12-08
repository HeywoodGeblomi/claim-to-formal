"""Strict scorer boundary and the gated Mathlib name check."""
import importlib.util
import os
import unittest

from claim_to_formal import verify_candidates

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _scorer():
    path = os.path.join(ROOT, "scripts", "score_heldout.py")
    spec = importlib.util.spec_from_file_location("score_heldout", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ScorerTests(unittest.TestCase):
    def test_strict_boundary_rejects_a_longer_dotted_name(self):
        score = _scorer()
        text = "LieRinehartAlgebra.Hom.comp"
        self.assertFalse(score.has(text, "LieRinehartAlgebra.Hom"))
        self.assertTrue(score.has(text, "LieRinehartAlgebra.Hom", legacy=True))
        self.assertTrue(score.has("LieRinehartAlgebra.Hom", "LieRinehartAlgebra.Hom"))
        self.assertTrue(score.has("LieRinehartAlgebra.Hom", "LieRinehartAlgebra.Hom", legacy=True))


class VerifyTests(unittest.TestCase):
    def test_flag_off_keeps_every_candidate_unverified(self):
        os.environ.pop("C2F_TEST_LEAN", None)
        raw = {"status": "unverified", "ranked": [{"name": "Nat.add_comm", "rank": 1}], "by_concept": []}
        out = verify_candidates.annotate(raw)
        self.assertEqual(out["resolution_check"], "not-run")
        self.assertEqual(out["ranked"][0]["resolution"], "unverified")
        self.assertIn("C2F_TEST_LEAN", out["resolution_reason"])

    def test_flag_on_without_lean_does_not_verify(self):
        os.environ["C2F_TEST_LEAN"] = "1"
        os.environ.pop("C2F_LEAN", None)
        try:
            raw = {"status": "unverified", "ranked": [{"name": "Nat.add_comm", "rank": 1}], "by_concept": []}
            out = verify_candidates.annotate(raw, lean="/no/such/lean")
            self.assertEqual(out["ranked"][0]["resolution"], "unverified")
            self.assertEqual(out["resolution_check"], "not-run")
            self.assertIn("lean", out["resolution_reason"].lower())
        finally:
            os.environ.pop("C2F_TEST_LEAN", None)

    def test_lean_4_35_error_code_marks_only_that_line(self):
        log = "\n".join([
            "Nat.succ_injective : Function.Injective Nat.succ",
            "Check.lean:4:7: error(lean.unknownIdentifier): Unknown constant `Not.A.Real.Name`",
            "CategoryTheory.Sheaf : Type",
        ])
        self.assertEqual(verify_candidates._failed_lines(log), {4})
        self.assertIn("unknownIdentifier", verify_candidates._first_error(log))
