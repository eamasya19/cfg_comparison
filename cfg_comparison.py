"""
Context-Free Grammar Comparison Framework
==========================================

Based on: "Comparison of Context-free Grammars Based on Parsing Generated Test Data"
by Fischer, Lämmel, Zaytsev.

Implements:
  1. Systematic test data generation with 5 coverage criteria
     (TC, NC, PC, BC, CDBC).
  2. Asymmetric and symmetric grammar comparison.
  3. Nonterminal matching algorithm with acceptance matrix and
     classification rules.

Usage
-----
    from cfg_comparison import compare_grammars

    result = compare_grammars(ref_bnf_string, cand_bnf_string)
"""

from __future__ import annotations

import math
import os
import sys
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import (
    Any,
    Callable,
    Dict,
    FrozenSet,
    List,
    Optional,
    Set,
    Tuple,
)

# ---------------------------------------------------------------------------
# Make sure verifier.py (same directory) is importable
# ---------------------------------------------------------------------------
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from verifier import parse_bnf, in_language, norm  # noqa: E402

__all__ = [
    "Grammar",
    "compare_grammars",
    "asymmetric_compare",
    "symmetric_compare",
    "match_nonterminals",
    "generate_tc",
    "generate_nc",
    "generate_pc",
    "generate_bc",
    "generate_cdbc",
    "generate_all_criteria",
]


# ═══════════════════════════════════════════════════════════════════════════
# Grammar wrapper with pre-computed metadata
# ═══════════════════════════════════════════════════════════════════════════


class Grammar:
    """Parsed BNF grammar with pre-computed metadata for generation.

    Attributes
    ----------
    rules : dict[str, list[list[str]]]
        Nonterminal → list of productions.  Each production is a list of
        symbols (strings).  A symbol is a *nonterminal* iff it appears as a
        key in ``rules``; otherwise it is a terminal.
    start : str
        Default start symbol (usually ``'sentence'``).
    nonterminals : set[str]
        Set of all nonterminal names.
    """

    def __init__(self, bnf_text: str, start: str = "sentence") -> None:
        self.raw: str = bnf_text
        self.rules: Dict[str, List[List[str]]] = parse_bnf(bnf_text)
        self.start: str = start
        self.nonterminals: Set[str] = set(self.rules.keys())

        # Pre-compute
        self._min_costs: Dict[str, float] = self._compute_min_costs()
        self._reachable: Dict[str, Set[str]] = self._compute_reachability()
        self._completion_cache: Dict[
            Tuple[str, FrozenSet[str]], Optional[List[str]]
        ] = {}

    # ------------------------------------------------------------------
    # Pre-computation helpers
    # ------------------------------------------------------------------

    def _compute_min_costs(self) -> Dict[str, float]:
        """Fixed-point computation of minimum terminal-token count per NT.

        Analogous to ``mindepth/3`` from the paper but measures cost in
        terminal tokens (empty-string terminals cost 0).
        """
        costs: Dict[str, float] = {nt: float("inf") for nt in self.nonterminals}
        changed = True
        while changed:
            changed = False
            for nt, prods in self.rules.items():
                for prod in prods:
                    cost = 0.0
                    feasible = True
                    for sym in prod:
                        if sym in self.nonterminals:
                            if costs[sym] == float("inf"):
                                feasible = False
                                break
                            cost += costs[sym]
                        else:
                            cost += 1.0 if sym else 0.0
                    if feasible and cost < costs[nt]:
                        costs[nt] = cost
                        changed = True
        return costs

    def _compute_reachability(self) -> Dict[str, Set[str]]:
        """Transitive closure of the nonterminal-reference graph."""
        reach: Dict[str, Set[str]] = {nt: set() for nt in self.nonterminals}
        for nt, prods in self.rules.items():
            for prod in prods:
                for sym in prod:
                    if sym in self.nonterminals:
                        reach[nt].add(sym)
        # Floyd–Warshall style closure
        changed = True
        while changed:
            changed = False
            for nt in self.nonterminals:
                before = len(reach[nt])
                new_reach = set(reach[nt])
                for child in list(reach[nt]):
                    new_reach |= reach.get(child, set())
                if len(new_reach) > before:
                    reach[nt] = new_reach
                    changed = True
        return reach

    # ------------------------------------------------------------------
    # Public helpers
    # ------------------------------------------------------------------

    def is_nonterminal(self, sym: str) -> bool:
        return sym in self.nonterminals

    def reachable_from(self, nt: str) -> Set[str]:
        """Nonterminals transitively reachable from *nt* (not including *nt*)."""
        return self._reachable.get(nt, set())

    def min_cost(self, sym: str) -> float:
        """Minimum terminal-token count for *sym*."""
        if sym in self.nonterminals:
            return self._min_costs.get(sym, float("inf"))
        return 1.0 if sym else 0.0

    def production_cost(self, prod: List[str]) -> float:
        total = 0.0
        for sym in prod:
            c = self.min_cost(sym)
            if c == float("inf"):
                return float("inf")
            total += c
        return total


