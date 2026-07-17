# Coverage-Driven Comparison of Puzzle BNFs

This repository compares two context-free grammars intended to describe the same puzzle language. One grammar is treated as the **golden reference BNF** and the other as a **candidate BNF**.

The implementation is based on the methodology in Fischer, Lämmel, and Zaytsev, *Comparison of Context-free Grammars Based on Parsing Generated Test Data*. Because equivalence of arbitrary context-free grammars is undecidable, the framework does not claim to prove equivalence. It systematically generates diagnostic strings and searches for evidence of nonequivalence.

## 1. Evaluation objectives

For a reference grammar \(G_r\) and candidate grammar \(G_c\), the framework evaluates two language inclusions.

### Test-based completeness

Generate tests from the reference grammar and parse them with the candidate:

\[
T_r \subseteq L(G_r), \qquad
\widehat{C}_{\mathrm{complete}}
=
\frac{|\{x\in T_r:x\in L(G_c)\}|}{|T_r|}.
\]

A reference-generated string rejected by the candidate is an **undergeneration counterexample**.

### Test-based correctness

Generate tests from the candidate and parse them with the reference:

\[
T_c \subseteq L(G_c), \qquad
\widehat{C}_{\mathrm{correct}}
=
\frac{|\{x\in T_c:x\in L(G_r)\}|}{|T_c|}.
\]

A candidate-generated string rejected by the reference is an **overgeneration counterexample**.

These quantities are directional. The implementation intentionally does **not** combine them into a single “equivalence score.” A combined scalar obscures the distinction between undergeneration and overgeneration and can be misinterpreted as proof-level equivalence.

## 2. Primary coverage criterion

The primary systematic test suite is **context-dependent branch coverage (CDBC)**.

CDBC combines:

- **Branch coverage (BC):** every alternative in the pure BNF is exercised.
- **Unfolding coverage (UC):** every nonterminal occurrence on a production right-hand side is expanded through each production of that child nonterminal.

For example:

```bnf
<sentence> ::= <object> <object> <verb>
<object> ::= "a" | "b"
```

The first and second `<object>` occurrences are treated as separate contexts. The generator attempts to produce witnesses for:

- first occurrence → `"a"`
- first occurrence → `"b"`
- second occurrence → `"a"`
- second occurrence → `"b"`

The other criteria are retained as diagnostic breakdowns:

- TC: trivial coverage
- NC: nonterminal coverage
- PC: production coverage
- BC: branch coverage
- CDBC: context-dependent branch coverage

For the pure-BNF representation used here, BC and PC are equivalent. They remain separate in the output to preserve the terminology of the paper and to support future EBNF extensions.

### Why CDBC is the primary score

TC, NC, PC, BC, and CDBC test sets overlap. Summing accepted cases across all criteria would count the same sentence multiple times and produce a weighting determined by accidental overlap. The reported primary rate is therefore calculated only from the unique CDBC witness set. The other criteria are reported independently and are not pooled.

## 3. Grammar notation and assumptions

The supported notation is deliberately restricted:

```bnf
<sentence> ::= <subject> <predicate>
<subject> ::= "anon" | "awon" | ""
<predicate> ::= "wengambaranuuwa"
```

Rules:

- nonterminals use angle brackets: `<sentence>`
- terminals use double quotes: `"anon"`
- alternatives use `|`
- `""` denotes epsilon
- continuation lines may begin with `|`
- the start symbol defaults to `sentence`

The parser runs in strict mode. It rejects:

- malformed rule lines
- unsupported text in a production
- empty alternatives written as bare `|`
- undefined nonterminal references
- missing start symbols
- grammars whose start symbol cannot derive a finite terminal string

### No-left-recursion assumption

Puzzle BNFs in this project are assumed not to contain left recursion. The implementation validates this assumption, including nullable-prefix cases, and raises `UnsupportedGrammarError` when left recursion is detected.

Right recursion is supported, for example:

```bnf
<expr> ::= <term> | <term> "and" <expr>
```

Zero-progress nullable cycles are pruned during parsing to guarantee termination.

## 4. Normalized language being compared

The current `norm()` policy removes:

- case distinctions
- whitespace
- punctuation
- apostrophe and hyphen distinctions
- combining diacritics

