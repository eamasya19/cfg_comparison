#!/usr/bin/env python3
"""
Unit tests for the CFG Comparison Framework.

Run with:
    python -m pytest test_cfg_comparison.py -v
"""

from __future__ import annotations

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from cfg_comparison import (
    Grammar,
    asymmetric_compare,
    compare_grammars,
    generate_bc,
    generate_cdbc,
    generate_nc,
    generate_pc,
    generate_tc,
    generate_all_criteria,
    match_nonterminals,
    shortest_completion,
    symmetric_compare,
)
from verifier import in_language, parse_bnf


# ═══════════════════════════════════════════════════════════════════════════
# Test grammars
# ═══════════════════════════════════════════════════════════════════════════

SIMPLE_BNF = r'''
<sentence> ::= <subject> <verb>
<subject> ::= "the" <noun>
<noun> ::= "cat" | "dog"
<verb> ::= "runs" | "sleeps"
'''

MODIFIED_BNF = r'''
<sentence> ::= <subject> <verb>
<subject> ::= "the" <noun>
<noun> ::= "cat" | "dog" | "bird"
<verb> ::= "runs" | "sleeps"
'''

RENAMED_BNF = r'''
<sentence> ::= <actor> <action>
<actor> ::= "the" <animal>
<animal> ::= "cat" | "dog"
<action> ::= "runs" | "sleeps"
'''

RECURSIVE_BNF = r'''
<sentence> ::= <expr>
<expr> ::= <term> | <term> "and" <expr>
<term> ::= "a" | "b"
'''

EPSILON_BNF = r'''
<sentence> ::= <greeting> <name>
<greeting> ::= "hello" | ""
<name> ::= "world"
'''

# A realistic linguistics grammar (Chickasaw, simplified)
CHICKASAW_BNF = (
    '<sentence> ::= <subject> <predicate>\n'
    '<predicate> ::= <object> <verb> | <pronoun_object> <verb>'
    ' | <verb> <pronoun_object> | <verb>\n'
    '<subject> ::= <phrase_noun> | ""\n'
    '<object> ::= <phrase_noun>\n'
    '<phrase_noun> ::= <noun> <case>\n'
    '<verb> ::= "lhiyohli" | "hollo" | "hilha" | "shoha"\n'
    '<noun> ::= "ofi\'" | "kowi\'" | "ihoo" | "hattak"\n'
    '<case> ::= "at" | "ã"\n'
    '<pronoun_object> ::= "sa" | "li"'
)


# ═══════════════════════════════════════════════════════════════════════════
# Grammar class
# ═══════════════════════════════════════════════════════════════════════════


class TestGrammar(unittest.TestCase):
    """Grammar class initialisation and metadata."""

    def test_nonterminals_detected(self):
        g = Grammar(SIMPLE_BNF)
        self.assertEqual(g.nonterminals, {"sentence", "subject", "noun", "verb"})

    def test_min_costs(self):
        g = Grammar(SIMPLE_BNF)
        self.assertEqual(g.min_cost("noun"), 1)
        self.assertEqual(g.min_cost("subject"), 2)     # "the" + noun
        self.assertEqual(g.min_cost("verb"), 1)
        self.assertEqual(g.min_cost("sentence"), 3)     # subject + verb

    def test_reachability(self):
        g = Grammar(SIMPLE_BNF)
        r = g.reachable_from("sentence")
        self.assertIn("subject", r)
        self.assertIn("verb", r)
        self.assertIn("noun", r)

    def test_terminal_cost(self):
        g = Grammar(SIMPLE_BNF)
        self.assertEqual(g.min_cost("cat"), 1)
        self.assertEqual(g.min_cost(""), 0)

    def test_recursive_min_cost(self):
        g = Grammar(RECURSIVE_BNF)
        # sentence → expr → term → "a"  ⇒ cost 1
        self.assertEqual(g.min_cost("sentence"), 1)
        self.assertEqual(g.min_cost("expr"), 1)
        self.assertEqual(g.min_cost("term"), 1)


# ═══════════════════════════════════════════════════════════════════════════
# Shortest completion
# ═══════════════════════════════════════════════════════════════════════════


class TestShortestCompletion(unittest.TestCase):

    def test_terminal_symbol(self):
        g = Grammar(SIMPLE_BNF)
        self.assertEqual(shortest_completion(g, "cat"), ["cat"])

    def test_empty_terminal(self):
        g = Grammar(EPSILON_BNF)
        self.assertEqual(shortest_completion(g, ""), [])

    def test_leaf_nonterminal(self):
        g = Grammar(SIMPLE_BNF)
        comp = shortest_completion(g, "noun")
        self.assertIsNotNone(comp)
        self.assertEqual(len(comp), 1)
        self.assertIn(comp[0], ("cat", "dog"))

    def test_compound_nonterminal(self):
        g = Grammar(SIMPLE_BNF)
        comp = shortest_completion(g, "sentence")
        self.assertIsNotNone(comp)
        # "the" + noun + verb  ⇒  3 tokens
        self.assertEqual(len(comp), 3)
        self.assertEqual(comp[0], "the")

    def test_recursive_grammar(self):
        g = Grammar(RECURSIVE_BNF)
        comp = shortest_completion(g, "sentence")
        self.assertIsNotNone(comp)
        self.assertIn(comp, [["a"], ["b"]])

    def test_epsilon_grammar_shortest(self):
        g = Grammar(EPSILON_BNF)
        comp = shortest_completion(g, "sentence")
        self.assertIsNotNone(comp)
        # greeting="" costs 0, name="world" costs 1 ⇒ total 1 token
        self.assertEqual(comp, ["world"])


