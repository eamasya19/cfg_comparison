"""BNF parsing, normalization, generation, and parsing utilities.

The grammar notation supported here is deliberately small and matches the puzzle
BNFs used by this project:

    <lhs> ::= "terminal" <nonterminal> | "another terminal"

Assumptions
-----------
* Alternatives are separated with ``|``.
* Terminals are double-quoted.
* Nonterminals are written as ``<name>``.
* The empty terminal ``""`` represents epsilon.
* Grammars used for parsing do not contain left recursion.  The parser checks
  this assumption and raises ``UnsupportedGrammarError`` when it is violated.
* Recognition and parse-tree construction operate on ``norm(text)``; therefore
  case, whitespace, punctuation, and diacritics are ignored by default.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import deque
from dataclasses import dataclass
from functools import lru_cache
from itertools import product
from typing import Any, Dict, Generator, Iterable, List, Optional, Set, Tuple


class BNFError(ValueError):
    """Base class for malformed or unsupported BNF grammars."""


class BNFParseError(BNFError):
    """Raised when BNF text does not conform to the supported notation."""


class UnsupportedGrammarError(BNFError):
    """Raised when a grammar violates an explicit implementation assumption."""


# ---------------------------------------------------------------------------
# Normalization helpers
# ---------------------------------------------------------------------------


def unicodeconverter(s: str) -> str:
    """Replace ``\\uXXXX`` escape sequences with Unicode characters."""
    for x in re.findall(r"\\u([\da-fA-F]{4})", s):
        s = s.replace(f"\\u{x}", chr(int(x, 16)))
    return s


def strip_accents(s: str) -> str:
    """Remove combining diacritical marks after NFD decomposition."""
    s = unicodeconverter(s)
    return "".join(
        c for c in unicodedata.normalize("NFD", s)
        if unicodedata.category(c) != "Mn"
    )


TRAIL_PUNCT_RE = re.compile(r"[.?!]+$")
INNER_PUNCT_RE = re.compile(r"[\"\'‘’“”\',;:!?()\[\]{}\-–—]+")


def normalize_example_for_bnf(s: str) -> str:
    """Normalize an example while retaining word spaces for readability."""
    s = unicodeconverter(s).strip()
    s = TRAIL_PUNCT_RE.sub("", s)
    s = INNER_PUNCT_RE.sub("", s)
    s = " ".join(s.split())
    return s.lower()


def norm(text: str) -> str:
    """Canonicalize text for grammar comparison.

    The current project policy is case-, spacing-, punctuation-, and
    diacritic-insensitive comparison.  This means that the framework compares
    normalized surface languages rather than orthographically exact languages.
    """
    text = unicodeconverter(text)
    text = strip_accents(text)
    text = INNER_PUNCT_RE.sub("", text)
    text = re.sub(r"\s+", "", text)
    return text.lower()


def _canon(s: str) -> str:
    """Canonicalize a terminal appearing in a BNF production."""
    return norm(s).strip()


ALT_PAREN_RE = re.compile(r"\(([^()]+)\)")


def expand_parenthetical_alternations(s: str) -> list[str]:
    """Expand parenthetical slash alternatives used in puzzle examples."""
    s = s.strip().replace("／", "/").replace("∕", "/")
    parts: list[str] = []
    alts: list[list[str]] = []
    last = 0

    for match in ALT_PAREN_RE.finditer(s):
        parts.append(s[last:match.start()])
        raw = match.group(1)
        if "/" in raw:
            options = [opt.strip() for opt in raw.split("/") if opt.strip()]
            if not options:
                options = [match.group(0)]
        else:
            options = [match.group(0)]
        alts.append(options)
        last = match.end()

    parts.append(s[last:])
    if not alts:
        return [" ".join(s.split())]

    expanded: list[str] = []
    for choice_tuple in product(*alts):
        out: list[str] = []
        for i, chunk in enumerate(parts):
            out.append(chunk)
            if i < len(choice_tuple):
                out.append(choice_tuple[i])
        expanded.append("".join(out))
    return [" ".join(x.split()) for x in expanded]


# ---------------------------------------------------------------------------
# BNF parsing and validation
# ---------------------------------------------------------------------------


_TOKEN_RE = re.compile(r'"(?:[^"\\]|\\.)*"|<[^>]+>')
_RULE_RE = re.compile(r"^\s*<([^>]+)>\s*::=\s*(.*)\s*$")


def _split_alternatives(rhs: str) -> list[str]:
    """Split an RHS at ``|`` characters outside quoted terminals."""
    alternatives: list[str] = []
    current: list[str] = []
    in_quote = False
    escaped = False
    for char in rhs:
        if escaped:
            current.append(char)
            escaped = False
            continue
        if char == "\\" and in_quote:
            current.append(char)
            escaped = True
            continue
        if char == '"':
            in_quote = not in_quote
            current.append(char)
            continue
        if char == "|" and not in_quote:
            alternatives.append("".join(current).strip())
            current = []
        else:
            current.append(char)
    if in_quote:
        raise BNFParseError("Unterminated quoted terminal in production RHS")
    alternatives.append("".join(current).strip())
    return alternatives


def parse_bnf(bnf: str, *, strict: bool = True) -> dict[str, list[list[str]]]:
    """Parse the restricted BNF notation into ``lhs -> alternatives``.

    In strict mode, malformed lines, unsupported RHS text, empty alternatives,
    and undefined nonterminal references raise ``BNFParseError``.  Strict mode
    is used by the comparison framework to avoid silently changing the grammar.
    """
    grammar: dict[str, list[list[str]]] = {}
    referenced_nonterminals: set[str] = set()
    current_lhs: str | None = None
    current_rhs_parts: list[str] = []

    def flush_rule() -> None:
        nonlocal current_lhs, current_rhs_parts
        if current_lhs is None:
            current_rhs_parts = []
            return

        rhs_block = " ".join(current_rhs_parts).strip()
        if not rhs_block:
            raise BNFParseError(f"Rule <{current_lhs}> has an empty RHS")

        productions: list[list[str]] = []
        for alternative_index, alternative in enumerate(
            _split_alternatives(rhs_block)
        ):
            if alternative == "":
                raise BNFParseError(
                    f"Rule <{current_lhs}> contains an empty alternative; "
                    'use "" for epsilon'
                )

            symbols: list[str] = []
            cursor = 0
            for token_match in _TOKEN_RE.finditer(alternative):
                gap = alternative[cursor:token_match.start()]
                if strict and gap.strip():
                    raise BNFParseError(
                        f"Unsupported text in <{current_lhs}> alternative "
                        f"{alternative_index}: {gap.strip()!r}"
                    )
                token = token_match.group(0)
                if token.startswith('"'):
                    raw = token[1:-1]
                    try:
                        raw = bytes(raw, "utf-8").decode("unicode_escape") \
                            if "\\" in raw else raw
                    except UnicodeDecodeError as exc:
                        raise BNFParseError(
                            f"Invalid escape in terminal {token!r}"
                        ) from exc
                    symbols.append(_canon(raw))
                else:
                    nonterminal = token[1:-1].strip()
                    if not nonterminal:
                        raise BNFParseError("Nonterminal names cannot be empty")
                    symbols.append(nonterminal)
                    referenced_nonterminals.add(nonterminal)
                cursor = token_match.end()

            tail = alternative[cursor:]
            if strict and tail.strip():
                raise BNFParseError(
                    f"Unsupported text in <{current_lhs}> alternative "
                    f"{alternative_index}: {tail.strip()!r}"
                )
            if not symbols:
                raise BNFParseError(
                    f"Rule <{current_lhs}> alternative {alternative_index} "
                    "contains no supported symbols"
                )
            productions.append(symbols)

        grammar.setdefault(current_lhs, []).extend(productions)
        current_lhs = None
        current_rhs_parts = []

    for line_number, raw_line in enumerate(unicodeconverter(bnf).splitlines(), 1):
        line = raw_line.strip()
        if not line:
            continue
        match = _RULE_RE.match(line)
        if match:
            flush_rule()
            current_lhs = match.group(1).strip()
            if not current_lhs:
                raise BNFParseError(f"Empty LHS on line {line_number}")
            rhs = match.group(2).strip()
            current_rhs_parts = [rhs] if rhs else []
            continue
        if current_lhs is not None and line.startswith("|"):
            current_rhs_parts.append(line[1:].strip())
            continue
        if strict:
            raise BNFParseError(
                f"Malformed or unsupported BNF line {line_number}: {raw_line!r}"
            )

    flush_rule()
    if not grammar:
        raise BNFParseError("The BNF contains no rules")

    if strict:
        undefined = sorted(referenced_nonterminals - set(grammar))
        if undefined:
            formatted = ", ".join(f"<{name}>" for name in undefined)
            raise BNFParseError(f"Undefined nonterminal reference(s): {formatted}")
    return grammar


def _nullable_nonterminals(
    grammar: Dict[str, List[List[str]]],
) -> set[str]:
    nullable: set[str] = set()
    changed = True
    while changed:
        changed = False
        for lhs, productions in grammar.items():
            if lhs in nullable:
                continue
            for production in productions:
                if all(
                    (symbol == "") or (symbol in nullable)
                    for symbol in production
                ):
                    nullable.add(lhs)
                    changed = True
                    break
    return nullable


def left_recursive_nonterminals(
    grammar: Dict[str, List[List[str]]],
) -> set[str]:
    """Return nonterminals participating in nullable-aware left recursion."""
    nonterminals = set(grammar)
    nullable = _nullable_nonterminals(grammar)
    left_corner: dict[str, set[str]] = {nt: set() for nt in nonterminals}

    for lhs, productions in grammar.items():
        for production in productions:
            for symbol in production:
                if symbol in nonterminals:
                    left_corner[lhs].add(symbol)
                    if symbol in nullable:
                        continue
                break

    closure = {nt: set(children) for nt, children in left_corner.items()}
    changed = True
    while changed:
        changed = False
        for nt in nonterminals:
            expanded = set(closure[nt])
            for child in tuple(closure[nt]):
                expanded.update(closure.get(child, set()))
            if expanded != closure[nt]:
                closure[nt] = expanded
                changed = True
    return {nt for nt in nonterminals if nt in closure[nt]}


def validate_no_left_recursion(
    grammar: Dict[str, List[List[str]]],
) -> None:
    """Enforce the project's documented no-left-recursion assumption."""
    offenders = sorted(left_recursive_nonterminals(grammar))
    if offenders:
        names = ", ".join(f"<{name}>" for name in offenders)
        raise UnsupportedGrammarError(
            "Left recursion is unsupported by the top-down parse-tree parser: "
            f"{names}"
        )


