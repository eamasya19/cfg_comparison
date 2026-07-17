import re
import ast
import json
import unicodedata
import math
from collections import deque
from functools import lru_cache
from itertools import product
from dataclasses import dataclass
from typing import Dict, List, Tuple, Optional, Any, Set, Generator
from pathlib import Path

import pandas as pd

# ----------------------------
# Normalization helpers
# ----------------------------

def unicodeconverter(s: str) -> str:
    """
    Replaces unicode escape sequences (e.g. \\u00e9) with their corresponding unicode characters.
    
    Args:
        s (str): The input string containing unicode escapes.
    
    Returns:
        str: The converted string.
    """
    for x in re.findall(r"\\u([\da-f]{4})", s):
        s = s.replace(f"\\u{x}", chr(int(x, 16)))
    return s

def strip_accents(s: str) -> str:
    """
    Removes combining diacritical marks (accents) from a string.
    
    Args:
        s (str): The input string.
        
    Returns:
        str: The string without accents.
    """
    s = unicodeconverter(s)
    return ''.join(
        c for c in unicodedata.normalize('NFD', s)
        if unicodedata.category(c) != 'Mn'
    )

TRAIL_PUNCT_RE = re.compile(r"[.?!]+$")
INNER_PUNCT_RE = re.compile(r"[\"\'‘’“”\',;:!?()\[\]{}\-–—]+")

def normalize_example_for_bnf(s: str) -> str:
    """
    Normalizes an example sentence to match the BNF grammar format by stripping punctuation and lowercasing.
    
    Args:
        s (str): The original example sentence.
        
    Returns:
        str: The normalized sentence.
    """
    s = unicodeconverter(s).strip()
    s = TRAIL_PUNCT_RE.sub("", s)
    s = INNER_PUNCT_RE.sub("", s)
    s = " ".join(s.split())
    s = s.lower()
    return s

def norm(text: str) -> str:
    """
    Fully canonicalizes a string by stripping accents, all punctuation, spacing, and lowercasing.
    
    Args:
        text (str): The original text.
        
    Returns:
        str: The canonicalized string with no spaces or accents.
    """
    text = unicodeconverter(text)
    text = strip_accents(text)
    text = INNER_PUNCT_RE.sub("", text)
    text = re.sub(r"\s+", "", text)
    return text.lower()

def _canon(s: str) -> str:
    """
    Canonicalizes a terminal symbol from BNF rule definitions.
    
    Args:
        s (str): The terminal symbol string.
        
    Returns:
        str: The stripped lowercase string.
    """
    s = unicodeconverter(s)
    s = strip_accents(s)
    s = INNER_PUNCT_RE.sub("", s)
    s = re.sub(r"\s+", "", s)
    return s.lower().strip()

ALT_PAREN_RE = re.compile(r"\(([^()]+)\)")

def expand_parenthetical_alternations(s: str) -> list[str]:
    """
    Expands optional or alternating substrings in parentheses into multiple variants.
    e.g., "a (b/c) d" -> ["a b d", "a c d"].
    
    Args:
        s (str): The string with parenthetical blocks.
        
    Returns:
        list[str]: All possible expanded variations.
    """
    s = s.strip().replace("／", "/").replace("∕", "/")

    parts = []
    alts = []
    last = 0

    for m in ALT_PAREN_RE.finditer(s):
        parts.append(s[last:m.start()])
        raw = m.group(1)

        if "/" in raw:
            options = [opt.strip() for opt in raw.split("/") if opt.strip()]
            if not options:
                options = [m.group(0)]
        else:
            options = [m.group(0)]

        alts.append(options)
        last = m.end()

    parts.append(s[last:])

    if not alts:
        return [" ".join(s.split())]

    expanded = []
    for choice_tuple in product(*alts):
        out = []
        for i, chunk in enumerate(parts):
            out.append(chunk)
            if i < len(choice_tuple):
                out.append(choice_tuple[i])
        expanded.append("".join(out))

    return [" ".join(x.split()) for x in expanded]