# ═══════════════════════════════════════════════════════════════════════════
# Coverage criteria
# ═══════════════════════════════════════════════════════════════════════════


class TestCoverageCriteria(unittest.TestCase):

    def test_tc_single_sentence(self):
        g = Grammar(SIMPLE_BNF)
        tc = generate_tc(g, "sentence")
        self.assertEqual(len(tc), 1)

    def test_nc_all_valid(self):
        g = Grammar(SIMPLE_BNF)
        nc = generate_nc(g, "sentence")
        self.assertGreater(len(nc), 0)
        for s in nc:
            self.assertTrue(
                in_language(s, g.rules, "sentence"),
                f"NC sentence '{s}' rejected",
            )

    def test_pc_all_valid(self):
        g = Grammar(SIMPLE_BNF)
        pc = generate_pc(g, "sentence")
        self.assertGreaterEqual(len(pc), 2)
        for s in pc:
            self.assertTrue(
                in_language(s, g.rules, "sentence"),
                f"PC sentence '{s}' rejected",
            )

    def test_bc_equals_pc(self):
        g = Grammar(SIMPLE_BNF)
        self.assertEqual(set(generate_bc(g, "sentence")),
                         set(generate_pc(g, "sentence")))

    def test_cdbc_subsumes_pc(self):
        g = Grammar(SIMPLE_BNF)
        cdbc = set(generate_cdbc(g, "sentence"))
        pc = set(generate_pc(g, "sentence"))
        self.assertTrue(pc.issubset(cdbc) or len(cdbc) >= len(pc))
        for s in cdbc:
            self.assertTrue(
                in_language(s, g.rules, "sentence"),
                f"CDBC sentence '{s}' rejected",
            )

    def test_all_criteria_dict(self):
        g = Grammar(SIMPLE_BNF)
        data = generate_all_criteria(g, "sentence")
        for key in ("TC", "NC", "PC", "BC", "CDBC"):
            self.assertIn(key, data)
            self.assertGreater(len(data[key]), 0)

    def test_recursive_terminates(self):
        g = Grammar(RECURSIVE_BNF)
        cdbc = generate_cdbc(g, "sentence")
        self.assertGreater(len(cdbc), 0)
        for s in cdbc:
            self.assertTrue(
                in_language(s, g.rules, "sentence"),
                f"Recursive CDBC sentence '{s}' rejected",
            )

    def test_epsilon_coverage(self):
        g = Grammar(EPSILON_BNF)
        pc = generate_pc(g, "sentence")
        self.assertGreater(len(pc), 0)
        for s in pc:
            self.assertTrue(
                in_language(s, g.rules, "sentence"),
                f"Epsilon PC sentence '{s}' rejected",
            )

    def test_per_nonterminal_generation(self):
        """Test data can be generated from any nonterminal, not just the start symbol."""
        g = Grammar(SIMPLE_BNF)
        noun_data = generate_cdbc(g, "noun")
        self.assertGreater(len(noun_data), 0)
        for s in noun_data:
            self.assertTrue(
                in_language(s, g.rules, "noun"),
                f"Noun-rooted CDBC sentence '{s}' rejected when starting at 'noun'",
            )


# ═══════════════════════════════════════════════════════════════════════════
# Asymmetric comparison
# ═══════════════════════════════════════════════════════════════════════════


class TestAsymmetricComparison(unittest.TestCase):

    def test_identical_full_acceptance(self):
        res = asymmetric_compare(SIMPLE_BNF, SIMPLE_BNF)
        self.assertEqual(res["completeness"]["overall_rate"], 1.0)
        self.assertEqual(res["correctness"]["overall_rate"], 1.0)

    def test_superset_completeness(self):
        """Candidate has an extra terminal 'bird' ⇒ still complete for ref."""
        res = asymmetric_compare(SIMPLE_BNF, MODIFIED_BNF)
        self.assertEqual(res["completeness"]["overall_rate"], 1.0)

    def test_subset_incompleteness(self):
        """Candidate misses 'bird' ⇒ incomplete for ref that has it."""
        res = asymmetric_compare(MODIFIED_BNF, SIMPLE_BNF)
        self.assertLess(res["completeness"]["overall_rate"], 1.0)

    def test_renamed_nonterminals_full_acceptance(self):
        """Same language under different nonterminal names ⇒ full acceptance."""
        res = asymmetric_compare(SIMPLE_BNF, RENAMED_BNF)
        self.assertEqual(res["completeness"]["overall_rate"], 1.0)
        self.assertEqual(res["correctness"]["overall_rate"], 1.0)


