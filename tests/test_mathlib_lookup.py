"""Parser, BM25 index, and pipeline wiring for Mathlib declaration lookup.

The ranking weights are the module constants. These tests use fixtures and a
tiny index, not LeanExplore Bench queries.
"""
import os
import sqlite3
import tempfile
import unittest

from claim_to_formal import mathlib_decls, mathlib_lookup, mathlib_text, naming, pipeline

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHIPPED = os.path.join(ROOT, "claim_to_formal", "data", "mathlib-v4.35.0.sqlite")

FIXTURE = """
/-
namespace Evil
theorem ghost : True := trivial
-/
module

theorem secret : True := trivial

public theorem visible_early : True := trivial

public section

namespace Foo
theorem bar (x : Nat) : x = x := rfl
protected def baz : Nat := 0
private theorem hidden : True := trivial
theorem Foo.dup : True := trivial
theorem _root_.Bar.qux : True := trivial
end Foo

namespace A.B
/-- paired -/
structure Pair where
  fst : Nat
  snd : Nat
end A.B

inductive Color where
  | red
  | green

namespace N
section
theorem inside : True := trivial
end
mutual
  def a : Nat := 0
  def b : Nat := a
end
theorem after : True := trivial
end N

alias Foo.aliased := Foo.bar
alias ⟨left_name, _⟩ := Foo.bar

instance instNamed : True := trivial
instance : True := trivial
"""


class TextTests(unittest.TestCase):
    def test_camel_and_accents(self):
        self.assertEqual(mathlib_text.index_tokens("hasFDerivAt"), ["has", "f", "deriv", "at"])
        self.assertEqual(mathlib_text.index_tokens("LieSubmodule"), ["lie", "submodule"])
        self.assertEqual(mathlib_text.index_tokens("Fréchet derivative"), ["frechet", "derivative"])

    def test_query_drops_stopwords_and_keeps_order(self):
        tokens = mathlib_text.query_tokens("The Fréchet derivative of the limit")
        self.assertIn("frechet", tokens)
        self.assertIn("derivative", tokens)
        self.assertNotIn("the", tokens)
        self.assertLess(tokens.index("frechet"), tokens.index("derivative"))


class ParserTests(unittest.TestCase):
    def names(self):
        return {d["name"]: d for d in mathlib_decls.parse_source(FIXTURE, "Mathlib.Fixture")}

    def test_scope_visibility_and_root(self):
        got = self.names()
        self.assertIn("Foo.bar", got)
        self.assertEqual(got["Foo.bar"]["kind"], "theorem")
        self.assertIn("Foo.baz", got)
        self.assertNotIn("Foo.hidden", got)
        self.assertNotIn("secret", got)
        self.assertIn("visible_early", got)
        self.assertNotIn("Evil.ghost", got)
        self.assertNotIn("ghost", got)
        # currentNamespace ++ shortName, including a repeated prefix. _root_ escapes it.
        self.assertIn("Foo.Foo.dup", got)
        self.assertNotIn("Foo.dup", got)
        self.assertIn("Bar.qux", got)
        self.assertNotIn("Foo.Bar.qux", got)

    def test_structure_inductive_mutual_alias(self):
        got = self.names()
        self.assertEqual(got["A.B.Pair"]["doc"], "paired")
        self.assertIn("A.B.Pair.fst", got)
        self.assertEqual(got["A.B.Pair.fst"]["kind"], "field")
        self.assertIn("A.B.Pair.snd", got)
        self.assertIn("Color.red", got)
        self.assertIn("Color.green", got)
        self.assertEqual(got["Color.red"]["kind"], "constructor")
        self.assertIn("N.inside", got)
        self.assertIn("N.a", got)
        self.assertIn("N.b", got)
        self.assertIn("N.after", got)
        self.assertIn("Foo.aliased", got)
        self.assertEqual(got["Foo.aliased"]["kind"], "alias")
        self.assertIn("left_name", got)
        self.assertNotIn("_", got)
        self.assertIn("instNamed", got)
        # unnamed instance has no source-level name
        self.assertNotIn("inst", got)


