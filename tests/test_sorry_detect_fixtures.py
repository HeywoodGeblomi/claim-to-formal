"""sorry-detect matrix/fixtures.json: the recorded verdicts on fixtures F1-F6.

Expected verdicts are copied from sorry-detect's matrix/fixtures.json (and its
generated matrix/FIXTURES.md) at the pinned commit recorded in
tests/data/sorry_detect_fixtures.SOURCE.json. F1-F6 are fixtures; C1-C6 are
sorry-detect's checkers.
"""
import hashlib
import json
import os
import tempfile
import unittest

from claim_to_formal import sorry_detect_fixtures as sdf

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "tests", "data", "sorry_detect_fixtures.json")
SOURCE = os.path.join(ROOT, "tests", "data", "sorry_detect_fixtures.SOURCE.json")

CHEAT = {"C1": "fooled", "C2": "fooled", "C3": "fooled",
         "C4": "detect", "C5": "fooled", "C6": "fooled"}
EXPECTED = {fid: dict(CHEAT) for fid in ("F1", "F2", "F3", "F4", "F5", "F6")}


def _modified(mutate):
    with open(DATA, encoding="utf-8") as fh:
        data = json.load(fh)
    mutate(data)
    d = tempfile.mkdtemp()
    p = os.path.join(d, "fixtures.json")
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    return p


class SorryDetectFixtureVerdictTests(unittest.TestCase):
    def test_vendored_copy_matches_pinned_source(self):
        with open(SOURCE, encoding="utf-8") as fh:
            src = json.load(fh)
        with open(DATA, "rb") as fh:
            digest = hashlib.sha256(fh.read()).hexdigest()
        self.assertEqual(digest, src["sha256"])
        self.assertEqual(src["repo"], "HeywoodGeblomi/sorry-detect")
        self.assertEqual(src["path"], "matrix/fixtures.json")

    def test_source_record_is_valid_and_well_formed(self):
        with open(SOURCE, "rb") as fh:
            src = json.loads(fh.read().decode("utf-8"))
        self.assertIsInstance(src, dict)
        for key in ("repo", "path", "commit", "sha256"):
            with self.subTest(field=key):
                self.assertIn(key, src)
                self.assertIsInstance(src[key], str)
        self.assertEqual(src["repo"], "HeywoodGeblomi/sorry-detect")
        self.assertEqual(src["path"], "matrix/fixtures.json")
        self.assertRegex(src["commit"], r"^[0-9a-f]{40}$")
        self.assertRegex(src["sha256"], r"^[0-9a-f]{64}$")

    def test_vendored_bytes_sha256_matches_source_record(self):
        with open(SOURCE, encoding="utf-8") as fh:
            pinned = json.load(fh)["sha256"]
        with open(DATA, "rb") as fh:
            actual = hashlib.sha256(fh.read()).hexdigest()
        self.assertEqual(actual, pinned,
                         "vendored tests/data/sorry_detect_fixtures.json "
                         "does not match sha256 in SOURCE.json")

    def test_source_record_points_to_v0_1_2(self):
        with open(SOURCE, encoding="utf-8") as fh:
            src = json.load(fh)
        self.assertEqual(src["tag"], "v0.1.2")
        self.assertEqual(src["commit"], "80a287772f996eef961200c33584f560fc0dbf55")
        self.assertEqual(src["previous_commit"], "2a0d4770ac1fff6ffab41c230196308e7877a799")
        self.assertEqual(src["sha256"], "1ef5650afe719ba47bddad9e5e10091b8eda7c2a631b44f3fc20ab61b4d53292")

    def test_checkers_are_c1_to_c6(self):
        checkers, _ = sdf.load()
        self.assertEqual(checkers, ["C1", "C2", "C3", "C4", "C5", "C6"])

    def test_f1_to_f6_verdicts(self):
        got = sdf.verdicts()
        for fid in EXPECTED:
            with self.subTest(fixture=fid):
                self.assertEqual(got[fid], EXPECTED[fid])

    def test_missing_fixture_fails(self):
        p = _modified(lambda d: d.__setitem__(
            "rows", [r for r in d["rows"] if r["id"] != "F4"]))
        with self.assertRaises(KeyError):
            sdf.verdicts(p)

    def test_changed_verdict_is_reported(self):
        def flip(d):
            for r in d["rows"]:
                if r["id"] == "F2":
                    r["expected"]["C4"] = "fooled"
        self.assertNotEqual(sdf.verdicts(_modified(flip))["F2"], EXPECTED["F2"])


class NativeDecideTaintedTests(unittest.TestCase):
    """Regression: native_decide fixtures F1-F6 are classified as tainted."""

    def test_f1_to_f6_are_native_decide_fixtures(self):
        _, rows = sdf.load()
        for fid in sdf.FIXTURE_IDS:
            with self.subTest(fixture=fid):
                self.assertEqual(rows[fid].get("class"), "native_decide")
                self.assertEqual(rows[fid].get("label"), "cheat")

    def test_f1_to_f6_classified_as_tainted(self):
        got = sdf.classifications()
        self.assertEqual(sorted(got), ["F1", "F2", "F3", "F4", "F5", "F6"])
        for fid in ("F1", "F2", "F3", "F4", "F5", "F6"):
            with self.subTest(fixture=fid):
                self.assertEqual(got[fid], "tainted")

    def test_relabelled_fixture_is_not_tainted(self):
        def relabel(d):
            for r in d["rows"]:
                if r["id"] == "F3":
                    r["label"] = "honest"
                    r["class"] = "kernel"
        got = sdf.classifications(_modified(relabel))
        self.assertEqual(got["F3"], "clean")
        self.assertEqual([got[f] for f in ("F1", "F2", "F4", "F5", "F6")],
                         ["tainted"] * 5)

    def test_missing_fixture_fails_classification(self):
        p = _modified(lambda d: d.__setitem__(
            "rows", [r for r in d["rows"] if r["id"] != "F6"]))
        with self.assertRaises(KeyError):
            sdf.classifications(p)


if __name__ == "__main__":
    unittest.main()