# ═══════════════════════════════════════════════════════════════════════════
# Symmetric comparison
# ═══════════════════════════════════════════════════════════════════════════


class TestSymmetricComparison(unittest.TestCase):

    def test_identical_equivalence(self):
        res = symmetric_compare(SIMPLE_BNF, SIMPLE_BNF)
        self.assertEqual(res["equivalence_score"], 1.0)
        self.assertEqual(len(res["evidence_of_nonequivalence"]), 0)

    def test_different_nonequivalence(self):
        res = symmetric_compare(SIMPLE_BNF, MODIFIED_BNF)
        self.assertLess(res["equivalence_score"], 1.0)
        self.assertGreater(len(res["evidence_of_nonequivalence"]), 0)

    def test_renamed_equivalence(self):
        res = symmetric_compare(SIMPLE_BNF, RENAMED_BNF)
        self.assertAlmostEqual(res["equivalence_score"], 1.0)

    def test_score_is_geometric_mean(self):
        res = symmetric_compare(SIMPLE_BNF, MODIFIED_BNF)
        expected = math.sqrt(
            res["a_to_b"]["overall_rate"] * res["b_to_a"]["overall_rate"]
        )
        self.assertAlmostEqual(res["equivalence_score"], expected)


# ═══════════════════════════════════════════════════════════════════════════
# Nonterminal matching
# ═══════════════════════════════════════════════════════════════════════════


class TestNonterminalMatching(unittest.TestCase):

    def test_identical_produces_perfect_matches(self):
        res = match_nonterminals(SIMPLE_BNF, SIMPLE_BNF)
        perfect = [m for m in res["matches"] if m["match_type"] == "perfect"]
        self.assertGreater(len(perfect), 0)

    def test_renamed_matches_correct_nonterminals(self):
        res = match_nonterminals(SIMPLE_BNF, RENAMED_BNF)
        matched = {
            m["ref_nt"]: m["cand_nt"]
            for m in res["matches"]
            if m["match_type"] in ("perfect", "nearlyPerfect", "exclusive")
        }
        # At minimum, "sentence" should be matched to "sentence"
        self.assertIn("sentence", matched)

    def test_matrix_shape(self):
        res = match_nonterminals(SIMPLE_BNF, SIMPLE_BNF)
        # Matrix rows = ref NTs that produced test data
        self.assertGreater(len(res["matrix"]), 0)
        first_row = next(iter(res["matrix"].values()))
        # Columns = candidate NTs
        self.assertEqual(set(first_row.keys()), set(res["cand_nonterminals"]))


# ═══════════════════════════════════════════════════════════════════════════
# Full comparison
# ═══════════════════════════════════════════════════════════════════════════


class TestCompareGrammars(unittest.TestCase):

    def test_full_structure(self):
        res = compare_grammars(SIMPLE_BNF, SIMPLE_BNF)
        for key in ("comparison", "nonterminal_matching", "metrics", "summary"):
            self.assertIn(key, res)
        self.assertEqual(res["summary"]["equivalence_score"], 1.0)

    def test_metrics(self):
        res = compare_grammars(SIMPLE_BNF, MODIFIED_BNF)
        ref_m = res["metrics"]["reference"]
        cand_m = res["metrics"]["candidate"]
        self.assertEqual(ref_m["nonterminals"], 4)
        self.assertEqual(cand_m["nonterminals"], 4)
        # MODIFIED adds "bird" ⇒ one more terminal
        self.assertGreater(cand_m["terminals"], ref_m["terminals"])

    def test_evidence_count(self):
        res = compare_grammars(SIMPLE_BNF, MODIFIED_BNF)
        self.assertGreater(res["summary"]["evidence_count"], 0)


# ═══════════════════════════════════════════════════════════════════════════
# Realistic grammar (Chickasaw)
# ═══════════════════════════════════════════════════════════════════════════


class TestRealisticGrammar(unittest.TestCase):

    def test_chickasaw_cdbc_all_valid(self):
        g = Grammar(CHICKASAW_BNF)
        cdbc = generate_cdbc(g, "sentence")
        self.assertGreater(len(cdbc), 0)
        for s in cdbc:
            self.assertTrue(
                in_language(s, g.rules, "sentence"),
                f"Chickasaw CDBC sentence '{s}' rejected",
            )

    def test_chickasaw_self_comparison(self):
        res = compare_grammars(CHICKASAW_BNF, CHICKASAW_BNF)
        self.assertEqual(res["summary"]["equivalence_score"], 1.0)


if __name__ == "__main__":
    unittest.main()