class IndexTests(unittest.TestCase):
    def test_bm25_ranks_docstring_over_unrelated_and_stems(self):
        decls = [
            {"name": "Analysis.Foo.hasFDerivAt_limit", "kind": "theorem", "module": "Mathlib.Analysis.Foo",
             "doc": "If derivatives converge uniformly, the limit is Frechet differentiable."},
            {"name": "Algebra.Bar.mul_comm", "kind": "theorem", "module": "Mathlib.Algebra.Bar",
             "doc": "Multiplication of natural numbers is commutative."},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "idx.sqlite")
            mathlib_lookup.build_index(decls, path, {"tag": "v4.35.0", "commit": "abc", "decl_count": "2"})
            hits = mathlib_lookup.search(
                "derivatives converge uniformly and the limit is Fréchet differentiable",
                k=2, index_path=path)
            self.assertGreaterEqual(len(hits), 1)
            self.assertEqual(hits[0]["name"], "Analysis.Foo.hasFDerivAt_limit")
            self.assertEqual(hits[0]["rank"], 1)
            self.assertNotIn("Algebra.Bar.mul_comm", [h["name"] for h in hits[:1]])
            both = mathlib_lookup.search(
                "derivatives converge uniformly and the operation is commutative",
                k=2, index_path=path, use_naming=False)
            self.assertEqual([h["name"] for h in both],
                             ["Analysis.Foo.hasFDerivAt_limit", "Algebra.Bar.mul_comm"])
            self.assertGreater(both[0]["score"], both[1]["score"])
            again = mathlib_lookup.search(
                "derivatives converge uniformly and the limit is Fréchet differentiable",
                k=2, index_path=path)
            self.assertEqual(hits, again)

    def test_missing_index_returns_no_hits(self):
        self.assertEqual(mathlib_lookup.search("anything", index_path="/no/such/index.sqlite"), [])


class PipelineTests(unittest.TestCase):
    def _index(self, path):
        mathlib_lookup.build_index([
            {"name": "Analysis.Dummy.tendstoUniformly", "kind": "theorem",
             "module": "Mathlib.Analysis.Dummy",
             "doc": "uniform convergence of a sequence of functions"},
            {"name": "Real", "kind": "def", "module": "Mathlib.Data.Real.Basic",
             "doc": "the type of real numbers"},
        ], path, {
            "repo": mathlib_lookup.PIN_REPO, "tag": "v4.35.0", "commit": "abc",
            "lean_toolchain": "leanprover/lean4:v4.35.0", "indexed_roots": "Mathlib",
        })

    def test_candidates_are_unverified_and_placeholders_remain(self):
        with tempfile.TemporaryDirectory() as tmp:
            index = os.path.join(tmp, "idx.sqlite")
            out = os.path.join(tmp, "out")
            self._index(index)
            res = pipeline.run(
                "The flux capacitor converges quickly.", out, lean_mode="off",
                mathlib_index=index, mathlib_k=2)
            cands = res["candidates"]
            self.assertEqual(cands["status"], "unverified")
            self.assertIn("not elaborated", cands["status_reason"].lower())
            self.assertEqual(cands["ranked"][0]["name"], "Analysis.Dummy.tendstoUniformly")
            text = res["gen"]["text"]
            self.assertIn("C2F MATHLIB CANDIDATES", text)
            self.assertIn("status: unverified", text)
            self.assertIn("Analysis.Dummy.tendstoUniformly", text)
            self.assertIn("axiom convergeQuickly", text)
            self.assertIn("C2F CANDIDATES (unverified, not elaborated):", text)
            self.assertTrue(res["gen"]["placeholders"])
            note = open(os.path.join(out, "VERIFICATION.md"), encoding="utf-8").read()
            self.assertIn("Mathlib candidates", note)
            self.assertIn("unverified", note.lower())
            # The candidate name `Real` is a lexicon sort. It must not become a formal dependency.
            formal = res["distance"]["differences"]["direct"]["only_in_formal"]
            self.assertNotIn("Real", formal)

    def test_index_missing_keeps_placeholders(self):
        with tempfile.TemporaryDirectory() as tmp:
            res = pipeline.run(
                "The flux capacitor converges quickly.", os.path.join(tmp, "out"),
                lean_mode="off", mathlib_index=os.path.join(tmp, "missing.sqlite"))
            self.assertEqual(res["candidates"]["status"], "index-missing")
            self.assertEqual(res["candidates"]["ranked"], [])
            self.assertIn("axiom convergeQuickly", res["gen"]["text"])
            self.assertIn("No index file was found", res["gen"]["text"])

    def test_off_emits_no_candidate_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            index = os.path.join(tmp, "idx.sqlite")
            self._index(index)
            res = pipeline.run(
                "The flux capacitor converges quickly.", os.path.join(tmp, "out"),
                lean_mode="off", mathlib="off", mathlib_index=index)
            self.assertEqual(res["candidates"]["status"], "off")
            self.assertNotIn("status: unverified", res["gen"]["text"])
            self.assertNotIn("Analysis.Dummy.tendstoUniformly", res["gen"]["text"])

    def test_lookup_does_not_change_distance_of_a_resolved_claim(self):
        claim = "Every natural number n is even."
        with tempfile.TemporaryDirectory() as tmp:
            index = os.path.join(tmp, "idx.sqlite")
            self._index(index)
            on = pipeline.run(claim, os.path.join(tmp, "on"), lean_mode="off", mathlib_index=index)
            off = pipeline.run(claim, os.path.join(tmp, "off"), lean_mode="off", mathlib="off", mathlib_index=index)
        self.assertEqual(
            on["distance"]["profile"]["direct"]["placeholders_strict"]["jaccard_distance"],
            off["distance"]["profile"]["direct"]["placeholders_strict"]["jaccard_distance"])
        self.assertIn("Real", on["gen"]["text"])  # listed, not used
        self.assertNotIn("Real", off["gen"]["text"])