# ═══════════════════════════════════════════════════════════════════════════
# Generation primitives  (§3.3 of the paper)
# ═══════════════════════════════════════════════════════════════════════════


def shortest_completion(
    g: Grammar,
    symbol: str,
    visited: FrozenSet[str] = frozenset(),
) -> Optional[List[str]]:
    """Shortest terminal string derivable from *symbol* (``complete/3``).

    Uses a *visited* set to break cycles in recursive grammars.
    Returns ``None`` when no finite completion exists.
    """
    if not g.is_nonterminal(symbol):
        return [symbol] if symbol else []

    if symbol in visited:
        return None

    cache_key = (symbol, visited)
    if cache_key in g._completion_cache:
        return g._completion_cache[cache_key]

    visited_new = visited | {symbol}

    best_result: Optional[List[str]] = None
    best_cost = float("inf")

    # Sort productions: cheapest first, tie-break by fewer nonterminals
    sorted_prods = sorted(
        g.rules[symbol],
        key=lambda p: (
            g.production_cost(p),
            sum(1 for s in p if g.is_nonterminal(s)),
        ),
    )

    for prod in sorted_prods:
        est_cost = g.production_cost(prod)
        if est_cost >= best_cost:
            continue

        result: List[str] = []
        feasible = True
        for sym in prod:
            comp = shortest_completion(g, sym, visited_new)
            if comp is None:
                feasible = False
                break
            result.extend(comp)

        if feasible:
            actual = sum(1 for t in result if t)
            if actual < best_cost:
                best_cost = actual
                best_result = list(result)

    g._completion_cache[cache_key] = best_result
    return best_result


def _complete_production(
    g: Grammar,
    prod: List[str],
    visited: FrozenSet[str] = frozenset(),
) -> Optional[List[str]]:
    """Complete every symbol in *prod* via shortest completion."""
    result: List[str] = []
    for sym in prod:
        comp = shortest_completion(g, sym, visited)
        if comp is None:
            return None
        result.extend(comp)
    return result


def _route_to(
    g: Grammar,
    root: str,
    target: str,
    fill_fn: Callable[[], Optional[List[str]]],
    route_visited: FrozenSet[str] = frozenset(),
) -> Optional[List[str]]:
    """Generate shortest string from *root* routed through *target*.

    At *target* the callable *fill_fn* produces the content.
    Non-path symbols use ``shortest_completion`` with a fresh visited set.
    Implements ``hole/5`` from the paper.
    """
    if root == target:
        return fill_fn()

    if not g.is_nonterminal(root):
        return None
    if root in route_visited:
        return None

    route_visited_new = route_visited | {root}

    # Collect feasible (cost, prod_idx, position) candidates
    candidates: List[Tuple[float, int, int]] = []
    for pi, prod in enumerate(g.rules[root]):
        for pos, sym in enumerate(prod):
            if not g.is_nonterminal(sym):
                continue
            can_reach = sym == target or target in g.reachable_from(sym)
            if not can_reach:
                continue
            cost = 0.0
            feasible = True
            for j, s in enumerate(prod):
                if j == pos:
                    continue
                c = g.min_cost(s)
                if c == float("inf"):
                    feasible = False
                    break
                cost += c
            if feasible:
                candidates.append((cost, pi, pos))

    candidates.sort()

    for _cost, pi, pos in candidates:
        prod = g.rules[root][pi]
        result: List[str] = []
        ok = True
        for j, sym in enumerate(prod):
            if j == pos:
                comp = _route_to(g, sym, target, fill_fn, route_visited_new)
            else:
                comp = shortest_completion(g, sym)  # fresh visited
            if comp is None:
                ok = False
                break
            result.extend(comp)
        if ok:
            return result

    return None


