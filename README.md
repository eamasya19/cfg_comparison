# Coverage-Driven Comparison of Puzzle BNFs

This repository compares two context-free grammars intended to describe the same puzzle language. One grammar is treated as the **golden reference BNF** and the other as a **candidate BNF**.

The implementation is based on the methodology in Fischer, Lämmel, and Zaytsev, *Comparison of Context-free Grammars Based on Parsing Generated Test Data*. Because equivalence of arbitrary context-free grammars is undecidable, the framework does not claim to prove equivalence. It systematically generates diagnostic strings and searches for evidence of nonequivalence.

## Quick start

### Requirements

```bash
pip install matplotlib   # only needed for visualization
```

### Command-line interface

**Full comparison with plots (recommended)**

```bash
python run_comparison.py \
  --ref-file golden.bnf \
  --cand-file candidate.bnf \
  --output result.json \
  --plots \
  --pretty
```

This runs the complete pipeline (language comparison, nonterminal matching, parse-tree analysis) and writes all paper-style figures to `result_plots/`.

**Inline grammars**

```bash
python run_comparison.py \
  --ref '<sentence> ::= "a" | "b"' \
  --cand '<sentence> ::= "a"' \
  --mode full \
  --pretty
```

**Grammar files with custom options**

```bash
python run_comparison.py \
  --ref-file golden.bnf \
  --cand-file candidate.bnf \
  --mode full \
  --max-parse-trees 32 \
  --output comparison.json \
  --pretty
```

**Available modes**

| Mode | Description |
|------|-------------|
| `full` | Language, nonterminal, and parse-tree comparison (default) |
| `asymmetric` | Completeness and correctness relative to the reference |
| `symmetric` | Both language directions |
| `match` | Nonterminal acceptance matrix and matches |
| `trees` | Parse-tree comparison only |

CLI failures return a structured JSON error on stderr and exit status 2.

### Python API

**Full comparison**

```python
from cfg_comparison import compare_grammars

result = compare_grammars(
    reference_bnf,
    candidate_bnf,
    start="sentence",
    max_trees_per_sentence=32,
)
```

Top-level output keys:

```text
comparison
parse_tree_comparison
nonterminal_matching
metrics
summary
assumptions
```

**Asymmetric reference evaluation**

```python
from cfg_comparison import asymmetric_compare

result = asymmetric_compare(reference_bnf, candidate_bnf)

completeness = result["completeness"]["primary_rate"]
correctness = result["correctness"]["primary_rate"]
```

**Symmetric language comparison**

```python
from cfg_comparison import symmetric_compare

result = symmetric_compare(grammar_a, grammar_b)
```

The result has `a_to_b` and `b_to_a` sections and no combined scalar.

**Parse-tree comparison only**

```python
from cfg_comparison import compare_parse_trees

result = compare_parse_trees(
    reference_bnf,
    candidate_bnf,
    max_trees_per_sentence=32,
)
```

**Individual coverage suites**

```python
from cfg_comparison import Grammar, generate_cdbc

grammar = Grammar(bnf_text)
tests = generate_cdbc(grammar, "sentence")
```

### Visualization

The package generates paper-style figures analogous to the main plots in the comparison paper. Plotting consumes the full dictionary returned by `compare_grammars()`, so figures can be regenerated from stored results without rerunning the experiment. Matplotlib is required for visualization (`pip install matplotlib`).

**CLI: generate all figures**

```bash
python run_comparison.py \
  --ref-file golden.bnf \
  --cand-file candidate.bnf \
  --output result.json \
  --plots \
  --pretty
```

Because `--output result.json` is present, the figures are written automatically to `result_plots/`. Without `--output`, the default directory is `comparison_plots/`.

**CLI: choose the output directory and format**

```bash
python run_comparison.py \
  --ref-file golden.bnf \
  --cand-file candidate.bnf \
  --output result.json \
  --plots-dir figures \
  --plot-format png \
  --ref-label "Golden BNF" \
  --cand-label "Generated BNF" \
  --pretty
```

The command writes:

```text
figures/
├── test_set_sizes.png
├── acceptance_matrix.png
├── nonterminal_acceptance_heatmap.png
├── parse_tree_metrics.png
├── counterexample_counts.png
├── PLOT_GUIDE.md
└── plot_manifest.json
```

**CLI: generate only selected figures**

```bash
python run_comparison.py \
  --ref-file golden.bnf \
  --cand-file candidate.bnf \
  --plots-dir figures \
  --plot acceptance \
  --plot nonterminals \
  --plot parse-trees
```

Available plot names: `test-set-sizes`, `acceptance`, `nonterminals`, `parse-trees`, `counterexamples`. `--plot all` is equivalent to `--plots`.