@unittest.skipUnless(os.path.isfile(SHIPPED), "shipped Mathlib index is built by scripts/build_mathlib_index.py")
class ShippedIndexTests(unittest.TestCase):
    def test_pin_and_known_declarations(self):
        meta = mathlib_lookup.read_meta(SHIPPED)
        self.assertEqual(meta["tag"], mathlib_lookup.PIN_TAG)
        self.assertEqual(meta["commit"], mathlib_lookup.PIN_COMMIT)
        self.assertEqual(meta["lean_toolchain"], mathlib_lookup.PIN_TOOLCHAIN)
        self.assertEqual(meta["indexed_roots"], "Mathlib")
        self.assertEqual(meta["ref_weight"], "0.75")
        self.assertEqual(meta["ref_token_cap"], "40")
        self.assertEqual(meta["ref_pad"], "1")
        conn = sqlite3.connect(SHIPPED)
        try:
            for name in (
                "Nat.succ_injective",
                "Function.Embedding.some",
                "Function.Embedding.toFun",
                "Equiv.toEmbedding",
            ):
                row = conn.execute("SELECT name FROM decl WHERE name = ?", (name,)).fetchone()
                self.assertIsNotNone(row, name)
            self.assertIsNone(conn.execute("SELECT name FROM decl WHERE name = ?", ("Nat.lbp",)).fetchone())
            borrowed = conn.execute(
                "SELECT d.name FROM decl_fts JOIN decl d ON d.id = decl_fts.rowid "
                "WHERE d.name = 'cmpUsing_eq_eq' AND decl_fts MATCH ?",
                ('search_ref : "incomparable"',),
            ).fetchone()
            self.assertEqual(borrowed[0], "cmpUsing_eq_eq")
        finally:
            conn.close()
        hits = mathlib_lookup.search("Nat succ injective", k=10, index_path=SHIPPED)
        self.assertIn("Nat.succ_injective", [h["name"] for h in hits])