# ═══════════════════════════════════════════════════════════════════════════
# Coverage-criterion test-data generators  (§3.4 of the paper)
# ═══════════════════════════════════════════════════════════════════════════


def _to_sentence(terminals: List[str]) -> str:
    """Join terminal tokens into a single string."""
    return "".join(terminals)


def generate_tc(g: Grammar, root: str) -> List[str]:
    """**Trivial Coverage (TC)**: one shortest sentence from *root*."""
    comp = shortest_completion(g, root)
    return [_to_sentence(comp)] if comp is not None else []


def generate_nc(g: Grammar, root: str) -> List[str]:
    """**Nonterminal Coverage (NC)**: one sentence per reachable NT."""
    sentences: Set[str] = set()
    reachable = (g.reachable_from(root) | {root}) & g.nonterminals

    for nt in sorted(reachable):

        def _fill(_nt: str = nt) -> Optional[List[str]]:
            return shortest_completion(g, _nt)

        comp = _route_to(g, root, nt, _fill)
        if comp is not None:
            sentences.add(_to_sentence(comp))

    return sorted(sentences)


def generate_pc(g: Grammar, root: str) -> List[str]:
    """**Production Coverage (PC)**: one sentence per reachable production."""
    sentences: Set[str] = set()
    reachable = (g.reachable_from(root) | {root}) & g.nonterminals

    for nt in sorted(reachable):
        for prod in g.rules[nt]:

            def _fill(_p: List[str] = prod) -> Optional[List[str]]:
                return _complete_production(g, _p)

            comp = _route_to(g, root, nt, _fill)
            if comp is not None:
                sentences.add(_to_sentence(comp))

    return sorted(sentences)


def generate_bc(g: Grammar, root: str) -> List[str]:
    """**Branch Coverage (BC)**: equivalent to PC in pure BNF."""
    return generate_pc(g, root)


def generate_cdbc(g: Grammar, root: str) -> List[str]:
    """**Context-Dependent Branch Coverage (CDBC = BC ∪ UC)**.

    Exercises every branch (BC) *and* every production of every RHS
    nonterminal occurrence (Unfolding Coverage).  This is the most
    thorough criterion and usually subsumes TC, NC, PC, BC.
    """
    sentences: Set[str] = set()
    reachable = (g.reachable_from(root) | {root}) & g.nonterminals

    for nt in sorted(reachable):
        for prod in g.rules[nt]:

            # --- BC: exercise the production as a whole -----------------
            def _fill_bc(_p: List[str] = prod) -> Optional[List[str]]:
                return _complete_production(g, _p)

            comp = _route_to(g, root, nt, _fill_bc)
            if comp is not None:
                sentences.add(_to_sentence(comp))

            # --- UC: vary each RHS nonterminal occurrence ---------------
            for pos, sym in enumerate(prod):
                if not g.is_nonterminal(sym):
                    continue

                for sub_prod in g.rules[sym]:

                    def _fill_uc(
                        _prod: List[str] = prod,
                        _pos: int = pos,
                        _sub: List[str] = sub_prod,
                    ) -> Optional[List[str]]:
                        result: List[str] = []
                        for j, s in enumerate(_prod):
                            if j == _pos:
                                c = _complete_production(g, _sub)
                            else:
                                c = shortest_completion(g, s)
                            if c is None:
                                return None
                            result.extend(c)
                        return result

                    comp = _route_to(g, root, nt, _fill_uc)
                    if comp is not None:
                        sentences.add(_to_sentence(comp))

    return sorted(sentences)