# ---------------------------------------------------------------------------
# Sentence generation
# ---------------------------------------------------------------------------


def generate_sentences(
    grammar: Dict[str, List[List[str]]],
    max_depth: int = math.inf,
    start: str = "sentence",
    limit: int | None = None,
) -> Generator[str, None, None]:
    """Generate unique terminal strings by bounded breadth-first expansion."""
    if start not in grammar:
        raise BNFError(f"Unknown start symbol: <{start}>")

    queue: deque[tuple[tuple[str, ...], int]] = deque([((start,), 0)])
    nonterminals = set(grammar)
    seen_forms: set[tuple[str, ...]] = set()
    produced_strings: set[str] = set()

    while queue and (limit is None or len(produced_strings) < limit):
        sequence, depth = queue.popleft()
        if sequence in seen_forms:
            continue
        seen_forms.add(sequence)

        position = next(
            (i for i, symbol in enumerate(sequence) if symbol in nonterminals),
            None,
        )
        if position is None:
            sentence = norm("".join(sequence))
            if sentence not in produced_strings:
                produced_strings.add(sentence)
                yield sentence
            continue
        if depth >= max_depth:
            continue

        symbol = sequence[position]
        for production in grammar[symbol]:
            queue.append(
                (
                    sequence[:position]
                    + tuple(production)
                    + sequence[position + 1 :],
                    depth + 1,
                )
            )