class SignatureTests(unittest.TestCase):
    def test_binders_left_of_colon_are_dropped(self):
        got = mathlib_decls.statement_text(
            "(a b : α) [DecidableRel lt] : cmpUsing lt a b = Ordering.eq ↔ ¬ lt a b")
        self.assertEqual(got, "cmpUsing lt a b = Ordering.eq ↔ ¬ lt a b")
        self.assertNotIn("DecidableRel", got)

    def test_structure_carries_declared_field_names(self):
        src = """
module
public section
namespace LieRinehartAlgebra
structure Hom (σ : A) (L₁ L₂ : Type) [LieRing L₁] extends Parent where
  map_smul_apply' (a : A) (x : L₁) : toLieHom (a • x) = σ a • toLieHom x
  apply_lie' (a : A) (x : L₁) : σ a = a
end LieRinehartAlgebra
"""
        by_name = {d["name"]: d for d in mathlib_decls.parse_source(src, "Mathlib.Fixture")}
        sig = by_name["LieRinehartAlgebra.Hom"]["signature"]
        self.assertIn("map_smul_apply'", sig)
        self.assertIn("apply_lie'", sig)
        self.assertIn("Parent", sig)
        self.assertNotIn("LieRing", sig)


class NamingTests(unittest.TestCase):
    def test_phrase_is_seen_before_stopwords_and_adds_a_name_atom(self):
        tokens = mathlib_text.query_tokens("bounded exists in the type")
        self.assertIn("bex", tokens)
        self.assertNotIn("the", tokens)
        # "if then else" is visible to the matcher; dite is not in the guide, so it is not added.
        raw = mathlib_text.index_tokens("dependent if-then-else")
        self.assertIn("if", raw)
        self.assertIn("else", raw)
        self.assertNotIn("dite", mathlib_text.query_tokens("dependent if-then-else"))

    def test_multiplication_is_a_name_weight_hit(self):
        decls = [
            {"name": "Bar.mul_comm", "kind": "theorem", "module": "Mathlib.Algebra.Bar",
             "doc": "", "signature": ""},
            {"name": "Bar.other", "kind": "theorem", "module": "Mathlib.Algebra.Bar",
             "doc": "multiplication is commutative", "signature": ""},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "idx.sqlite")
            mathlib_lookup.build_index(decls, path, {"tag": "v4.35.0", "commit": "abc"})
            named = mathlib_lookup.search("multiplication", k=2, index_path=path)
            plain = mathlib_lookup.search("multiplication", k=2, index_path=path, use_naming=False)
            self.assertEqual(named[0]["name"], "Bar.mul_comm")
            self.assertEqual(plain[0]["name"], "Bar.other")

    def test_signature_column_is_optional(self):
        decls = [
            {"name": "Analysis.Foo.lim", "kind": "theorem", "module": "Mathlib.Analysis.Foo",
             "doc": "", "signature": "the limit is frechet differentiable"},
            {"name": "Algebra.Bar.mul_comm", "kind": "theorem", "module": "Mathlib.Algebra.Bar",
             "doc": "multiplication is commutative", "signature": ""},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "idx.sqlite")
            mathlib_lookup.build_index(decls, path, {"tag": "v4.35.0", "commit": "abc"})
            query = "frechet differentiable limit"
            on = mathlib_lookup.search(query, k=2, index_path=path, use_naming=False)
            off = mathlib_lookup.search(query, k=2, index_path=path, use_signature=False, use_naming=False)
            self.assertEqual(on[0]["name"], "Analysis.Foo.lim")
            self.assertTrue(off == [] or off[0]["name"] != "Analysis.Foo.lim")

    def test_table_cites_the_naming_guide_and_skips_undocumented_pairs(self):
        self.assertTrue(naming.SOURCE_COMMIT)
        self.assertIn("naming.md", naming.SOURCE_URL)
        atoms = {row[1][0] for row in naming.EXPANSIONS}
        self.assertIn("mul", atoms)
        self.assertIn("prod", atoms)
        self.assertIn("inj", atoms)
        self.assertIn("bex", atoms)
        cites = " ".join(row[2] for row in naming.EXPANSIONS)
        self.assertIn("Algebra", cites)
        # Not in the naming guide, so not invented for the held-out queries.
        self.assertNotIn("dite", atoms)
        self.assertNotIn("cmp", atoms)
        self.assertNotIn("hom", atoms)