# ----------------------------
# 1. parse_bnf
# ----------------------------
def parse_bnf(bnf: str) -> dict[str, list[list[str]]]:
    """
    Parses a BNF grammar text block into a dictionary representation mapping lhs (str) to rhs (list of list of str).
    
    Args:
        bnf (str): Raw multi-line string defining BNF rules `<lhs> ::= rhs`.
        
    Returns:
        dict[str, list[list[str]]]: Graph-like structure mapping LHS variables to a list of possible production rules (RHS sequences).
    """
    grammar: dict[str, list[list[str]]] = {}

    current_lhs: str | None = None
    current_rhs_parts: list[str] = []

    def flush_rule():
        nonlocal current_lhs, current_rhs_parts
        if current_lhs is None:
            current_rhs_parts = []
            return

        rhs_block = " ".join(current_rhs_parts).strip()
        if not rhs_block:
            current_lhs = None
            current_rhs_parts = []
            return

        prods: list[list[str]] = []
        for alt in re.split(r"\s*\|\s*", rhs_block):
            symbols: list[str] = []
            for tok in re.findall(r'"[^"]*"|<[^>]+>', alt):
                if tok.startswith('"'):              # terminal
                    symbols.append(_canon(tok[1:-1]))
                else:                                # non-terminal
                    symbols.append(tok[1:-1].strip())
            if symbols:
                prods.append(symbols)

        if prods:
            grammar.setdefault(current_lhs.strip(), []).extend(prods)

        current_lhs = None
        current_rhs_parts = []

    # Normalize newlines, then scan line-by-line
    for raw_line in unicodeconverter(bnf).splitlines():
        line = raw_line.strip()
        if not line:
            continue

        # New rule starts
        m = re.match(r"^\s*<([^>]+)>\s*::=\s*(.*)\s*$", line)
        if m:
            flush_rule()
            current_lhs = m.group(1).strip()
            rhs = m.group(2).strip()
            current_rhs_parts = [rhs] if rhs else []
            continue

        # Continuation line (common style: starts with | ...)
        if current_lhs is not None and line.startswith("|"):
            current_rhs_parts.append(line[1:].strip())
            continue

        # Otherwise: ignore stray lines (or raise if you want strict mode)

    flush_rule()
    return grammar

# ----------------------------
# 2. Sentence generator
# ----------------------------
def generate_sentences(grammar: Dict[str, List[List[str]]],
                       max_depth: int = math.inf,
                       start: str = 'sentence',
                       limit: int | None = None) -> Generator[str, None, None]:
    """
    Generates all valid sentences derivable from a given grammar by following a standard BFS expansion.
    
    Args:
        grammar (dict): Grammar rules returned by parse_bnf.
        max_depth (int): Maximum depth of derivations to prevent infinite loops.
        start (str): The starting LHS variable. Defaults to 'sentence'.
        limit (int | None): An integer limit on the number of generated strings.
        
    Yields:
        str: A generated string (composed of terminals without spaces).
    """
    queue: deque[tuple[list[str], int]] = deque([([start], 0)])
    nonterms: Set[str] = set(grammar)
    produced = 0

    while queue and (limit is None or produced < limit):
        seq, depth = queue.popleft()

        if all(tok not in nonterms for tok in seq):
            produced += 1
            yield INNER_PUNCT_RE.sub("", ''.join(seq)).lower()
            continue

        if depth >= max_depth:
            continue

        for i, sym in enumerate(seq):
            if sym in nonterms:
                for prod in grammar[sym]:
                    queue.append((seq[:i] + prod + seq[i + 1:], depth + 1))
                break