# ---------------------------------------------------------------------------
# Parse trees and membership
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ParseTree:
    """One normalized parse tree.

    ``start`` and ``end`` are character offsets in ``norm(sentence)``.
    Nonterminal nodes have ``is_terminal=False`` and a production index.
    Terminal leaves have ``is_terminal=True`` and no production index.
    """

    symbol: str
    start: int
    end: int
    children: tuple["ParseTree", ...] = ()
    production_index: int | None = None
    is_terminal: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "start": self.start,
            "end": self.end,
            "production_index": self.production_index,
            "is_terminal": self.is_terminal,
            "children": [child.to_dict() for child in self.children],
        }

    def bracketed(self) -> str:
        """Return a compact bracketed representation for reports."""
        if self.is_terminal:
            return repr(self.symbol)
        if not self.children:
            return f"({self.symbol} ε)"
        return f"({self.symbol} {' '.join(c.bracketed() for c in self.children)})"


def parse_trees(
    sentence: str,
    grammar: Dict[str, List[List[str]]],
    start: str = "sentence",
    *,
    max_trees: int = 32,
) -> list[ParseTree]:
    """Parse a sentence and return up to ``max_trees`` complete parse trees.

    The parser is memoized and top-down. It relies on the project's explicit
    no-left-recursion assumption. Ambiguity is bounded *per end position* for
    intermediate results, rather than globally; this avoids losing a complete
    parse merely because earlier alternatives matched a strict prefix.
    """
    if max_trees < 1:
        raise ValueError("max_trees must be at least 1")
    if start not in grammar:
        raise BNFError(f"Unknown start symbol: <{start}>")
    validate_no_left_recursion(grammar)

    normalized = norm(sentence)
    length = len(normalized)
    nonterminals = set(grammar)
    active: set[tuple[str, int]] = set()

    def append_bounded_by_end(
        collection: list[tuple[int, Any]],
        item: tuple[int, Any],
    ) -> None:
        end_position = item[0]
        if sum(1 for existing_end, _ in collection if existing_end == end_position) < max_trees:
            collection.append(item)

    @lru_cache(maxsize=None)
    def parse_symbol(symbol: str, position: int) -> tuple[tuple[int, ParseTree], ...]:
        if position > length:
            return ()
        if symbol not in nonterminals:
            if normalized.startswith(symbol, position):
                end_position = position + len(symbol)
                return ((
                    end_position,
                    ParseTree(symbol, position, end_position, is_terminal=True),
                ),)
            return ()

        key = (symbol, position)
        if key in active:
            # A same-symbol, same-position re-entry makes no input progress.
            # Left recursion is rejected up front; nullable recursive cycles are
            # pruned here to guarantee termination.
            return ()

        active.add(key)
        results: list[tuple[int, ParseTree]] = []
        signatures: set[tuple[Any, ...]] = set()
        try:
            for production_index, production in enumerate(grammar[symbol]):
                states: list[tuple[int, tuple[ParseTree, ...]]] = [(position, ())]
                for rhs_symbol in production:
                    next_states: list[tuple[int, tuple[ParseTree, ...]]] = []
                    state_signatures: set[tuple[int, tuple[str, ...]]] = set()
                    for current_position, children in states:
                        for end_position, child_tree in parse_symbol(
                            rhs_symbol, current_position
                        ):
                            new_children = children + (child_tree,)
                            state_signature = (
                                end_position,
                                tuple(child.bracketed() for child in new_children),
                            )
                            if state_signature in state_signatures:
                                continue
                            state_signatures.add(state_signature)
                            append_bounded_by_end(
                                next_states, (end_position, new_children)
                            )
                    states = next_states
                    if not states:
                        break

                for end_position, children in states:
                    tree = ParseTree(
                        symbol=symbol,
                        start=position,
                        end=end_position,
                        children=children,
                        production_index=production_index,
                        is_terminal=False,
                    )
                    signature = (
                        end_position,
                        production_index,
                        tuple(child.bracketed() for child in children),
                    )
                    if signature in signatures:
                        continue
                    signatures.add(signature)
                    append_bounded_by_end(results, (end_position, tree))
        finally:
            active.remove(key)
        return tuple(results)

    complete = [tree for end_position, tree in parse_symbol(start, 0) if end_position == length]
    return complete[:max_trees]