class ReferencedDocTests(unittest.TestCase):
    def test_padding_makes_every_borrowed_field_the_same_length(self):
        text = mathlib_lookup.indexed_ref("one two three", token_cap=5, pad=True)
        self.assertEqual(text.split(), ["one", "two", "three", "c2fpad", "c2fpad"])
        short = mathlib_lookup.indexed_ref("alpha beta gamma delta epsilon", token_cap=3, pad=False)
        self.assertEqual(short.split(), ["alpha", "beta", "gamma"])

    def test_empty_docstring_borrows_the_referenced_definition(self):
        decls = [
            {"name": "cmpUsing", "kind": "def", "module": "Mathlib.Data.Ordering.Basic",
             "doc": "Lift a decidable relation to an Ordering.", "signature": "", "header": ""},
            {"name": "cmpUsing_eq_eq", "kind": "theorem", "module": "Mathlib.Data.Ordering.Lemmas",
             "doc": "", "signature": "cmpUsing lt a b = Ordering.eq",
             "header": "(a b : α) : cmpUsing lt a b = Ordering.eq"},
            {"name": "Other.cmpUsing", "kind": "def", "module": "Mathlib.Other",
             "doc": "A different cmpUsing that must not win.", "signature": "", "header": ""},
        ]
        mathlib_lookup.attach_referenced_docs(decls)
        self.assertIn("decidable relation", decls[1]["ref_doc"])
        self.assertNotIn("different cmpUsing", decls[1]["ref_doc"])
        self.assertEqual(decls[0]["ref_doc"], "")

    def test_section_variable_and_unicode_name_keep_the_real_definition(self):
        src = """
namespace CategoryTheory

/-- The category of sheaves on a Grothendieck topology. -/
abbrev Sheaf := Nat

/-- A set of sieves on each object. -/
structure GrothendieckTopology where
  sieves : Nat

variable (J : GrothendieckTopology)

lemma yonedaEquiv_symm_map (F : Sheaf) : J.yoneda = true := by trivial

noncomputable def Sheaf.ΓNatIsoLim : Nat := 0
end CategoryTheory
"""
        decls = mathlib_decls.parse_source(src, "Mathlib.CategoryTheory.Sites.Subcanonical")
        by_name = {d["name"]: d for d in decls}
        self.assertEqual(by_name["CategoryTheory.Sheaf"]["kind"], "abbrev")
        self.assertIn("category of sheaves", by_name["CategoryTheory.Sheaf"]["doc"])
        self.assertIn("CategoryTheory.Sheaf.ΓNatIsoLim", by_name)
        lemma = by_name["CategoryTheory.yonedaEquiv_symm_map"]
        self.assertEqual(lemma["var_types"].get("J"), "GrothendieckTopology")
        mathlib_lookup.attach_referenced_docs(decls)
        self.assertIn("category of sheaves", lemma["ref_doc"])
        self.assertIn("set of sieves", lemma["ref_doc"])

    def test_ref_column_can_be_turned_off(self):
        decls = [
            {"name": "cmpUsing", "kind": "def", "module": "Mathlib.Data.Ordering.Basic",
             "doc": "Lift a decidable relation to an Ordering.", "signature": "", "header": ""},
            {"name": "cmpUsing_eq_eq", "kind": "theorem", "module": "Mathlib.Data.Ordering.Lemmas",
             "doc": "", "signature": "a = b", "header": "(a b : α) : cmpUsing lt a b = Ordering.eq"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "idx.sqlite")
            mathlib_lookup.build_index(decls, path, {"tag": "v4.35.0", "commit": "abc"})
            query = "decidable relation"
            on = mathlib_lookup.search(query, k=2, index_path=path, use_naming=False, ref_weight=1.0)
            off = mathlib_lookup.search(query, k=2, index_path=path, use_naming=False, use_ref=False)
            self.assertIn("cmpUsing_eq_eq", [h["name"] for h in on])
            self.assertNotIn("cmpUsing_eq_eq", [h["name"] for h in off])


class NoNetworkTests(unittest.TestCase):
    def test_lookup_modules_do_not_import_network_libraries(self):
        import re
        banned = re.compile(
            r"^\s*(import|from)\s+(urllib|requests|http|socket|openai|anthropic|httpx|aiohttp)\b", re.M)
        for name in ("mathlib_lookup.py", "mathlib_decls.py", "mathlib_text.py"):
            src = open(os.path.join(ROOT, "claim_to_formal", name), encoding="utf-8").read()
            self.assertIsNone(banned.search(src), name)


if __name__ == "__main__":
    unittest.main()