def generate_all_criteria(g: Grammar, root: str) -> Dict[str, List[str]]:
    """Generate test data for all five coverage criteria."""
    return {
        "TC": generate_tc(g, root),
        "NC": generate_nc(g, root),
        "PC": generate_pc(g, root),
        "BC": generate_bc(g, root),
        "CDBC": generate_cdbc(g, root),
    }


# ═══════════════════════════════════════════════════════════════════════════
# Grammar comparison  (§2 of the paper)
# ═══════════════════════════════════════════════════════════════════════════


def _acceptance_rate(
    sentences: List[str],
    grammar: Dict[str, List[List[str]]],
    start: str,
) -> Tuple[float, List[str], List[str]]:
    """Return (rate, accepted, rejected)."""
    if not sentences:
        return 1.0, [], []
    accepted, rejected = [], []
    for s in sentences:
        (accepted if in_language(s, grammar, start) else rejected).append(s)
    return len(accepted) / len(sentences), accepted, rejected


@dataclass
class _DirectionResult:
    criterion_rates: Dict[str, float]
    overall_rate: float
    total_tests: int
    total_accepted: int
    rejected_examples: List[str]


def _compare_direction(
    source_g: Grammar,
    target_g: Grammar,
    source_root: str,
    target_root: str,
) -> _DirectionResult:
    """Generate from *source*, parse with *target*."""
    test_data = generate_all_criteria(source_g, source_root)
    criterion_rates: Dict[str, float] = {}
    all_rejected: Set[str] = set()
    total_tests = 0
    total_accepted = 0

    for criterion, sentences in test_data.items():
        rate, accepted, rejected = _acceptance_rate(
            sentences, target_g.rules, target_root
        )
        criterion_rates[criterion] = rate
        all_rejected.update(rejected)
        total_tests += len(sentences)
        total_accepted += len(accepted)

    overall = total_accepted / total_tests if total_tests else 1.0
    return _DirectionResult(
        criterion_rates=criterion_rates,
        overall_rate=overall,
        total_tests=total_tests,
        total_accepted=total_accepted,
        rejected_examples=sorted(all_rejected)[:50],
    )


def asymmetric_compare(
    ref_bnf: str,
    cand_bnf: str,
    start: str = "sentence",
) -> Dict[str, Any]:
    """Asymmetric comparison (§2).

    * **Completeness**: generate from *ref*, parse with *cand*.
      Rejection ⇒ evidence of incompleteness.
    * **Correctness**: generate from *cand*, parse with *ref*.
      Rejection ⇒ evidence of incorrectness.
    """
    ref_g = Grammar(ref_bnf, start)
    cand_g = Grammar(cand_bnf, start)

    compl = _compare_direction(ref_g, cand_g, start, start)
    corr = _compare_direction(cand_g, ref_g, start, start)

    def _ser(d: _DirectionResult) -> Dict[str, Any]:
        return {
            "criterion_rates": d.criterion_rates,
            "overall_rate": d.overall_rate,
            "total_tests": d.total_tests,
            "total_accepted": d.total_accepted,
            "rejected_examples": d.rejected_examples,
        }

    return {"completeness": _ser(compl), "correctness": _ser(corr)}


def symmetric_compare(
    bnf_a: str,
    bnf_b: str,
    start: str = "sentence",
) -> Dict[str, Any]:
    """Symmetric comparison (§2): both directions + equivalence score."""
    g_a = Grammar(bnf_a, start)
    g_b = Grammar(bnf_b, start)

    a2b = _compare_direction(g_a, g_b, start, start)
    b2a = _compare_direction(g_b, g_a, start, start)

    equiv = math.sqrt(a2b.overall_rate * b2a.overall_rate)

    evidence: List[Dict[str, str]] = []
    for s in a2b.rejected_examples:
        evidence.append(
            {"direction": "A→B", "sentence": s, "meaning": "A generates but B rejects"}
        )
    for s in b2a.rejected_examples:
        evidence.append(
            {"direction": "B→A", "sentence": s, "meaning": "B generates but A rejects"}
        )

    def _rates(d: _DirectionResult) -> Dict[str, Any]:
        return {
            "criterion_rates": d.criterion_rates,
            "overall_rate": d.overall_rate,
            "total_tests": d.total_tests,
            "total_accepted": d.total_accepted,
        }

    return {
        "a_to_b": _rates(a2b),
        "b_to_a": _rates(b2a),
        "equivalence_score": equiv,
        "evidence_of_nonequivalence": evidence,
    }


