#!/usr/bin/env python3
"""Command-line interface for coverage-driven BNF comparison and plotting.

The script can either:

1. compare two BNF files/strings and optionally create figures; or
2. load a previously saved full comparison JSON file and regenerate figures.

Examples
--------
Compare and generate all figures::

    python run_comparison.py \
      --ref-file golden.bnf \
      --cand-file candidate.bnf \
      --output result.json \
      --plots \
      --pretty

Generate selected figures in a specific directory::

    python run_comparison.py \
      --ref-file golden.bnf \
      --cand-file candidate.bnf \
      --plots-dir figures \
      --plot acceptance \
      --plot nonterminals \
      --plot-format pdf

Regenerate figures from saved results without rerunning the comparison::

    python run_comparison.py \
      --result-file result.json \
      --plots-dir figures_from_json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Callable

from cfg_comparison import (
    asymmetric_compare,
    compare_grammars,
    compare_parse_trees,
    match_nonterminals,
    symmetric_compare,
)

PLOT_CLI_CHOICES = (
    "all",
    "test-set-sizes",
    "acceptance",
    "nonterminals",
    "parse-trees",
    "counterexamples",
)

PLOT_KEY_MAP = {
    "test-set-sizes": "test_set_sizes",
    "acceptance": "acceptance_matrix",
    "nonterminals": "nonterminal_heatmap",
    "parse-trees": "parse_tree_metrics",
    "counterexamples": "counterexample_counts",
}


def _read_grammar(inline: str | None, file_path: str | None, label: str) -> str:
    if (inline is None) == (file_path is None):
        raise ValueError(f"Provide exactly one of --{label} or --{label}-file")
    if inline is not None:
        return inline
    assert file_path is not None
    return Path(file_path).read_text(encoding="utf-8")


def _load_result(path: str) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("--result-file must contain a JSON object")
    required = {"comparison", "parse_tree_comparison", "nonterminal_matching"}
    missing = sorted(required - set(payload))
    if missing:
        raise ValueError(
            "--result-file is not a full comparison result; missing: "
            + ", ".join(missing)
        )
    return payload


def _default_plots_dir(args: argparse.Namespace) -> Path:
    if args.output:
        output = Path(args.output)
        return output.parent / f"{output.stem}_plots"
    if args.result_file:
        result_path = Path(args.result_file)
        return result_path.parent / f"{result_path.stem}_plots"
    return Path("comparison_plots")


def _selected_plot_keys(plot_args: list[str] | None) -> list[str] | None:
    """Translate CLI plot names to visualization module keys.

    ``None`` means all plots. Repeated names are deduplicated while preserving
    the canonical plotting order inside ``visualization.py``.
    """
    if not plot_args or "all" in plot_args:
        return None
    return [PLOT_KEY_MAP[name] for name in plot_args]


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Compare a reference and candidate puzzle BNF using CDBC as the "
            "primary systematic criterion, with optional paper-style figures."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Quick graph command:\n"
            "  python run_comparison.py --ref-file gold.bnf "
            "--cand-file candidate.bnf --plots --pretty\n\n"
            "By default --plots writes to result_plots/ when --output result.json "
            "is used, otherwise to comparison_plots/."
        ),
    )

    parser.add_argument(
        "--result-file",
        help=(
            "Load a previously saved full comparison JSON result instead of "
            "rerunning grammar comparison. Intended for figure regeneration."
        ),
    )

    ref_group = parser.add_mutually_exclusive_group(required=False)
    ref_group.add_argument("--ref", help="Reference BNF as an inline string.")
    ref_group.add_argument("--ref-file", help="Path to the reference BNF file.")

    cand_group = parser.add_mutually_exclusive_group(required=False)
    cand_group.add_argument("--cand", help="Candidate BNF as an inline string.")
    cand_group.add_argument("--cand-file", help="Path to the candidate BNF file.")

    parser.add_argument(
        "--start", default="sentence", help="Start symbol (default: sentence)."
    )
    parser.add_argument(
        "--mode",
        choices=["full", "asymmetric", "symmetric", "match", "trees"],
        default="full",
        help="Analysis to run (default: full). Figures require full mode.",
    )
    parser.add_argument(
        "--max-parse-trees",
        type=int,
        default=32,
        help=(
            "Maximum parses retained per grammar and sentence during "
            "parse-tree comparison (default: 32)."
        ),
    )
    parser.add_argument("-o", "--output", help="Write JSON output to this file.")
    parser.add_argument(
        "--pretty", action="store_true", help="Pretty-print JSON output."
    )

    plot_group = parser.add_argument_group("figure generation")
    plot_group.add_argument(
        "--plots",
        action="store_true",
        help=(
            "Generate all paper-style figures. The output directory is derived "
            "from --output, --result-file, or defaults to comparison_plots/."
        ),
    )
    plot_group.add_argument(
        "--plots-dir",
        help="Generate figures in this explicit directory.",
    )
    plot_group.add_argument(
        "--plot",
        action="append",
        choices=PLOT_CLI_CHOICES,
        help=(
            "Generate only a selected figure; repeat this option for several. "
            "Choices: " + ", ".join(PLOT_CLI_CHOICES) + "."
        ),
    )
    plot_group.add_argument(
        "--plot-format",
        choices=["png", "pdf", "svg"],
        default="png",
        help="Figure format (default: png; PDF/SVG are recommended for papers).",
    )
    plot_group.add_argument(
        "--plot-dpi",
        type=int,
        default=200,
        help="Raster figure resolution (default: 200 dpi).",
    )
    plot_group.add_argument(
        "--ref-label",
        default="Reference",
        help="Human-readable reference label used in figures.",
    )
    plot_group.add_argument(
        "--cand-label",
        default="Candidate",
        help="Human-readable candidate label used in figures.",
    )
    plot_group.add_argument(
        "--no-plot-guide",
        action="store_true",
        help="Do not write the GitHub-readable PLOT_GUIDE.md file.",
    )
    plot_group.add_argument(
        "--no-heatmap-annotations",
        action="store_true",
        help="Do not print numeric acceptance values inside heatmap cells.",
    )
    return parser


def _validate_args(args: argparse.Namespace) -> None:
    grammar_input_present = any(
        value is not None
        for value in (args.ref, args.ref_file, args.cand, args.cand_file)
    )
    if args.result_file:
        if grammar_input_present:
            raise ValueError(
                "--result-file cannot be combined with --ref/--ref-file/--cand/--cand-file"
            )
        if args.mode != "full":
            raise ValueError("--result-file is only compatible with --mode full")
    else:
        _read_grammar(args.ref, args.ref_file, "ref")
        _read_grammar(args.cand, args.cand_file, "cand")

    plotting_requested = bool(args.plots or args.plots_dir or args.plot)
    if plotting_requested and args.mode != "full":
        raise ValueError("Figure generation requires --mode full")
    if args.plot_dpi <= 0:
        raise ValueError("--plot-dpi must be positive")
    if args.max_parse_trees <= 0:
        raise ValueError("--max-parse-trees must be positive")


def _run_comparison(args: argparse.Namespace) -> dict[str, Any]:
    if args.result_file:
        return _load_result(args.result_file)

    reference = _read_grammar(args.ref, args.ref_file, "ref")
    candidate = _read_grammar(args.cand, args.cand_file, "cand")

    if args.mode == "full":
        return compare_grammars(
            reference,
            candidate,
            args.start,
            max_trees_per_sentence=args.max_parse_trees,
        )
    if args.mode == "trees":
        return compare_parse_trees(
            reference,
            candidate,
            args.start,
            max_trees_per_sentence=args.max_parse_trees,
        )

    dispatch: dict[str, Callable[..., dict[str, Any]]] = {
        "asymmetric": asymmetric_compare,
        "symmetric": symmetric_compare,
        "match": match_nonterminals,
    }
    return dispatch[args.mode](reference, candidate, args.start)


def _add_plots(result: dict[str, Any], args: argparse.Namespace) -> None:
    plotting_requested = bool(args.plots or args.plots_dir or args.plot)
    if not plotting_requested:
        return

    # Import lazily so comparison-only usage does not require Matplotlib.
    try:
        from visualization import generate_comparison_plots
    except ImportError as exc:
        raise RuntimeError(
            "Figure generation requires matplotlib. Install it with: "
            "python -m pip install matplotlib"
        ) from exc

    output_dir = Path(args.plots_dir) if args.plots_dir else _default_plots_dir(args)
    result["plots"] = generate_comparison_plots(
        result,
        output_dir,
        reference_label=args.ref_label,
        candidate_label=args.cand_label,
        file_format=args.plot_format,
        dpi=args.plot_dpi,
        selected_plots=_selected_plot_keys(args.plot),
        write_guide=not args.no_plot_guide,
        annotate_heatmap=not args.no_heatmap_annotations,
    )

    print(f"Figures written to {output_dir.resolve()}", file=sys.stderr)
    for name, path in result["plots"].items():
        print(f"  {name}: {path}", file=sys.stderr)


def main() -> None:
    parser = _build_parser()
    args = parser.parse_args()

    try:
        _validate_args(args)
        result = _run_comparison(args)
        _add_plots(result, args)
    except Exception as exc:
        error_payload = {
            "ok": False,
            "error_type": type(exc).__name__,
            "error": str(exc),
        }
        print(json.dumps(error_payload, ensure_ascii=False, indent=2), file=sys.stderr)
        raise SystemExit(2) from exc

    payload = json.dumps(
        result,
        indent=2 if args.pretty else None,
        ensure_ascii=False,
    )
    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(payload + "\n", encoding="utf-8")
        print(f"Results written to {output_path}", file=sys.stderr)
    else:
        print(payload)


if __name__ == "__main__":
    main()