def in_language(
    sentence: str,
    grammar: Dict[str, List[List[str]]],
    start: str = "sentence",
) -> bool:
    """Return whether ``sentence`` belongs to the normalized grammar language.

    Recognition uses endpoint sets rather than a one-tree parse request. This
    prevents ambiguity limits or prefix-matching alternatives from causing a
    false rejection.
    """
    if start not in grammar:
        raise BNFError(f"Unknown start symbol: <{start}>")
    validate_no_left_recursion(grammar)
    normalized = norm(sentence)
    length = len(normalized)
    nonterminals = set(grammar)
    active: set[tuple[str, int]] = set()

    @lru_cache(maxsize=None)
    def match(symbol: str, position: int) -> frozenset[int]:
        if position > length:
            return frozenset()
        if symbol not in nonterminals:
            if normalized.startswith(symbol, position):
                return frozenset({position + len(symbol)})
            return frozenset()

        key = (symbol, position)
        if key in active:
            return frozenset()
        active.add(key)
        reachable: set[int] = set()
        try:
            for production in grammar[symbol]:
                positions: set[int] = {position}
                for rhs_symbol in production:
                    next_positions: set[int] = set()
                    for current_position in positions:
                        next_positions.update(match(rhs_symbol, current_position))
                    positions = next_positions
                    if not positions:
                        break
                reachable.update(positions)
        finally:
            active.remove(key)
        return frozenset(reachable)

    return length in match(start, 0)