# ═══════════════════════════════════════════════════════════════════════════
# Nonterminal matching  (§5 of the paper)
# ═══════════════════════════════════════════════════════════════════════════


@dataclass
class NonterminalMatch:
    """A classified match between nonterminals of two grammars."""

    ref_nt: str
    cand_nt: str
    match_type: str  # perfect | nearlyPerfect | exclusive | probable | …
    acceptance_rate: float


def _build_acceptance_matrix(
    ref_g: Grammar,
    cand_g: Grammar,
) -> Dict[str, Dict[str, float]]:
    """Build the acceptance matrix (§5).

    ``matrix[ref_nt][cand_nt]`` = fraction of *ref_nt*'s CDBC test data
    accepted when parsed starting at *cand_nt*.
    """
    matrix: Dict[str, Dict[str, float]] = {}

    for ref_nt in sorted(ref_g.nonterminals):
        tests = generate_cdbc(ref_g, ref_nt)
        if not tests:
            continue

        matrix[ref_nt] = {}
        for cand_nt in sorted(cand_g.nonterminals):
            n_ok = sum(1 for s in tests if in_language(s, cand_g.rules, cand_nt))
            matrix[ref_nt][cand_nt] = n_ok / len(tests)

    return matrix


def _apply_matching_rules(
    matrix: Dict[str, Dict[str, float]],
    ref_nts: Set[str],
    cand_nts: Set[str],
) -> List[NonterminalMatch]:
    """Apply matching rules from §5 in prescribed order.

    Each successful match removes the involved nonterminals from further
    consideration.  Rules attempted (in order):

    1. universal  2. void  3. perfect  4. nearlyPerfect  5. exclusive
    6. probable  7. block  8. probableBlock  9. maximum
    """
    matches: List[NonterminalMatch] = []
    uref = set(matrix.keys())
    ucand = set(cand_nts)

    # ── 1. universal(·, y) ──────────────────────────────────────────────
    for y in sorted(ucand):
        if not uref:
            break
        accepting = sum(1 for x in uref if matrix.get(x, {}).get(y, 0) > 0)
        if accepting > 0.75 * len(uref):
            matches.append(
                NonterminalMatch("*", y, "universal", accepting / len(uref))
            )
            ucand.discard(y)

    # ── 2. void(x, ·) ──────────────────────────────────────────────────
    for x in sorted(uref):
        best = max((matrix.get(x, {}).get(y, 0) for y in ucand), default=0)
        if best < 0.25:
            matches.append(NonterminalMatch(x, "*", "void", best))
    uref -= {m.ref_nt for m in matches if m.match_type == "void"}

    # ── 3–9: iterative matching ─────────────────────────────────────────
    changed = True
    while changed:
        changed = False

        # 3. perfect
        if not changed:
            changed = _match_perfect(matrix, uref, ucand, matches)
        # 4. nearlyPerfect
        if not changed:
            changed = _match_nearly_perfect(matrix, uref, ucand, matches)
        # 5. exclusive
        if not changed:
            changed = _match_exclusive(matrix, uref, ucand, matches)
        # 6. probable
        if not changed:
            changed = _match_probable(matrix, uref, ucand, matches)
        # 7. block
        if not changed:
            changed = _match_block(matrix, uref, ucand, matches, threshold=0.75)
        # 8. probableBlock
        if not changed:
            changed = _match_block(
                matrix, uref, ucand, matches, threshold=0.25, label="probableBlock"
            )
        # 9. maximum
        if not changed:
            changed = _match_maximum(matrix, uref, ucand, matches)

    # Remaining ⇒ none
    for x in sorted(uref):
        matches.append(NonterminalMatch(x, "", "none", 0.0))

    return matches