**CLI: regenerate figures from a saved result**

```bash
python run_comparison.py \
  --result-file result.json \
  --plots-dir regenerated_figures \
  --plot-format pdf
```

Use `--plot-format pdf` or `--plot-format svg` for vector figures in a research paper. Use PNG for convenient GitHub previews. `--plot-dpi` controls raster resolution (default: 200). `--no-plot-guide` disables the Markdown guide, and `--no-heatmap-annotations` removes numeric labels from dense heatmaps.

**Python API: generate figures**

```python
from cfg_comparison import compare_grammars
from visualization import generate_comparison_plots

result = compare_grammars(golden_bnf, candidate_bnf)
paths = generate_comparison_plots(
    result,
    "figures",
    reference_label="Golden BNF",
    candidate_label="Generated BNF",
    file_format="pdf",
)
```

**Python API: generate individual figures**

```python
from visualization import (
    plot_test_set_sizes,
    plot_acceptance_matrix,
    plot_nonterminal_acceptance_heatmap,
    plot_parse_tree_metrics,
    plot_counterexample_counts,
)

plot_test_set_sizes(result, "figures/sizes.png")
plot_acceptance_matrix(result, "figures/acceptance.png")
plot_nonterminal_acceptance_heatmap(result, "figures/nonterminals.png")
plot_parse_tree_metrics(result, "figures/trees.png")
plot_counterexample_counts(result, "figures/counts.png")
```

### Running tests

```bash
python -m pytest test_cfg_comparison.py -q
```

---

## 1. Evaluation objectives

Let:

- `G_ref` be the golden reference grammar.
- `G_candidate` be the candidate grammar.
- `L(G)` be the set of normalized strings generated by grammar `G`.

The framework evaluates the two language directions separately.

### Test-based completeness

Generate a test set `T_ref` from the reference grammar and parse every test with the candidate grammar.

```text
T_ref is generated from G_ref

test_based_completeness
    = number of strings in T_ref accepted by G_candidate
      --------------------------------------------------
                  number of strings in T_ref
```

Equivalent compact notation:

```text
test_based_completeness
    = |{x in T_ref : G_candidate accepts x}| / |T_ref|
```

A reference-generated string rejected by the candidate is an **undergeneration counterexample**.

### Test-based correctness

Generate a test set `T_candidate` from the candidate grammar and parse every test with the reference grammar.

```text
T_candidate is generated from G_candidate

test_based_correctness
    = number of strings in T_candidate accepted by G_ref
      -------------------------------------------------
                number of strings in T_candidate
```

Equivalent compact notation:

```text
test_based_correctness
    = |{x in T_candidate : G_ref accepts x}| / |T_candidate|
```

A candidate-generated string rejected by the reference is an **overgeneration counterexample**.

These quantities are directional. The implementation intentionally does **not** combine them into a single "equivalence score." A combined scalar obscures the distinction between undergeneration and overgeneration and can be misinterpreted as proof-level equivalence.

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

Coverage generation forces a route from the chosen root to a target nonterminal. The target production or target child expansion is inserted at that point, while unrelated symbols use shortest completions. This follows the paper's "tree with a hole" principle.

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

The field `analysis_coverage` is calculated as follows:

```text
analysis_coverage
    = number of reference CDBC strings parsed by both grammars
      --------------------------------------------------------
               total number of reference CDBC strings
```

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

The implementation compares the reference and candidate constituent **multisets**.

Let:

- `B_ref` be the reference constituent multiset.
- `B_candidate` be the candidate constituent multiset.
- `overlap` be the size of their multiset intersection.

```text
precision = overlap / size(B_candidate)
recall    = overlap / size(B_ref)
F1        = 2 * precision * recall / (precision + recall)
```

When a denominator is zero, the implementation uses the explicit edge-case policy in the code rather than performing division by zero.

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

For every reference nonterminal `i` and candidate nonterminal `j`, the acceptance matrix contains:

```text
M[i][j]
    = number of CDBC tests rooted at reference nonterminal i
      that are accepted when candidate nonterminal j is the start symbol
      -------------------------------------------------------------------
             total CDBC tests rooted at reference nonterminal i
```

Thus, `M[i][j] = 1.0` means that candidate nonterminal `j` accepts every generated CDBC witness for reference nonterminal `i`.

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

## 9. Output interpretation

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

Avoid writing "the grammars are equivalent" unless the language is finite and has been exhaustively enumerated.

## 10. Rejected-example retention

All unique CDBC rejections are retained. There is no fixed display limit such as 50 examples. Counterexamples are sorted by:

1. normalized length
2. normalized lexical form
3. original form

