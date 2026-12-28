"""Deterministic offline checks for the real-paper prose-to-declaration benchmark."""
import copy
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "benchmark_real_papers.py"
spec = importlib.util.spec_from_file_location("benchmark_real_papers", SCRIPT)
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)

# id: (arxiv, formalized, clauses, placeholders, stub strict, stub matched, reference strict)
CASES = {
    "sun-t1": ("2612.39772v1", 1, 2, 9, 0.900000, 0.000000, 1.000000),
    "sun-t2": ("2612.39772v1", 1, 1, 25, 0.980392, 0.000000, 0.967742),
    "sun-t3": ("2612.39772v1", 1, 2, 3, 0.857143, 0.000000, 1.000000),
    "sun-p1": ("2612.39772v1", 1, 2, 6, 1.000000, 0.000000, 1.000000),
    "wei-t12": ("2601.19848v2", 0, 2, 0, 1.000000, 1.000000, 1.000000),
    "wei-l13": ("2601.19848v2", 1, 1, 15, 0.967742, 0.000000, 0.944444),
    "wei-l17": ("2601.19848v2", 1, 1, 6, 0.923077, 0.000000, 0.900000),
    "wei-l18": ("2601.19848v2", 0, 1, 0, 0.000000, 0.000000, 1.000000),
    "markov-shi-abstract": ("quant-ph/0511069v7", 0, 1, 0, 0.000000, 0.000000, 0.000000),
    "aaronson-gottesman-abstract": ("quant-ph/0406196v5", 1, 1, 15, 0.933333, 0.000000, 1.000000),
}


class RealPaperBenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = bench.read_json(bench.DATA)
        cls.expected = bench.read_json(bench.EXPECTED)
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name) / "run"
        with mock.patch("socket.socket", side_effect=AssertionError("network used")), \
             mock.patch("subprocess.Popen", side_effect=AssertionError("subprocess used")), \
             mock.patch.dict(os.environ, {"C2F_TEST_LEAN": "1", "C2F_MATHLIB_INDEX": "/nonexistent/index.sqlite"}):
            cls.result = bench.evaluate(cls.doc, cls.out)
            cls.env_after = os.environ.get("C2F_TEST_LEAN")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def cli(self, *args, env=None, cwd=None):
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True,
                              encoding="utf-8", env=env, cwd=cwd or str(ROOT))

    def test_dataset_and_full_results_match_snapshot(self):
        bench.validate(self.doc)
        self.assertEqual([c["id"] for c in self.doc["cases"]], list(CASES))
        self.assertEqual(self.result, self.expected)
        self.assertFalse(self.result["faithful"])
        self.assertEqual(self.env_after, "1")

    def check_case(self, cid):
        arxiv, formalized, clauses, placeholders, strict, matched, reference = CASES[cid]
        c = next(c for c in self.doc["cases"] if c["id"] == cid)
        r = next(r for r in self.result["cases"] if r["id"] == cid)
        self.assertEqual(r["arxiv"], arxiv)
        self.assertEqual(r["extraction"], {"clauses": clauses, "formalized": formalized,
                                           "unparsed": clauses - formalized})
        self.assertEqual(r["placeholders"], placeholders)
        self.assertEqual(r["stub"]["placeholders_strict"]["jaccard_distance"], strict)
        self.assertEqual(r["stub"]["placeholders_matched"]["jaccard_distance"], matched)
        self.assertEqual(r["reference"]["placeholders_strict"]["jaccard_distance"], reference)
        self.assertEqual(r["declarations"], [d["name"] for d in c["declarations"]])

        extraction = bench.read_json(self.out / cid / "extraction.json")
        self.assertEqual(extraction["claim_sha256"], bench.sha(c["claim"]))
        dist = bench.read_json(self.out / cid / "distance.json")
        self.assertFalse(dist["faithful"])
        self.assertEqual(dist["lean"]["status"], "not-run")
        stub = (self.out / cid / "Benchmark.lean").read_text(encoding="utf-8")
        self.assertEqual(stub.count("  sorry"), clauses)

        ref = r["reference"]
        shared = set(ref["shared"])
        prose = shared | set(ref["only_in_prose"])
        formal = shared | set(ref["only_in_reference"])
        self.assertFalse(set(ref["only_in_prose"]) & formal)
        self.assertFalse(set(ref["only_in_reference"]) & prose)
        union = len(prose | formal) + len(ref["prose_placeholders"])
        self.assertEqual(ref["placeholders_strict"]["union"], union)
        self.assertEqual(ref["placeholders_strict"]["intersection"], len(shared))
        calculated = 0.0 if union == 0 else round(1 - len(shared) / union, 6)
        self.assertEqual(reference, calculated)

    def test_empty_sets_are_flagged(self):
        rows = {r["id"]: r for r in self.result["cases"]}
        self.assertEqual([k for k, r in rows.items() if r["stub_both_empty"]],
                         ["wei-l18", "markov-shi-abstract"])
        self.assertEqual([k for k, r in rows.items() if r["reference"]["placeholders_strict"]["union"] == 0],
                         ["markov-shi-abstract"])
        self.assertIn("not a successful formalization", bench.table(self.result))

    def test_summary(self):
        self.assertEqual(self.result["summary"], {
            "cases": 10, "clauses": 14, "formalized_clauses": 7, "unparsed_clauses": 7,
            "placeholders": 79, "mean_stub_strict": 0.756169, "mean_stub_matched": 0.1,
            "mean_reference_strict": 0.881219, "stub_both_empty": 2, "reference_both_empty": 1,
        })
        self.assertEqual(self.result["by_correspondence"]["direct"]["cases"], 7)
        self.assertEqual(self.result["by_correspondence"]["partial"]["cases"], 3)

    def test_cross_paired_controls(self):
        got = [(c["claim_case"], c["reference_case"], c["paired_strict"], c["cross_paired_strict"], c["comparison"])
               for c in self.result["controls"]]
        self.assertEqual(got, [
            ("sun-t1", "wei-l13", 1.0, 1.0, "tie"),
            ("sun-t2", "sun-t3", 0.967742, 1.0, "paired lower"),
            ("wei-t12", "sun-t1", 1.0, 1.0, "tie"),
            ("wei-l18", "sun-t2", 1.0, 1.0, "tie"),
        ])

    def test_reference_scan_ignores_names_and_lambda_arrows(self):
        lex = bench.lexicon.load()
        d = {"signature": "theorem example_123 {n : ℕ} : (fun x : ℚ => x) = (fun x : ℚ => x)"}
        self.assertEqual(bench.reference_set([d], lex), {"Nat", "Rat", "Eq"})
        d = {"signature": "theorem example : True", "context": "variable {n : ℕ}"}
        self.assertEqual(bench.reference_set([d], lex), {"Nat"})

    def test_tampered_dataset_is_rejected(self):
        def claim(d):
            d["cases"][0]["claim"] += " Changed."
        def signature(d):
            d["cases"][0]["declarations"][0]["signature"] += " "
        def commit(d):
            d["cases"][0]["declarations"][0]["commit"] = "0" * 40
        def duplicate(d):
            d["cases"].append(copy.deepcopy(d["cases"][0]))
        def control(d):
            d["controls"][0]["reference_case"] = "missing"
        for mutate in (claim, signature, commit, duplicate, control):
            with self.subTest(mutation=mutate.__name__):
                d = copy.deepcopy(self.doc)
                mutate(d)
                with self.assertRaises(ValueError):
                    bench.validate(d)

    def test_verify_source_checks_file_and_excerpt(self):
        import hashlib
        content = "namespace N\n\ntheorem t : True := by\n  trivial\n\nend N\n"
        b = content.encode()
        sig = "theorem t : True"
        d = copy.deepcopy(self.doc)
        item = d["cases"][0]["declarations"][0]
        item.update(name="N.t", path="N.lean", line=3, signature=sig, signature_sha256=bench.sha(sig),
                    file_sha256=hashlib.sha256(b).hexdigest(),
                    git_blob=hashlib.sha1(b"blob " + str(len(b)).encode() + b"\0" + b).hexdigest())
        item["url"] = f"https://github.com/{item['repo']}/blob/{item['commit']}/N.lean#L3"
        d["cases"] = [d["cases"][0]]
        d["cases"][0]["declarations"] = [item]
        d["controls"] = []
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "N.lean"
            p.write_bytes(b)
            bench.validate(d)
            self.assertEqual(bench.verify_source(d, item["repo"], Path(tmp)), 1)
            p.write_bytes(b + b"\n")
            with self.assertRaises(ValueError):
                bench.verify_source(d, item["repo"], Path(tmp))
            with self.assertRaises(ValueError):
                bench.verify_source(d, "unknown/repo", Path(tmp))

    def test_cli_is_deterministic_across_hash_seeds(self):
        outputs = []
        with tempfile.TemporaryDirectory() as tmp:
            for seed in ("1", "2"):
                env = dict(os.environ, PYTHONHASHSEED=seed, PATH="")
                p = self.cli("--json", env=env, cwd=tmp)
                self.assertEqual(p.returncode, 0, p.stderr)
                outputs.append(p.stdout)
        self.assertEqual(outputs[0], outputs[1])
        self.assertEqual(outputs[0], bench.EXPECTED.read_text(encoding="utf-8"))

    def test_cli_fails_on_changed_expected_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "expected.json"
            changed = copy.deepcopy(self.expected)
            changed["cases"][0]["placeholders"] += 1
            p.write_text(json.dumps(changed), encoding="utf-8")
            r = self.cli("--expected", str(p))
            self.assertEqual(r.returncode, 1, r.stderr)
            self.assertIn("differ", r.stderr)
            r = self.cli("--data", str(Path(tmp) / "missing.json"))
            self.assertEqual(r.returncode, 2)


def _add_case_tests():
    for cid in CASES:
        def test(self, cid=cid):
            self.check_case(cid)
        test.__name__ = "test_case_" + cid.replace("-", "_")
        setattr(RealPaperBenchmarkTests, test.__name__, test)


_add_case_tests()


if __name__ == "__main__":
    unittest.main()