# --------------- individual matching-rule helpers -------------------------


def _match_perfect(
    matrix: Dict[str, Dict[str, float]],
    uref: Set[str],
    ucand: Set[str],
    matches: List[NonterminalMatch],
) -> bool:
    for x in sorted(uref):
        for y in sorted(ucand):
            rate = matrix.get(x, {}).get(y, 0)
            if rate < 1.0:
                continue
            if _is_exclusive(matrix, x, y, uref, ucand):
                matches.append(NonterminalMatch(x, y, "perfect", rate))
                uref.discard(x)
                ucand.discard(y)
                return True
    return False


def _match_nearly_perfect(
    matrix: Dict[str, Dict[str, float]],
    uref: Set[str],
    ucand: Set[str],
    matches: List[NonterminalMatch],
) -> bool:
    for x in sorted(uref):
        for y in sorted(ucand):
            rate = matrix.get(x, {}).get(y, 0)
            if rate <= 0.75:
                continue
            if _is_exclusive(matrix, x, y, uref, ucand):
                matches.append(NonterminalMatch(x, y, "nearlyPerfect", rate))
                uref.discard(x)
                ucand.discard(y)
                return True
    return False


def _match_exclusive(
    matrix: Dict[str, Dict[str, float]],
    uref: Set[str],
    ucand: Set[str],
    matches: List[NonterminalMatch],
) -> bool:
    for x in sorted(uref):
        best_y, best_r = _best_cand(matrix, x, ucand)
        if best_y is None or best_r <= 0.75:
            continue
        y_excl = all(
            matrix.get(ox, {}).get(best_y, 0) == 0 for ox in uref if ox != x
        )
        if y_excl:
            matches.append(NonterminalMatch(x, best_y, "exclusive", best_r))
            uref.discard(x)
            ucand.discard(best_y)
            return True
    return False


def _match_probable(
    matrix: Dict[str, Dict[str, float]],
    uref: Set[str],
    ucand: Set[str],
    matches: List[NonterminalMatch],
) -> bool:
    for x in sorted(uref):
        cands = [
            (y, matrix.get(x, {}).get(y, 0))
            for y in ucand
            if matrix.get(x, {}).get(y, 0) >= 0.25
        ]
        if len(cands) == 1:
            y, rate = cands[0]
            matches.append(NonterminalMatch(x, y, "probable", rate))
            uref.discard(x)
            ucand.discard(y)
            return True
    return False


def _match_block(
    matrix: Dict[str, Dict[str, float]],
    uref: Set[str],
    ucand: Set[str],
    matches: List[NonterminalMatch],
    threshold: float = 0.75,
    label: str = "block",
) -> bool:
    for x in sorted(uref):
        x_cands = frozenset(
            y for y in ucand if matrix.get(x, {}).get(y, 0) > threshold
        )
        if len(x_cands) < 2:
            continue
        block_refs = {x}
        for ox in uref:
            if ox == x:
                continue
            ox_cands = frozenset(
                y for y in ucand if matrix.get(ox, {}).get(y, 0) > threshold
            )
            if ox_cands == x_cands:
                block_refs.add(ox)
        if len(block_refs) >= 2 and len(block_refs) == len(x_cands):
            remaining = set(x_cands)
            for bx in sorted(block_refs):
                by = max(remaining, key=lambda y: matrix.get(bx, {}).get(y, 0))
                rate = matrix.get(bx, {}).get(by, 0)
                matches.append(NonterminalMatch(bx, by, label, rate))
                remaining.discard(by)
            uref -= block_refs
            ucand -= set(x_cands)
            return True
    return False


def _match_maximum(
    matrix: Dict[str, Dict[str, float]],
    uref: Set[str],
    ucand: Set[str],
    matches: List[NonterminalMatch],
) -> bool:
    for x in sorted(uref):
        best_y, best_r = _best_cand(matrix, x, ucand)
        if best_y and best_r > 0:
            matches.append(NonterminalMatch(x, best_y, "maximum", best_r))
            uref.discard(x)
            ucand.discard(best_y)
            return True
    return False


# --------------- tiny helpers used above ----------------------------------


