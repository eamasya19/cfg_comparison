#!/usr/bin/env python3
"""Command-line interface for coverage-driven BNF comparison."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Callable

from cfg_comparison import (
    asymmetric_compare,
    compare_grammars,
    compare_parse_trees,
    match_nonterminals,
    symmetric_compare,
)


def _read_grammar(inline: str | None, file_path: str | None, label: str) -> str:
    if (inline is None) == (file_path is None):
        raise ValueError(
            f"Provide exactly one of --{label} or --{label}-file"
        )
    if inline is not None:
        return inline
    return Path(file_path).read_text(encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Compare a reference and candidate puzzle BNF using CDBC as the "
            "primary systematic criterion."
        )
    )
    ref_group = parser.add_mutually_exclusive_group(required=True)
    ref_group.add_argument("--ref", help="Reference BNF as an inline string.")
    ref_group.add_argument("--ref-file", help="Path to the reference BNF file.")

    cand_group = parser.add_mutually_exclusive_group(required=True)
    cand_group.add_argument("--cand", help="Candidate BNF as an inline string.")
    cand_group.add_argument("--cand-file", help="Path to the candidate BNF file.")

    parser.add_argument(
        "--start", default="sentence", help="Start symbol (default: sentence)."
    )
    parser.add_argument(
        "--mode",
        choices=["full", "asymmetric", "symmetric", "match", "trees"],
        default="full",
        help="Analysis to run (default: full).",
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
    args = parser.parse_args()

    try:
        reference = _read_grammar(args.ref, args.ref_file, "ref")
        candidate = _read_grammar(args.cand, args.cand_file, "cand")

        if args.mode == "full":
            result = compare_grammars(
                reference,
                candidate,
                args.start,
                max_trees_per_sentence=args.max_parse_trees,
            )
        elif args.mode == "trees":
            result = compare_parse_trees(
                reference,
                candidate,
                args.start,
                max_trees_per_sentence=args.max_parse_trees,
            )
        else:
            dispatch: dict[str, Callable[..., dict]] = {
                "asymmetric": asymmetric_compare,
                "symmetric": symmetric_compare,
                "match": match_nonterminals,
            }
            result = dispatch[args.mode](reference, candidate, args.start)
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
        Path(args.output).write_text(payload + "\n", encoding="utf-8")
        print(f"Results written to {args.output}", file=sys.stderr)
    else:
        print(payload)


if __name__ == "__main__":
    main()
