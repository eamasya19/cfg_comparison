#!/usr/bin/env python3
"""Tests for the coverage-driven puzzle-BNF comparison framework."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cfg_comparison import (
    Grammar,
    asymmetric_compare,
    compare_grammars,
    compare_parse_trees,
    generate_all_criteria,
    generate_bc,
    generate_cdbc,
    generate_nc,
    generate_pc,
    generate_tc,
    match_nonterminals,
    shortest_completion,
    symmetric_compare,
)
from visualization import (
    generate_comparison_plots,
    plot_acceptance_matrix,
    plot_counterexample_counts,
    plot_nonterminal_acceptance_heatmap,
    plot_parse_tree_metrics,
    plot_test_set_sizes,
)
from verifier import (
    BNFError,
    BNFParseError,
    UnsupportedGrammarError,
    in_language,
    parse_bnf,
    parse_trees,
)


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


class TestStrictBNFParsing(unittest.TestCase):
    def test_undefined_nonterminal_is_rejected(self):
        with self.assertRaises(BNFParseError):
            parse_bnf('<sentence> ::= <missing>')

    def test_unsupported_rhs_text_is_rejected(self):
        with self.assertRaises(BNFParseError):
            parse_bnf('<sentence> ::= "a" GARBAGE')

    def test_malformed_line_is_rejected(self):
        with self.assertRaises(BNFParseError):
            parse_bnf('sentence -> "a"')

    def test_missing_start_symbol_is_rejected(self):
        with self.assertRaises(BNFError):
            Grammar('<word> ::= "a"')

    def test_unproductive_start_symbol_is_rejected(self):
        with self.assertRaises(BNFError):
            Grammar('<sentence> ::= <a>\n<a> ::= <a>')

    def test_left_recursion_assumption_is_validated(self):
        with self.assertRaises(UnsupportedGrammarError):
            Grammar('<sentence> ::= <sentence> "a" | "a"')


class TestGrammarMetadata(unittest.TestCase):
    def test_nonterminals_detected(self):
        grammar = Grammar(SIMPLE_BNF)
        self.assertEqual(
            grammar.nonterminals, {"sentence", "subject", "noun", "verb"}
        )

    def test_min_costs(self):
        grammar = Grammar(SIMPLE_BNF)
        self.assertEqual(grammar.min_cost("noun"), 1)
        self.assertEqual(grammar.min_cost("subject"), 2)
        self.assertEqual(grammar.min_cost("sentence"), 3)

    def test_recursive_min_cost(self):
        grammar = Grammar(RECURSIVE_BNF)
        self.assertEqual(grammar.min_cost("sentence"), 1)
        self.assertEqual(grammar.min_cost("expr"), 1)

    def test_reachability(self):
        reachable = Grammar(SIMPLE_BNF).reachable_from("sentence")
        self.assertEqual(reachable, {"subject", "noun", "verb"})


class TestShortestCompletion(unittest.TestCase):
    def test_terminal(self):
        self.assertEqual(shortest_completion(Grammar(SIMPLE_BNF), "cat"), ["cat"])

    def test_epsilon(self):
        grammar = Grammar(EPSILON_BNF)
        self.assertEqual(shortest_completion(grammar, "sentence"), ["world"])

    def test_right_recursive_grammar(self):
        completion = shortest_completion(Grammar(RECURSIVE_BNF), "sentence")
        self.assertIn(completion, (["a"], ["b"]))


class TestParseTrees(unittest.TestCase):
    def test_membership_uses_parse_tree_parser(self):
        grammar = parse_bnf(SIMPLE_BNF)
        self.assertTrue(in_language("the cat runs", grammar))
        self.assertFalse(in_language("the bird runs", grammar))

    def test_tree_contains_spans_and_productions(self):
        tree = parse_trees("thecatruns", parse_bnf(SIMPLE_BNF))[0]
        self.assertEqual((tree.start, tree.end), (0, len("thecatruns")))
        self.assertEqual(tree.symbol, "sentence")
        self.assertEqual(tree.production_index, 0)
        self.assertIn("(noun 'cat')", tree.bracketed())

    def test_right_recursion_parses(self):
        grammar = parse_bnf(RECURSIVE_BNF)
        trees = parse_trees("aandbandb", grammar, max_trees=8)
        self.assertGreater(len(trees), 0)

    def test_epsilon_tree_parses(self):
        grammar = parse_bnf(EPSILON_BNF)
        trees = parse_trees("world", grammar)
        self.assertEqual(len(trees), 1)
        self.assertTrue(in_language("world", grammar))


class TestCoverageCriteria(unittest.TestCase):
    def test_tc_single_sentence(self):
        self.assertEqual(len(generate_tc(Grammar(SIMPLE_BNF), "sentence")), 1)

    def test_nc_valid(self):
        grammar = Grammar(SIMPLE_BNF)
        for sentence in generate_nc(grammar, "sentence"):
            self.assertTrue(in_language(sentence, grammar.rules))

    def test_pc_valid(self):
        grammar = Grammar(SIMPLE_BNF)
        tests = generate_pc(grammar, "sentence")
        self.assertGreaterEqual(len(tests), 2)
        for sentence in tests:
            self.assertTrue(in_language(sentence, grammar.rules))

    def test_bc_equals_pc_for_pure_bnf(self):
        grammar = Grammar(SIMPLE_BNF)
        self.assertEqual(
            set(generate_bc(grammar, "sentence")),
            set(generate_pc(grammar, "sentence")),
        )

    def test_cdbc_contains_pc_witnesses(self):
        grammar = Grammar(SIMPLE_BNF)
        self.assertTrue(
            set(generate_pc(grammar, "sentence")).issubset(
                set(generate_cdbc(grammar, "sentence"))
            )
        )

    def test_cdbc_right_recursion_terminates(self):
        grammar = Grammar(RECURSIVE_BNF)
        tests = generate_cdbc(grammar, "sentence")
        self.assertGreater(len(tests), 0)
        for sentence in tests:
            self.assertTrue(in_language(sentence, grammar.rules))

    def test_all_criteria_are_available(self):
        data = generate_all_criteria(Grammar(SIMPLE_BNF), "sentence")
        self.assertEqual(set(data), {"TC", "NC", "PC", "BC", "CDBC"})

    def test_generation_from_nonterminal(self):
        grammar = Grammar(SIMPLE_BNF)
        tests = generate_cdbc(grammar, "noun")
        self.assertEqual(set(tests), {"cat", "dog"})


class TestCDBCPrimaryComparison(unittest.TestCase):
    def test_identical_full_acceptance(self):
        result = asymmetric_compare(SIMPLE_BNF, SIMPLE_BNF)
        self.assertEqual(result["completeness"]["primary_criterion"], "CDBC")
        self.assertEqual(result["completeness"]["primary_rate"], 1.0)
        self.assertEqual(result["correctness"]["primary_rate"], 1.0)

    def test_reference_to_candidate_is_completeness(self):
        result = asymmetric_compare(MODIFIED_BNF, SIMPLE_BNF)
        self.assertLess(result["completeness"]["primary_rate"], 1.0)
        self.assertIn("thebirdruns", result["completeness"]["rejected_examples"])

    def test_candidate_to_reference_is_correctness(self):
        result = asymmetric_compare(SIMPLE_BNF, MODIFIED_BNF)
        self.assertLess(result["correctness"]["primary_rate"], 1.0)

    def test_cdbc_not_overlapping_criterion_sum_is_primary(self):
        gold = '<sentence> ::= "a" | "b" | "c"'
        candidate = '<sentence> ::= "a" | "b"'
        result = asymmetric_compare(gold, candidate)
        self.assertAlmostEqual(result["completeness"]["primary_rate"], 2 / 3)
        self.assertEqual(result["completeness"]["primary_total_tests"], 3)

    def test_other_criteria_are_diagnostic(self):
        result = asymmetric_compare(SIMPLE_BNF, SIMPLE_BNF)
        self.assertEqual(
            set(result["completeness"]["criterion_rates"]),
            {"TC", "NC", "PC", "BC", "CDBC"},
        )

    def test_no_combined_scalar(self):
        result = symmetric_compare(SIMPLE_BNF, SIMPLE_BNF)
        self.assertNotIn("equivalence_score", result)
        self.assertTrue(result["no_cdbc_counterexample_found"])

    def test_all_rejections_are_retained(self):
        alternatives = " | ".join(f'"x{i}"' for i in range(60))
        gold = f"<sentence> ::= {alternatives}"
        candidate = '<sentence> ::= "x0"'
        result = asymmetric_compare(gold, candidate)
        self.assertEqual(
            len(result["completeness"]["rejected_examples"]), 59
        )

    def test_renamed_nonterminals_same_surface_language(self):
        result = asymmetric_compare(SIMPLE_BNF, RENAMED_BNF)
        self.assertEqual(result["completeness"]["primary_rate"], 1.0)
        self.assertEqual(result["correctness"]["primary_rate"], 1.0)


class TestNonterminalMatching(unittest.TestCase):
    def test_identical_has_perfect_matches(self):
        result = match_nonterminals(SIMPLE_BNF, SIMPLE_BNF)
        perfect = [m for m in result["matches"] if m["match_type"] == "perfect"]
        self.assertGreater(len(perfect), 0)

    def test_renamed_mapping(self):
        result = match_nonterminals(SIMPLE_BNF, RENAMED_BNF)
        mapping = {
            match["cand_nt"]: match["ref_nt"]
            for match in result["matches"]
            if match["cand_nt"] and match["ref_nt"] != "*"
        }
        self.assertEqual(mapping["animal"], "noun")
        self.assertEqual(mapping["action"], "verb")

    def test_matrix_columns(self):
        result = match_nonterminals(SIMPLE_BNF, SIMPLE_BNF)
        first_row = next(iter(result["matrix"].values()))
        self.assertEqual(set(first_row), set(result["cand_nonterminals"]))


class TestParseTreeComparison(unittest.TestCase):
    def test_identical_tree_agreement(self):
        result = compare_parse_trees(SIMPLE_BNF, SIMPLE_BNF)
        self.assertEqual(result["analysis_coverage"], 1.0)
        self.assertEqual(result["unlabeled_constituent_micro"]["f1"], 1.0)
        self.assertEqual(
            result["mapped_labeled_constituent_micro"]["f1"], 1.0
        )
        self.assertEqual(result["exact_unlabeled_tree_rate"], 1.0)

    def test_renamed_tree_labels_are_mapped(self):
        result = compare_parse_trees(SIMPLE_BNF, RENAMED_BNF)
        self.assertEqual(result["unlabeled_constituent_micro"]["f1"], 1.0)
        self.assertEqual(
            result["mapped_labeled_constituent_micro"]["f1"], 1.0
        )

    def test_same_surface_language_different_analysis_is_detected(self):
        gold = r'''
<sentence> ::= <prefix> <root>
<prefix> ::= "a"
<root> ::= "b"
'''
        flat = '<sentence> ::= "a" "b"'
        language = symmetric_compare(gold, flat)
        self.assertTrue(language["no_cdbc_counterexample_found"])
        trees = compare_parse_trees(gold, flat)
        self.assertLess(trees["unlabeled_constituent_micro"]["f1"], 1.0)
        self.assertLess(
            trees["mapped_labeled_constituent_micro"]["f1"], 1.0
        )

    def test_rejected_gold_witnesses_are_excluded_and_reported(self):
        result = compare_parse_trees(MODIFIED_BNF, SIMPLE_BNF)
        self.assertLess(result["analysis_coverage"], 1.0)
        self.assertIn("thebirdruns", result["candidate_rejections"])


class TestFullComparison(unittest.TestCase):
    def test_full_structure(self):
        result = compare_grammars(SIMPLE_BNF, SIMPLE_BNF)
        self.assertEqual(
            set(result),
            {
                "comparison",
                "parse_tree_comparison",
                "nonterminal_matching",
                "metrics",
                "summary",
                "assumptions",
            },
        )
        self.assertNotIn("equivalence_score", result["summary"])
        self.assertEqual(result["summary"]["ref_to_cand_cdbc_rate"], 1.0)

    def test_metrics(self):
        result = compare_grammars(SIMPLE_BNF, MODIFIED_BNF)
        self.assertEqual(result["metrics"]["reference"]["nonterminals"], 4)
        self.assertGreater(
            result["metrics"]["candidate"]["terminals"],
            result["metrics"]["reference"]["terminals"],
        )

    def test_chickasaw_self_comparison(self):
        result = compare_grammars(CHICKASAW_BNF, CHICKASAW_BNF)
        self.assertTrue(result["summary"]["no_cdbc_counterexample_found"])
        self.assertEqual(
            result["summary"]["mapped_labeled_constituent_micro_f1"], 1.0
        )


class TestVisualizations(unittest.TestCase):
    def setUp(self):
        self.result = compare_grammars(SIMPLE_BNF, MODIFIED_BNF)

    def test_individual_plot_functions_create_files(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            paths = [
                plot_test_set_sizes(self.result, output / "sizes.png"),
                plot_acceptance_matrix(self.result, output / "acceptance.png"),
                plot_nonterminal_acceptance_heatmap(
                    self.result, output / "nonterminals.png"
                ),
                plot_parse_tree_metrics(self.result, output / "trees.png"),
                plot_counterexample_counts(self.result, output / "counts.png"),
            ]
            for path in paths:
                self.assertTrue(path.exists())
                self.assertGreater(path.stat().st_size, 0)

    def test_generate_comparison_plots_writes_guide(self):
        with tempfile.TemporaryDirectory() as directory:
            paths = generate_comparison_plots(
                self.result,
                directory,
                reference_label="Gold",
                candidate_label="Candidate",
                file_format="svg",
            )
            expected = {
                "test_set_sizes",
                "acceptance_matrix",
                "nonterminal_heatmap",
                "parse_tree_metrics",
                "counterexample_counts",
                "plot_guide",
                "plot_manifest",
            }
            self.assertEqual(set(paths), expected)
            for path in paths.values():
                self.assertTrue(Path(path).exists())
            guide = Path(paths["plot_guide"]).read_text(encoding="utf-8")
            self.assertIn("Gold", guide)
            self.assertIn("Candidate", guide)
            self.assertIn("acceptance_matrix.svg", guide)


    def test_generate_selected_plots_only(self):
        with tempfile.TemporaryDirectory() as directory:
            paths = generate_comparison_plots(
                self.result,
                directory,
                selected_plots=["acceptance_matrix", "counterexample_counts"],
                write_guide=False,
            )
            self.assertEqual(
                set(paths),
                {"acceptance_matrix", "counterexample_counts", "plot_manifest"},
            )
            self.assertFalse((Path(directory) / "test_set_sizes.png").exists())
            manifest = json.loads(
                Path(paths["plot_manifest"]).read_text(encoding="utf-8")
            )
            self.assertEqual(
                set(manifest["plots"]),
                {"acceptance_matrix", "counterexample_counts"},
            )

    def test_run_comparison_cli_generates_plots(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            ref_path = root / "gold.bnf"
            cand_path = root / "candidate.bnf"
            result_path = root / "result.json"
            plots_dir = root / "figures"
            ref_path.write_text(SIMPLE_BNF, encoding="utf-8")
            cand_path.write_text(MODIFIED_BNF, encoding="utf-8")

            completed = subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).with_name("run_comparison.py")),
                    "--ref-file",
                    str(ref_path),
                    "--cand-file",
                    str(cand_path),
                    "--output",
                    str(result_path),
                    "--plots-dir",
                    str(plots_dir),
                    "--plot",
                    "acceptance",
                    "--plot",
                    "parse-trees",
                    "--pretty",
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            payload = json.loads(result_path.read_text(encoding="utf-8"))
            self.assertEqual(
                set(payload["plots"]),
                {"acceptance_matrix", "parse_tree_metrics", "plot_guide", "plot_manifest"},
            )
            for output_path in payload["plots"].values():
                self.assertTrue(Path(output_path).exists())

    def test_run_comparison_cli_regenerates_plots_from_json(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            result_path = root / "saved.json"
            result_path.write_text(
                json.dumps(self.result, ensure_ascii=False), encoding="utf-8"
            )
            plots_dir = root / "regenerated"
            completed = subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).with_name("run_comparison.py")),
                    "--result-file",
                    str(result_path),
                    "--plots-dir",
                    str(plots_dir),
                    "--plot",
                    "counterexamples",
                    "--no-plot-guide",
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            stdout_payload = json.loads(completed.stdout)
            self.assertEqual(
                set(stdout_payload["plots"]),
                {"counterexample_counts", "plot_manifest"},
            )
            self.assertTrue((plots_dir / "counterexample_counts.png").exists())


if __name__ == "__main__":
    unittest.main()