def _is_exclusive(
    matrix: Dict[str, Dict[str, float]],
    x: str,
    y: str,
    uref: Set[str],
    ucand: Set[str],
) -> bool:
    x_excl = all(
        matrix.get(x, {}).get(oy, 0) == 0 for oy in ucand if oy != y
    )
    y_excl = all(
        matrix.get(ox, {}).get(y, 0) == 0 for ox in uref if ox != x
    )
    return x_excl and y_excl


def _best_cand(
    matrix: Dict[str, Dict[str, float]],
    x: str,
    ucand: Set[str],
) -> Tuple[Optional[str], float]:
    best_y: Optional[str] = None
    best_r = 0.0
    for y in sorted(ucand):
        r = matrix.get(x, {}).get(y, 0)
        if r > best_r:
            best_r = r
            best_y = y
    return best_y, best_r


# ── public entry point for nonterminal matching ──────────────────────────


def match_nonterminals(
    ref_bnf: str,
    cand_bnf: str,
    start: str = "sentence",
) -> Dict[str, Any]:
    """Full nonterminal matching (§5).

    Returns acceptance matrix and classified matches.
    """
    ref_g = Grammar(ref_bnf, start)
    cand_g = Grammar(cand_bnf, start)

    matrix = _build_acceptance_matrix(ref_g, cand_g)
    matches = _apply_matching_rules(matrix, ref_g.nonterminals, cand_g.nonterminals)

    return {
        "matrix": matrix,
        "matches": [
            {
                "ref_nt": m.ref_nt,
                "cand_nt": m.cand_nt,
                "match_type": m.match_type,
                "acceptance_rate": m.acceptance_rate,
            }
            for m in matches
        ],
        "ref_nonterminals": sorted(ref_g.nonterminals),
        "cand_nonterminals": sorted(cand_g.nonterminals),
    }


# ═══════════════════════════════════════════════════════════════════════════
# Main entry point
# ═══════════════════════════════════════════════════════════════════════════


def compare_grammars(
    ref_bnf: str,
    cand_bnf: str,
    start: str = "sentence",
) -> Dict[str, Any]:
    """Full grammar comparison: symmetric comparison + nonterminal matching.

    Parameters
    ----------
    ref_bnf : str
        BNF text of the reference grammar.
    cand_bnf : str
        BNF text of the candidate grammar.
    start : str
        Start symbol (default ``'sentence'``).

    Returns
    -------
    dict
        ``comparison``  — symmetric comparison (per-criterion rates, evidence).
        ``nonterminal_matching`` — acceptance matrix + match classifications.
        ``metrics`` — grammar size metrics (nonterminals, productions, terminals).
        ``summary`` — overall equivalence score, direction rates, match counts.
    """
    sym_result = symmetric_compare(ref_bnf, cand_bnf, start)
    nt_result = match_nonterminals(ref_bnf, cand_bnf, start)

    def _metrics(g: Grammar) -> Dict[str, int]:
        terminals = {
            sym
            for prods in g.rules.values()
            for prod in prods
            for sym in prod
            if sym not in g.nonterminals and sym
        }
        return {
            "nonterminals": len(g.nonterminals),
            "productions": sum(len(p) for p in g.rules.values()),
            "terminals": len(terminals),
        }

    ref_g = Grammar(ref_bnf, start)
    cand_g = Grammar(cand_bnf, start)

    match_counts: Dict[str, int] = {}
    for m in nt_result["matches"]:
        mt = m["match_type"]
        match_counts[mt] = match_counts.get(mt, 0) + 1

    return {
        "comparison": sym_result,
        "nonterminal_matching": nt_result,
        "metrics": {"reference": _metrics(ref_g), "candidate": _metrics(cand_g)},
        "summary": {
            "equivalence_score": sym_result["equivalence_score"],
            "ref_to_cand_rate": sym_result["a_to_b"]["overall_rate"],
            "cand_to_ref_rate": sym_result["b_to_a"]["overall_rate"],
            "match_type_counts": match_counts,
            "evidence_count": len(sym_result["evidence_of_nonequivalence"]),
        },
    }