Large experiments may therefore produce large JSON files. For publication workflows, retain the complete machine-readable report and present a selected set of shortest examples in tables or appendices.

## 11. Reproducibility and determinism

Generation, matching, parsing, ambiguity selection, and sorting are deterministic for fixed:

- grammar text
- start symbol
- normalization policy
- `max_trees_per_sentence`
- Python implementation version

No random generation is used in the primary reported metrics.

## 12. Visualization figures

### Figure 1: systematic test-set sizes

This grouped bar chart is analogous to Figure 5 of the paper.

- The x-axis contains TC, NC, PC, BC, and CDBC.
- The y-axis is the number of unique witnesses generated for each criterion.
- Separate bars are shown for the reference and candidate grammar.
- CDBC remains the primary systematic criterion. The other bars are diagnostic and are not pooled into the primary score.

A larger bar does **not** mean the grammar is better or worse. It means more short witnesses were required to exercise the relevant grammatical structure.

### Figure 2: 2 by 2 acceptance panel

This is the two-grammar analogue of Figure 6 of the paper. Each panel title has the form:

```text
generator grammar -> parser grammar
```

The four panels mean:

```text
Reference -> Reference    source self-consistency
Reference -> Candidate    candidate completeness
Candidate -> Reference    candidate correctness
Candidate -> Candidate    source self-consistency
```

Each point is an acceptance rate for one coverage criterion. The outlined diamond marks CDBC, the primary result. The diagonal self-consistency panels should normally be 100 percent. A lower off-diagonal point indicates a language disagreement exposed by that criterion.

### Figure 3: nonterminal acceptance heatmap

This is analogous to the acceptance matrix in Figure 7 of the paper.

- Each row is a reference nonterminal.
- Each column is a candidate nonterminal.
- A cell gives the percentage of CDBC witnesses rooted at the reference nonterminal that are accepted when the candidate nonterminal is used as the candidate start symbol.
- A value near 100 percent means the candidate category accepts almost all examples generated for the reference category.
- Outlined cells are the final one-to-one matches selected by the matching heuristic.

The heatmap is diagnostic. A high value can occur because one candidate nonterminal is too permissive, so the selected matches and surrounding row/column pattern should be inspected together.

### Figure 4: parse-tree agreement

This figure is an extension beyond the original paper. It reports:

- analysis coverage;
- unlabeled constituent micro F1;
- mapped labeled constituent micro F1;
- exact unlabeled tree rate;
- exact mapped labeled tree rate.

Analysis coverage is essential for interpretation. A candidate can obtain high tree F1 on a small subset while rejecting many reference witnesses. Therefore, tree agreement must always be reported together with language-level completeness and analysis coverage.

### Figure 5: counterexample counts

This chart reports:

- undergeneration witnesses: generated by the reference and rejected by the candidate;
- overgeneration witnesses: generated by the candidate and rejected by the reference;
- reference and candidate source self-rejections.

Self-rejections indicate an implementation, normalization, or unsupported-grammar problem. They are not treated as evidence that the two languages differ.

### Plotting assumptions and design choices

- Figures are derived from the full `compare_grammars()` result.
- Percentages are multiplied by 100 only for display; stored JSON rates remain in the range 0 to 1.
- No combined equivalence scalar is plotted.
- CDBC is visually distinguished by marker shape rather than by changing the definition or weighting of the score.
- The 2 by 2 panel preserves the directionality of completeness and correctness.
- The nonterminal matrix uses the same CDBC witness sets as the matching algorithm.
- For large nonterminal matrices, only row-maximum nonzero cells are annotated to avoid unreadable text; all values remain available through the color scale and JSON matrix.
- Matplotlib uses a noninteractive backend so plots can be generated in CI, containers, and remote servers.
- `PLOT_GUIDE.md` is generated next to the images and embeds them with plain GitHub-compatible Markdown.

These figures summarize generated evidence. They do not convert the test-based method into a proof of CFG equivalence.

## 13. Tests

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
- individual and batch visualization functions
- CLI plot generation and regeneration from saved JSON

## 14. File layout

- `verifier.py`: normalization, strict BNF parser, recognizer, parse trees, legacy example verifier
- `cfg_comparison.py`: coverage generation, directional comparison, nonterminal matching, parse-tree metrics
- `visualization.py`: paper-style figures (test-set sizes, acceptance matrix, nonterminal heatmap, parse-tree metrics, counterexample counts)
- `run_comparison.py`: JSON command-line interface with integrated plot generation
- `test_cfg_comparison.py`: automated tests
- `README.md`: design, assumptions, metrics, and reporting guidance

## 15. Known limitations and future work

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

## 16. Recommended experimental protocol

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