# ---------------------------------------------------------------------------
# Existing verifier-facing convenience functions
# ---------------------------------------------------------------------------


def check_sentences(
    tests: List[str],
    grammar: Dict[str, List[List[str]]],
    start: str = "sentence",
    *,
    verbose: bool = False,
    return_results: bool = True,
) -> Dict[str, bool] | None:
    """Run membership checks over puzzle examples and parenthetical variants."""
    results: dict[str, bool] = {}
    for original in tests:
        variants = expand_parenthetical_alternations(str(original))
        variants = [normalize_example_for_bnf(v) for v in variants]
        ok = any(in_language(v, grammar, start) for v in variants)
        results[original] = ok
        if verbose:
            print(f"'{original}':", "✓ yes" if ok else "✗ no")
    return results if return_results else None


def bnf_verifier(
    examples: List[str],
    bnf_text: str,
    start: str = "sentence",
    *,
    verbose: bool = False,
) -> Dict[str, Any]:
    """Verify examples against BNF text and return a structured summary."""
    try:
        grammar = parse_bnf(bnf_text)
        if start not in grammar:
            raise BNFError(f"Unknown start symbol: <{start}>")
        validate_no_left_recursion(grammar)
    except Exception as exc:
        return {
            "parse_ok": False,
            "parse_error": f"{type(exc).__name__}: {exc}",
            "n": len(examples),
            "n_ok": 0,
            "coverage": 0.0,
            "results": {},
            "unmatched": list(examples),
        }

    try:
        results = check_sentences(
            examples, grammar, start, verbose=verbose, return_results=True
        ) or {}
    except Exception as exc:
        return {
            "parse_ok": True,
            "parse_error": None,
            "verifier_error": f"{type(exc).__name__}: {exc}",
            "n": len(examples),
            "n_ok": 0,
            "coverage": 0.0,
            "results": {},
            "unmatched": list(examples),
        }

    unmatched = [text for text, ok in results.items() if not ok]
    n = len(examples)
    n_ok = n - len(unmatched)
    return {
        "parse_ok": True,
        "parse_error": None,
        "verifier_error": None,
        "n": n,
        "n_ok": n_ok,
        "coverage": (n_ok / n) if n else 0.0,
        "results": results,
        "unmatched": unmatched,
    }
