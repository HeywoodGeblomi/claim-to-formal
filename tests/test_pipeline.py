import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from claim_to_formal import lexicon, lean_gen, pipeline
from claim_to_formal.extract import extract

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLAIM = "Let x be a real number. If x is positive, then x ≤ x + 1."


class StubTests(unittest.TestCase):
    def test_every_theorem_is_sorry_and_placeholders_are_marked(self):
        lex = lexicon.load()
        r = extract("The flux capacitor converges quickly. Every integer n is even.", lex)
        g = lean_gen.generate(r, lex)
        text = g["text"]
        self.assertEqual(len(re.findall(r"^theorem ", text, re.M)), 2)
        self.assertEqual(text.count("  sorry"), 2)
        self.assertIn("C2F PLACEHOLDER (predicate)", text)
        self.assertIn("axiom convergeQuickly", text)
        self.assertNotIn("native_decide", text)

    def test_resolved_claim_has_no_axioms(self):
        lex = lexicon.load()
        g = lean_gen.generate(extract(CLAIM, lex), lex)
        self.assertEqual(g["placeholders"], [])
        self.assertIn("theorem A1_", g["text"])
        self.assertIn("(x : Real) (h1 : 0 < x)", g["text"])


class CliTests(unittest.TestCase):
    def run_cli(self, out, *extra):
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as fh:
            fh.write(CLAIM)
        try:
            return subprocess.run([sys.executable, os.path.join(ROOT, "c2f"), fh.name, "--out", out, *extra],
                                  capture_output=True, text=True)
        finally:
            os.unlink(fh.name)

    def test_one_command_writes_all_outputs_offline_without_lean(self):
        with tempfile.TemporaryDirectory() as out:
            p = self.run_cli(out, "--lean", "off")
            self.assertEqual(p.returncode, 0, p.stderr)
            for f in ("extraction.json", "Claim.lean", "distance.json", "VERIFICATION.md", "mathlib_candidates.json"):
                self.assertTrue(os.path.exists(os.path.join(out, f)), f)
            d = json.load(open(os.path.join(out, "distance.json")))
            self.assertFalse(d["faithful"])
            note = open(os.path.join(out, "VERIFICATION.md"), encoding="utf-8").read()
            self.assertIn("not run", note)          # must not claim the stub compiles
            self.assertNotIn("**elaborated**", note)
            self.assertIn("LEXICAL PROXY", p.stdout)

    def test_deterministic(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            self.run_cli(a, "--lean", "off")
            self.run_cli(b, "--lean", "off")
            for f in ("extraction.json", "Claim.lean", "distance.json", "VERIFICATION.md", "mathlib_candidates.json"):
                self.assertEqual(open(os.path.join(a, f), "rb").read(), open(os.path.join(b, f), "rb").read(), f)

    def test_require_fails_without_lean(self):
        with tempfile.TemporaryDirectory() as out:
            env_lean = os.environ.pop("C2F_LEAN", None)
            old_path = os.environ["PATH"]
            os.environ["PATH"] = ""
            try:
                with self.assertRaises(RuntimeError):
                    pipeline.run(CLAIM, out, lean_mode="require")
            finally:
                os.environ["PATH"] = old_path
                if env_lean:
                    os.environ["C2F_LEAN"] = env_lean


class HygieneTests(unittest.TestCase):
    def test_no_network_or_model_imports(self):
        banned = re.compile(r"^\s*(import|from)\s+(urllib|requests|http|socket|openai|anthropic|httpx|aiohttp|ftplib|xmlrpc)\b", re.M)
        for dp, _, fns in os.walk(os.path.join(ROOT, "claim_to_formal")):
            for fn in fns:
                if fn.endswith(".py"):
                    src = open(os.path.join(dp, fn), encoding="utf-8").read()
                    self.assertIsNone(banned.search(src), fn)


@unittest.skipUnless(os.environ.get("C2F_TEST_LEAN") == "1", "set C2F_TEST_LEAN=1 (with Lean + Mathlib on LEAN_PATH or C2F_LAKE_PROJECT)")
class LeanTests(unittest.TestCase):
    def test_stub_elaborates_and_distance_is_faithful(self):
        with tempfile.TemporaryDirectory() as out:
            res = pipeline.run("Every prime natural number greater than 2 is odd. The flux capacitor converges quickly.", out,
                               lean_mode="require")
            self.assertEqual(res["lean"]["status"], "elaborated")
            self.assertEqual(res["lean"]["errors"], 0)
            self.assertEqual(res["lean"]["sorry_warnings"], 2)
            self.assertTrue(res["distance"]["faithful"])


if __name__ == "__main__":
    unittest.main()
