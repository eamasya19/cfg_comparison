#!/usr/bin/env python3
"""
CFG Comparison CLI
==================

Compare two context-free grammars supplied as BNF strings.

Examples
--------
    # Symmetric comparison (default: full)
    python run_comparison.py \\
        --ref '<sentence> ::= "hello" "world"' \\
        --cand '<sentence> ::= "hello" "world"' \\
        --pretty

    # Asymmetric comparison only
    python run_comparison.py \\
        --ref '<sentence> ::= "a" | "b"' \\
        --cand '<sentence> ::= "a"' \\
        --mode asymmetric --pretty

    # Nonterminal matching only
    python run_comparison.py \\
        --ref '<sentence> ::= <noun> <verb>
               <noun> ::= "cat" | "dog"
               <verb> ::= "runs"' \\
        --cand '<sentence> ::= <actor> <action>
               <actor> ::= "cat" | "dog"
               <action> ::= "runs"' \\
        --mode match --pretty
"""

from __future__ import annotations

import argparse
import json
import sys

from cfg_comparison import (
    asymmetric_compare,
    compare_grammars,
    match_nonterminals,
    symmetric_compare,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Compare two context-free grammars given as BNF strings.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--ref",
        required=True,
        help="Reference grammar as a BNF string.",
    )
    parser.add_argument(
        "--cand",
        required=True,
        help="Candidate grammar as a BNF string.",
    )
    parser.add_argument(
        "--start",
        default="sentence",
        help="Start symbol (default: sentence).",
    )
    parser.add_argument(
        "--mode",
        choices=["full", "asymmetric", "symmetric", "match"],
        default="full",
        help="Comparison mode (default: full).",
    )
    parser.add_argument(
        "-o",
        "--output",
        default=None,
        help="Write JSON output to this file (default: stdout).",
    )
    parser.add_argument(
        "--pretty",
        action="store_true",
        help="Pretty-print the JSON output.",
    )

    args = parser.parse_args()

    dispatch = {
        "full": compare_grammars,
        "asymmetric": asymmetric_compare,
        "symmetric": symmetric_compare,
        "match": match_nonterminals,
    }

    result = dispatch[args.mode](args.ref, args.cand, args.start)

    indent = 2 if args.pretty else None
    payload = json.dumps(result, indent=indent, ensure_ascii=False)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(payload + "\n")
        print(f"Results written to {args.output}", file=sys.stderr)
    else:
        print(payload)


if __name__ == "__main__":
    main()