# ----------------------------
# 3. Membership test
# ----------------------------
def in_language(sentence: str,
                grammar: Dict[str, List[List[str]]],
                start: str = 'sentence') -> bool:
    """
    Checks if a given sentence can be successfully parsed according to the grammar rules.
    It canonicalizes the input string and ignores spaces during parsing via an Earley-style memoized subset search.
    
    Args:
        sentence (str): The input string to verify.
        grammar (dict): Parsed BNF dictionary.
        start (str): Initial non-terminal from which to start generation.
        
    Returns:
        bool: True if the string is perfectly generated by the grammar rules, False otherwise.
    """
    sent = norm(sentence)
    n = len(sent)
    nonterms = set(grammar)

    @lru_cache(maxsize=None)
    def match(sym: str, pos: int) -> Set[int]:
        if pos > n:
            return set()

        if sym not in nonterms:                # terminal
            return {pos + len(sym)} if sent.startswith(sym, pos) else set()

        reachable: Set[int] = set()
        for prod in grammar[sym]:
            positions = {pos}
            for rhs in prod:
                nxt: Set[int] = set()
                for p in positions:
                    nxt.update(match(rhs, p))
                positions = nxt
                if not positions:
                    break
            reachable.update(positions)
        return reachable

    return n in match(start, 0)

# ----------------------------
# 4. Checker function
# ----------------------------
def check_sentences(
    tests: List[str],
    grammar: Dict[str, List[List[str]]],
    start: str = "sentence",
    *,
    verbose: bool = False,
    return_results: bool = True,
) -> Dict[str, bool] | None:
    """
    Performs membership checks over a list of sentences against the BNF grammar, fully handling variants logic.
    
    Args:
        tests (List[str]): List of sentences to verify.
        grammar (dict): A dictionary representation of the BNF grammar rules.
        start (str): Start symbol. Default is 'sentence'.
        verbose (bool): Whether to print status information onto standard out.
        return_results (bool): Whether to return the test status results.
        
    Returns:
        Dict[str, bool] | None: A dictionary associating each original sentence to a boolean, which reflects whether it's valid under the grammar or not.
    """
    results = {}

    for original in tests:
        variants = expand_parenthetical_alternations(str(original))
        variants = [normalize_example_for_bnf(v) for v in variants]
        ok = any(in_language(v, grammar, start) for v in variants)
        results[original] = ok
        if verbose:
            print(f"'{original}':", "✓ yes" if ok else "✗ no")

    return results if return_results else None

# ----------------------------
# 5. BNF Verifier function
# ----------------------------
def bnf_verifier(
    examples: List[str],
    bnf_text: str,
    start: str = "sentence",
    *,
    verbose: bool = False,
) -> Dict[str, Any]:
    """
    Verifies a list of foreign examples against a given BNF text.
    
    Args:
        examples (List[str]): List of sentences or words to verify.
        bnf_text (str): The BNF grammar definition as a string.
        start (str): Start symbol. Default is 'sentence'.
        verbose (bool): Whether to print status information onto standard out.
        
    Returns:
        Dict[str, Any]: A dictionary containing parsing status, coverage, and per-example validation results.
    """
    try:
        grammar = parse_bnf(bnf_text)
    except Exception as e:
        return {
            "parse_ok": False,
            "parse_error": repr(e),
            "n": len(examples),
            "n_ok": 0,
            "coverage": 0.0,
            "results": {},
            "unmatched": list(examples),
        }

    try:
        results = check_sentences(examples, grammar, start, verbose=verbose, return_results=True) or {}
    except RecursionError as e:
        return {
            "parse_ok": True,
            "parse_error": None,
            "verifier_error": (
                "RecursionError: the grammar contains a cycle or is too deeply "
                f"recursive to evaluate. Simplify or remove circular rules. ({e})"
            ),
            "n": len(examples),
            "n_ok": 0,
            "coverage": 0.0,
            "results": {},
            "unmatched": list(examples),
        }
    except Exception as e:
        return {
            "parse_ok": True,
            "parse_error": None,
            "verifier_error": f"{type(e).__name__}: {e}",
            "n": len(examples),
            "n_ok": 0,
            "coverage": 0.0,
            "results": {},
            "unmatched": list(examples),
        }

    unmatched = [t for t, ok in results.items() if not ok]
    n = len(examples)
    n_ok = n - len(unmatched)
    coverage = (n_ok / n) if n > 0 else 0.0

    return {
        "parse_ok": True,
        "parse_error": None,
        "verifier_error": None,
        "n": n,
        "n_ok": n_ok,
        "coverage": coverage,
        "results": results,
        "unmatched": unmatched,
    }
