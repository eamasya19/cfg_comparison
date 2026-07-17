# BNF comparison plots

These figures compare **Golden BNF** with **Candidate BNF**.

## 1. Systematic test-set sizes

![Systematic test-set sizes](test_set_sizes.png)

- The x-axis lists TC, NC, PC, BC, and CDBC.
- The y-axis is the number of unique generated witnesses.
- CDBC is the primary systematic test set. The other criteria are diagnostic.
- A larger bar does not mean a better grammar; it means the grammar requires more witnesses to exercise its structure.

## 2. Grammar-to-parser acceptance panel

![Acceptance panel](acceptance_matrix.png)

Read each title as **generator → parser**:

- `Golden BNF → Golden BNF`: reference self-consistency.
- `Golden BNF → Candidate BNF`: candidate completeness.
- `Candidate BNF → Golden BNF`: candidate correctness.
- `Candidate BNF → Candidate BNF`: candidate self-consistency.

The outlined diamond is CDBC, the primary result. A point at 100 means every generated witness for that criterion was accepted. Lower values identify disagreement. The diagonal panels should normally be 100.

## 3. Nonterminal acceptance matrix

![Nonterminal matrix](nonterminal_acceptance_heatmap.png)

- Rows are reference nonterminals.
- Columns are candidate nonterminals.
- A cell is the percentage of CDBC witnesses generated from the row nonterminal that are accepted when the column nonterminal is used as the candidate start symbol.
- High isolated cells suggest corresponding grammatical categories.
- Outlined cells are the final one-to-one matches selected by the matching heuristic.

## 4. Parse-tree agreement

![Parse-tree metrics](parse_tree_metrics.png)

- Analysis coverage: fraction of reference CDBC witnesses accepted and parsed by both grammars.
- Unlabeled constituent F1: agreement about constituent boundaries, ignoring labels.
- Mapped labeled constituent F1: agreement after candidate nonterminal names are mapped to reference names.
- Exact rates: fraction of analyzed witnesses with fully identical constituent multisets.

Interpret F1 together with analysis coverage. High F1 on low coverage does not indicate good overall performance.

## 5. Counterexample counts

![Counterexample counts](counterexample_counts.png)

- Undergeneration: reference CDBC witnesses rejected by the candidate.
- Overgeneration: candidate CDBC witnesses rejected by the reference.
- Self-rejections indicate implementation or normalization inconsistency and are not grammar-difference evidence.

## Scope

These plots summarize generated tests over the configured normalized surface language. No counterexample found is not a proof that the context-free grammars are equivalent.