Thus the comparison concerns a **normalized surface language**, not exact orthographic identity.

This policy matches the existing puzzle verifier, but it is a substantive modeling choice. For a paper, report it explicitly. In particular, two strings that differ only in accents or punctuation are treated as identical.

Generated terminal strings are normalized through the same function used by the recognizer. This prevents generator/parser disagreement caused only by inconsistent preprocessing.

## 5. Generation design

### Minimum-cost analysis

For every nonterminal, the framework computes the minimum number of terminal units it can generate by fixed-point iteration. This supports:

- detection of unproductive grammars
- shortest completions
- deterministic route selection
- finite completion of unrelated grammar branches

Epsilon terminals have cost zero; nonempty terminals have cost one.

### Shortest completion

`shortest_completion(grammar, symbol)` returns a shortest finite terminal sequence derivable from a symbol. Recursive alternatives are avoided when they do not make progress toward a finite completion.

### Routing through a target

Coverage generation forces a route from the chosen root to a target nonterminal. The target production or target child expansion is inserted at that point, while unrelated symbols use shortest completions. This follows the paper’s “tree with a hole” principle.

The route heuristic is deterministic and favors lower estimated terminal cost. It is designed to create small diagnostic witnesses, although it is not a formal global shortest-path proof for every recursive grammar.

### Self-consistency checks

Before a generated string is used against the other grammar, it is parsed by its source grammar. Source self-rejections are reported separately and excluded from the directional score.

A source self-rejection indicates an implementation inconsistency, normalization mismatch, or unsupported grammar behavior. It is not evidence of nonequivalence between the two grammars.

## 6. Parsing implementation

The recognizer and parse-tree parser are memoized top-down parsers under the no-left-recursion assumption.

### Membership recognition

Membership uses sets of reachable end positions. This is independent of the parse-tree ambiguity cap and avoids false rejection when one production matches a prefix while another matches the complete input.

### Parse-tree construction

`parse_trees()` returns bounded parse trees containing:

- nonterminal or terminal symbol
- normalized character start and end offsets
- production index for nonterminal nodes
- ordered child nodes

Intermediate ambiguity is bounded per end position. This preserves complete parses that would otherwise be lost behind prefix matches.

## 7. Parse-tree comparison

Language agreement alone does not establish linguistic-analysis agreement. A grammar that explicitly models morphology and a grammar that memorizes complete word forms may accept the same strings while assigning substantially different structures.

The full comparison therefore includes a separate parse-tree analysis.

### Evaluation set

Parse trees are compared on **reference-generated CDBC witnesses** accepted by both grammars.

This is reference-oriented because the golden grammar defines the intended analysis. Reference witnesses rejected by the candidate remain language-level undergeneration evidence and are listed under `candidate_rejections`; they do not enter the tree score.

The field `analysis_coverage` is:

\[
\frac{\text{reference CDBC strings parsed by both grammars}}
{\text{reference CDBC strings}}.
\]

Tree scores should be interpreted together with this coverage value. A high tree F1 over a small shared subset does not indicate good overall performance.

### Constituent representation

Each nonterminal node contributes a constituent span over normalized character positions.

Policy:

- terminal leaves are excluded
- the root node is excluded because it trivially spans the whole sentence
- unary and preterminal nodes are included
- epsilon constituents are included as zero-length spans
- repeated identical constituents are represented as a multiset, not a set

Including unary, preterminal, and epsilon nodes is intentional because the puzzle BNFs often represent morphemes and optional grammatical material through such nodes.

### Unlabeled comparison

Unlabeled constituents are represented as:

```text
(start, end)
```

This metric measures structural segmentation without depending on nonterminal names.

### Mapped labeled comparison

Candidate labels are mapped to reference labels using the nonterminal matching stage. A labeled constituent is represented as:

```text
(mapped_label, start, end)
```

Unmapped candidate labels receive a namespaced label such as `candidate::verb_group`, so they are not accidentally treated as equivalent to a reference label.

The implementation reports precision, recall, and F1 using multiset intersection:

\[
P=\frac{|B_r\cap B_c|}{|B_c|},\qquad
R=\frac{|B_r\cap B_c|}{|B_r|},\qquad
F_1=\frac{2PR}{P+R}.
\]

