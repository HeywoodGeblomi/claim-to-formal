"""The dev split is disjoint from the held-out ids and records the weight choice."""
import json
import os
import unittest

from claim_to_formal.mathlib_lookup import REF_WEIGHT, SIG_WEIGHT

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, "eval", "dev_nl.json")


class DevSplitTests(unittest.TestCase):
    def test_forty_rows_disjoint_from_the_exclusion_list(self):
        doc = json.load(open(PATH, encoding="utf-8"))
        self.assertEqual(doc["seed"], 20261208)
        self.assertEqual(doc["expand_seed"], 20261209)
        self.assertEqual(doc["size"], 120)
        self.assertEqual(len(doc["ids"]), 120)
        self.assertEqual(len(set(doc["ids"])), 120)
        self.assertEqual(len(doc["original_ids"]), 40)
        self.assertTrue(set(doc["original_ids"]) <= set(doc["ids"]))
        self.assertFalse(set(doc["ids"]) & set(doc["excluded_ids"]))
        self.assertEqual(len(doc["excluded_ids"]), 20)
        self.assertIn("MRR", doc["metric"])
        self.assertIn("hit@1", doc["metric"])
        self.assertEqual(doc["picked_signature_weight"], 1.0)
        self.assertEqual(SIG_WEIGHT, doc["picked_signature_weight"])
        self.assertEqual(doc["picked_ref_weight"], 0.75)
        self.assertEqual(doc["picked_ref_token_cap"], 40)
        self.assertEqual(doc["picked_ref_pad"], True)
        self.assertEqual(REF_WEIGHT, doc["picked_ref_weight"])
        self.assertLessEqual(REF_WEIGHT, 1.0)