Both micro-aggregated and macro-per-sentence F1 are reported.

### Exact tree rates

Two additional rates are reported:

- exact unlabeled constituent-multiset agreement
- exact mapped-labeled constituent-multiset agreement

These are stricter than F1 but still compare bracket multisets rather than serialized tree objects.

### Ambiguity policy

Each grammar may return at most `max_trees_per_sentence` parses. For each sentence, the framework selects the pair with:

1. highest unlabeled F1
2. then highest mapped-labeled F1
3. then earliest deterministic parse order

This is an **optimistic best-pair metric** under bounded ambiguity. It answers whether the candidate contains an analysis compatible with a reference analysis, not whether all candidate parses are compatible.

For a paper, report the parse cap and the number of sentences where the cap was reached. A stricter future extension could compare full parse forests or penalize spurious ambiguity.

## 8. Nonterminal matching

The acceptance matrix is defined as:

\[
M_{ij}
=
\frac{\text{CDBC tests generated from reference nonterminal }i
\text{ accepted from candidate nonterminal }j}
{\text{number of tests generated from }i}.
\]

The framework applies deterministic matching heuristics:

- universal
- void
- perfect
- nearly perfect
- exclusive
- probable
- maximum fallback

The matching serves two purposes:

1. diagnostic correspondence between differently named grammars
2. label normalization for mapped-labeled parse-tree comparison

The mapping is heuristic. Unlabeled tree metrics should be reported alongside mapped-labeled metrics to separate structural disagreement from matching error.

## 9. Public API

### Full comparison

```python
from cfg_comparison import compare_grammars

result = compare_grammars(
    reference_bnf,
    candidate_bnf,
    start="sentence",
    max_trees_per_sentence=32,
)
```

Top-level output:

```text
comparison
parse_tree_comparison
nonterminal_matching
metrics
summary
assumptions
```

### Asymmetric reference evaluation

```python
from cfg_comparison import asymmetric_compare

result = asymmetric_compare(reference_bnf, candidate_bnf)

completeness = result["completeness"]["primary_rate"]
correctness = result["correctness"]["primary_rate"]
```

### Symmetric language comparison

```python
from cfg_comparison import symmetric_compare

result = symmetric_compare(grammar_a, grammar_b)
```

The result has `a_to_b` and `b_to_a` sections and no combined scalar.

### Parse-tree comparison only

```python
from cfg_comparison import compare_parse_trees

result = compare_parse_trees(
    reference_bnf,
    candidate_bnf,
    max_trees_per_sentence=32,
)
```

### Individual coverage suites

```python
from cfg_comparison import Grammar, generate_cdbc

grammar = Grammar(bnf_text)
tests = generate_cdbc(grammar, "sentence")
```

## 10. Command-line interface

Inline grammars:

```bash
python run_comparison.py \
  --ref '<sentence> ::= "a" | "b"' \
  --cand '<sentence> ::= "a"' \
  --mode full \
  --pretty
```

Grammar files:

```bash
python run_comparison.py \
  --ref-file gold.bnf \
  --cand-file candidate.bnf \
  --mode full \
  --max-parse-trees 32 \
  --output comparison.json \
  --pretty
```

Modes:

- `full`: language, nonterminal, and parse-tree comparison
- `asymmetric`: completeness and correctness relative to the reference
- `symmetric`: both language directions
- `match`: nonterminal acceptance matrix and matches
- `trees`: parse-tree comparison only

CLI failures return a structured JSON error on stderr and exit status 2.

## 11. Output interpretation

Key full-report fields:

```text
summary.ref_to_cand_cdbc_rate
summary.cand_to_ref_cdbc_rate
summary.no_cdbc_counterexample_found
summary.evidence_count
summary.parse_tree_analysis_coverage
summary.unlabeled_constituent_micro_f1
summary.mapped_labeled_constituent_micro_f1
```

Recommended paper terminology:

- **CDBC test-based completeness**
- **CDBC test-based correctness**
- **unlabeled constituent F1**
- **mapped-labeled constituent F1**
- **reference CDBC analysis coverage**
- **evidence of nonequivalence**
- **no generated counterexample found**

Avoid writing “the grammars are equivalent” unless the language is finite and has been exhaustively enumerated.

## 12. Rejected-example retention

All unique CDBC rejections are retained. There is no fixed display limit such as 50 examples. Counterexamples are sorted by:

1. normalized length
2. normalized lexical form
3. original form

Large experiments may therefore produce large JSON files. For publication workflows, retain the complete machine-readable report and present a selected set of shortest examples in tables or appendices.

## 13. Reproducibility and determinism

Generation, matching, parsing, ambiguity selection, and sorting are deterministic for fixed:

- grammar text
- start symbol
- normalization policy
- `max_trees_per_sentence`
- Python implementation version

No random generation is used in the primary reported metrics.

## 14. Tests

Run:

```bash
python -m pytest test_cfg_comparison.py -q
```

The test suite covers:

- strict BNF validation
- missing and unproductive start symbols
- no-left-recursion validation
- epsilon productions
- right recursion
- minimum completion costs
- TC, NC, PC, BC, and CDBC generation
- CDBC-only primary scoring
- absence of a combined scalar
- retention of more than 50 counterexamples
- nonterminal matching
- parse-tree spans and production indices
- renamed but structurally equivalent grammars
- identical surface languages with different analyses
- reference witnesses rejected by the candidate
- a realistic simplified Chickasaw grammar

## 15. File layout

- `verifier.py`: normalization, strict BNF parser, recognizer, parse trees, legacy example verifier
- `cfg_comparison.py`: coverage generation, directional comparison, nonterminal matching, parse-tree metrics
- `run_comparison.py`: JSON command-line interface
- `test_cfg_comparison.py`: automated tests
- `README.md`: design, assumptions, metrics, and reporting guidance

## 16. Known limitations and future work

### CDBC is systematic but not exhaustive

CDBC tests local grammar branches and occurrence-sensitive expansions using short completions. It can miss a difference that appears only after deeper recursive unfolding. A bounded exhaustive or length-stratified supplementary suite would strengthen the empirical comparison, but its bounds and weighting should be reported separately rather than mixed silently into the CDBC score.

### Pure BNF only

The parser does not directly represent EBNF operators such as `?`, `*`, or `+`. Such constructs must be lowered into BNF. In the current representation, BC and PC coincide.

### No left recursion

Left-recursive grammars are rejected. This is an explicit dataset assumption rather than an unnoticed parser limitation.

### Normalization may collapse meaningful contrasts

Accent, punctuation, and spacing differences are currently ignored. A configurable normalization object would be preferable if orthography becomes part of the research question.

### Ambiguity is bounded and scored optimistically

The best-pair tree metric can overestimate agreement when a candidate generates many incompatible parses but includes one matching parse. Future work could report ambiguity counts, parse-forest overlap, worst-case agreement, or an ambiguity penalty.

### Nonterminal mapping is heuristic

Mapped-labeled scores depend partly on acceptance-based matching. Report unlabeled structure metrics as an independent check.

### Derivation provenance for coverage targets

The current public coverage functions return surface witnesses. A future research extension should retain an explicit derivation trace and target identifier for every BC/UC witness. This would support rule-level error attribution and formal verification that each requested coverage target was actually exercised.

### Parse-tree comparison is constituent-based

Constituent brackets capture hierarchy and segmentation but do not directly compare production identities, grammatical feature structures, dependency relations, or semantic interpretations. These may be added as separate analysis layers.

## 17. Recommended experimental protocol

For each puzzle and candidate BNF:

1. Validate both grammars with the same start symbol and normalization policy.
2. Generate reference and candidate CDBC suites.
3. Record source self-rejections; investigate any nonzero count.
4. Report CDBC test-based completeness and correctness separately.
5. Publish all unique shortest undergeneration and overgeneration witnesses in machine-readable form.
6. Report reference CDBC analysis coverage.
7. Report unlabeled and mapped-labeled parse-tree metrics.
8. Report `max_trees_per_sentence` and parse-cap indicators.
9. Report grammar size metrics and nonterminal matching summaries.
10. State explicitly that no found counterexample is not a proof of equivalence.

This separation keeps language coverage, structural analysis, and nonterminal correspondence conceptually distinct and suitable for a research-paper evaluation section.
