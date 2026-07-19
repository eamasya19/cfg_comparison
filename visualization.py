"""Research-oriented plots for BNF comparison results.

The functions in this module consume the dictionary returned by
``cfg_comparison.compare_grammars`` and produce figures analogous to those in
Fischer, Lämmel, and Zaytsev:

* test-set size comparison by coverage criterion;
* a 2x2 grammar-to-parser acceptance panel;
* a nonterminal acceptance heatmap;
* parse-tree agreement metrics;
* counterexample counts.

The plotting layer is intentionally separate from the comparison algorithms so
that experiments can be reproduced from saved JSON results without rerunning
parsing or generation.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

CRITERIA_ORDER = ("TC", "NC", "PC", "BC", "CDBC")
PLOT_ORDER = (
    "test_set_sizes",
    "acceptance_matrix",
    "nonterminal_heatmap",
    "parse_tree_metrics",
    "counterexample_counts",
)


class PlotDataError(ValueError):
    """Raised when a comparison result lacks fields required for plotting."""


def _full_result_sections(result: Mapping[str, Any]) -> tuple[Mapping[str, Any], ...]:
    try:
        comparison = result["comparison"]
        tree = result["parse_tree_comparison"]
        matching = result["nonterminal_matching"]
    except KeyError as exc:
        raise PlotDataError(
            "Plotting requires the full result returned by compare_grammars()."
        ) from exc
    return comparison, tree, matching


def _criterion_details(direction: Mapping[str, Any]) -> Mapping[str, Any]:
    try:
        return direction["criterion_details"]
    except KeyError as exc:
        raise PlotDataError("Missing criterion_details in comparison result.") from exc


def _rate_percent(value: float) -> float:
    return 100.0 * float(value)


def _save(fig: plt.Figure, output_path: str | Path, dpi: int) -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=dpi, bbox_inches="tight")
    plt.close(fig)
    return path


def _annotate_bars(ax: plt.Axes, bars: Iterable[Any], *, suffix: str = "") -> None:
    for bar in bars:
        height = float(bar.get_height())
        ax.annotate(
            f"{height:.0f}{suffix}",
            xy=(bar.get_x() + bar.get_width() / 2, height),
            xytext=(0, 3),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=8,
        )


def plot_test_set_sizes(
    result: Mapping[str, Any],
    output_path: str | Path,
    *,
    reference_label: str = "Reference",
    candidate_label: str = "Candidate",
    dpi: int = 200,
) -> Path:
    """Plot generated test-set sizes by criterion, analogous to paper Figure 5."""
    comparison, _, _ = _full_result_sections(result)
    a_details = _criterion_details(comparison["a_to_b"])
    b_details = _criterion_details(comparison["b_to_a"])

    reference_counts = [a_details[c]["generated_count"] for c in CRITERIA_ORDER]
    candidate_counts = [b_details[c]["generated_count"] for c in CRITERIA_ORDER]

    x = list(range(len(CRITERIA_ORDER)))
    width = 0.36
    fig, ax = plt.subplots(figsize=(8.2, 4.8))
    ref_bars = ax.bar(
        [value - width / 2 for value in x],
        reference_counts,
        width,
        label=reference_label,
    )
    cand_bars = ax.bar(
        [value + width / 2 for value in x],
        candidate_counts,
        width,
        label=candidate_label,
    )
    _annotate_bars(ax, ref_bars)
    _annotate_bars(ax, cand_bars)
    ax.set_xticks(x, CRITERIA_ORDER)
    ax.set_xlabel("Coverage criterion")
    ax.set_ylabel("Number of generated witnesses")
    ax.set_title("Systematic test-set sizes")
    ax.legend()
    ax.grid(axis="y", alpha=0.25)
    fig.text(
        0.99,
        0.015,
        "CDBC is the primary systematic criterion; the others are diagnostic.",
        ha="right",
        va="bottom",
        fontsize=8,
    )
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    return _save(fig, output_path, dpi)


def _self_rates(direction: Mapping[str, Any]) -> list[float]:
    details = _criterion_details(direction)
    rates: list[float] = []
    for criterion in CRITERIA_ORDER:
        generated = details[criterion]["generated_count"]
        accepted = details[criterion]["self_accepted_count"]
        rates.append(accepted / generated if generated else 0.0)
    return rates


def _cross_rates(direction: Mapping[str, Any]) -> list[float]:
    rates = direction.get("criterion_rates", {})
    return [float(rates.get(criterion, 0.0)) for criterion in CRITERIA_ORDER]


def _plot_acceptance_panel(
    ax: plt.Axes,
    rates: list[float],
    title: str,
    *,
    primary_label: str = "CDBC",
) -> None:
    values = [_rate_percent(rate) for rate in rates]
    x = list(range(len(CRITERIA_ORDER)))
    ax.plot(x, values, marker="o", linestyle="None", markersize=6)
    primary_index = CRITERIA_ORDER.index(primary_label)
    ax.plot(
        [primary_index],
        [values[primary_index]],
        marker="D",
        linestyle="None",
        markersize=8,
        markerfacecolor="none",
        markeredgewidth=1.5,
    )
    for index, value in enumerate(values):
        ax.annotate(
            f"{value:.0f}",
            (index, value),
            textcoords="offset points",
            xytext=(0, 6),
            ha="center",
            fontsize=7,
        )
    ax.set_xticks(x, CRITERIA_ORDER)
    ax.set_ylim(-3, 108)
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_title(title, fontsize=10)
    ax.grid(axis="y", alpha=0.25)


def plot_acceptance_matrix(
    result: Mapping[str, Any],
    output_path: str | Path,
    *,
    reference_label: str = "Reference",
    candidate_label: str = "Candidate",
    dpi: int = 200,
) -> Path:
    """Plot a 2x2 grammar-to-parser acceptance panel, analogous to Figure 6.

    Rows identify the grammar that generated the witnesses. Columns identify
    the grammar used as the parser. The diagonal panels are self-consistency;
    the off-diagonal panels are completeness and correctness.
    """
    comparison, _, _ = _full_result_sections(result)
    a_to_b = comparison["a_to_b"]
    b_to_a = comparison["b_to_a"]

    panels = (
        (
            _self_rates(a_to_b),
            f"{reference_label} → {reference_label}\nself-consistency",
        ),
        (
            _cross_rates(a_to_b),
            f"{reference_label} → {candidate_label}\ncompleteness",
        ),
        (
            _cross_rates(b_to_a),
            f"{candidate_label} → {reference_label}\ncorrectness",
        ),
        (
            _self_rates(b_to_a),
            f"{candidate_label} → {candidate_label}\nself-consistency",
        ),
    )

    fig, axes = plt.subplots(2, 2, figsize=(10.2, 7.2), sharey=True)
    for ax, (rates, title) in zip(axes.flat, panels):
        _plot_acceptance_panel(ax, rates, title)
    axes[0, 0].set_ylabel("Acceptance rate (%)")
    axes[1, 0].set_ylabel("Acceptance rate (%)")
    axes[1, 0].set_xlabel("Coverage criterion")
    axes[1, 1].set_xlabel("Coverage criterion")
    fig.suptitle(
        "Grammar-generated witnesses parsed by each grammar\n"
        "Diamond outline marks the primary CDBC result",
        fontsize=12,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    return _save(fig, output_path, dpi)


def plot_nonterminal_acceptance_heatmap(
    result: Mapping[str, Any],
    output_path: str | Path,
    *,
    reference_label: str = "Reference nonterminal",
    candidate_label: str = "Candidate nonterminal",
    annotate: bool = True,
    dpi: int = 200,
) -> Path:
    """Plot the nonterminal acceptance matrix, analogous to paper Figure 7."""
    _, _, matching = _full_result_sections(result)
    matrix = matching.get("matrix", {})
    rows = [nt for nt in matching.get("ref_nonterminals", []) if nt in matrix]
    columns = list(matching.get("cand_nonterminals", []))
    if not rows or not columns:
        raise PlotDataError("Nonterminal acceptance matrix is empty.")

    values = [
        [_rate_percent(matrix.get(row, {}).get(column, 0.0)) for column in columns]
        for row in rows
    ]
    width = max(7.0, 0.55 * len(columns) + 3.2)
    height = max(5.0, 0.45 * len(rows) + 2.8)
    fig, ax = plt.subplots(figsize=(width, height))
    image = ax.imshow(values, vmin=0, vmax=100, aspect="auto")
    colorbar = fig.colorbar(image, ax=ax)
    colorbar.set_label("Acceptance rate (%)")
    ax.set_xticks(range(len(columns)), columns, rotation=45, ha="right")
    ax.set_yticks(range(len(rows)), rows)
    ax.set_xlabel(candidate_label)
    ax.set_ylabel(reference_label)
    ax.set_title("Nonterminal matching acceptance matrix")

    cell_count = len(rows) * len(columns)
    should_annotate_all = annotate and cell_count <= 225
    for row_index, row in enumerate(rows):
        row_values = values[row_index]
        row_max = max(row_values) if row_values else 0.0
        for col_index, value in enumerate(row_values):
            if should_annotate_all or (annotate and value > 0 and value == row_max):
                ax.text(col_index, row_index, f"{value:.0f}", ha="center", va="center", fontsize=7)

    row_lookup = {name: index for index, name in enumerate(rows)}
    column_lookup = {name: index for index, name in enumerate(columns)}
    for match in matching.get("matches", []):
        row = match.get("ref_nt")
        column = match.get("cand_nt")
        if row in row_lookup and column in column_lookup:
            ax.add_patch(
                Rectangle(
                    (column_lookup[column] - 0.5, row_lookup[row] - 0.5),
                    1,
                    1,
                    fill=False,
                    linewidth=1.8,
                )
            )
    fig.text(
        0.02,
        0.015,
        "Outlined cells are the final one-to-one nonterminal matches.",
        ha="left",
        va="bottom",
        fontsize=8,
    )
    fig.tight_layout(rect=(0, 0.09, 1, 1))
    return _save(fig, output_path, dpi)


def plot_parse_tree_metrics(
    result: Mapping[str, Any],
    output_path: str | Path,
    *,
    dpi: int = 200,
) -> Path:
    """Plot the structural-analysis metrics added beyond the original paper."""
    _, tree, _ = _full_result_sections(result)
    labels = [
        "Analysis\ncoverage",
        "Unlabeled\nconstituent F1",
        "Mapped labeled\nconstituent F1",
        "Exact unlabeled\ntrees",
        "Exact mapped\nlabeled trees",
    ]
    values = [
        _rate_percent(tree.get("analysis_coverage", 0.0)),
        _rate_percent(tree.get("unlabeled_constituent_micro", {}).get("f1", 0.0)),
        _rate_percent(tree.get("mapped_labeled_constituent_micro", {}).get("f1", 0.0)),
        _rate_percent(tree.get("exact_unlabeled_tree_rate", 0.0)),
        _rate_percent(tree.get("exact_mapped_labeled_tree_rate", 0.0)),
    ]
    fig, ax = plt.subplots(figsize=(9.0, 4.9))
    bars = ax.bar(range(len(labels)), values)
    _annotate_bars(ax, bars, suffix="%")
    ax.set_xticks(range(len(labels)), labels)
    ax.set_ylim(0, 108)
    ax.set_ylabel("Score (%)")
    ax.set_title("Parse-tree analysis agreement")
    ax.grid(axis="y", alpha=0.25)
    fig.text(
        0.99,
        0.015,
        "F1 is computed on normalized-character constituent spans.",
        ha="right",
        va="bottom",
        fontsize=8,
    )
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    return _save(fig, output_path, dpi)


def plot_counterexample_counts(
    result: Mapping[str, Any],
    output_path: str | Path,
    *,
    dpi: int = 200,
) -> Path:
    """Plot undergeneration, overgeneration, and source self-rejection counts."""
    comparison, _, _ = _full_result_sections(result)
    a_to_b = comparison["a_to_b"]
    b_to_a = comparison["b_to_a"]
    labels = [
        "Undergeneration\n(reference → candidate)",
        "Overgeneration\n(candidate → reference)",
        "Reference\nself-rejections",
        "Candidate\nself-rejections",
    ]
    values = [
        len(a_to_b.get("rejected_examples", [])),
        len(b_to_a.get("rejected_examples", [])),
        len(a_to_b.get("source_self_rejections", [])),
        len(b_to_a.get("source_self_rejections", [])),
    ]
    fig, ax = plt.subplots(figsize=(9.0, 4.8))
    bars = ax.bar(range(len(labels)), values)
    _annotate_bars(ax, bars)
    ax.set_xticks(range(len(labels)), labels)
    ax.set_ylabel("Number of unique CDBC witnesses")
    ax.set_title("Counterexamples and self-consistency failures")
    ax.grid(axis="y", alpha=0.25)
    return _save(fig, output_path, dpi)


def _write_plot_guide(
    output_dir: Path,
    paths: Mapping[str, Path],
    *,
    reference_label: str,
    candidate_label: str,
) -> Path:
    """Write a GitHub-readable guide for the plots that were generated."""
    guide = output_dir / "PLOT_GUIDE.md"
    relative = {name: path.name for name, path in paths.items()}

    sections: dict[str, str] = {
        "test_set_sizes": f"""## Systematic test-set sizes

![Systematic test-set sizes]({relative.get('test_set_sizes', '')})

- The x-axis lists TC, NC, PC, BC, and CDBC.
- The y-axis is the number of unique generated witnesses.
- CDBC is the primary systematic test set. The other criteria are diagnostic.
- A larger bar does not mean a better grammar; it means that more witnesses were needed to exercise its structure.
""",
        "acceptance_matrix": f"""## Grammar-to-parser acceptance panel

![Acceptance panel]({relative.get('acceptance_matrix', '')})

Read each title as **generator -> parser**:

- `{reference_label} -> {reference_label}`: reference self-consistency.
- `{reference_label} -> {candidate_label}`: candidate completeness.
- `{candidate_label} -> {reference_label}`: candidate correctness.
- `{candidate_label} -> {candidate_label}`: candidate self-consistency.

The outlined diamond is CDBC, the primary result. A point at 100 means every generated witness for that criterion was accepted. The diagonal panels should normally be 100.
""",
        "nonterminal_heatmap": f"""## Nonterminal acceptance matrix

![Nonterminal matrix]({relative.get('nonterminal_heatmap', '')})

- Rows are {reference_label} nonterminals.
- Columns are {candidate_label} nonterminals.
- A cell is the percentage of CDBC witnesses generated from the row nonterminal that are accepted when the column nonterminal is used as the candidate start symbol.
- High isolated cells suggest corresponding grammatical categories.
- Outlined cells are the final one-to-one matches selected by the matching heuristic.
""",
        "parse_tree_metrics": f"""## Parse-tree agreement

![Parse-tree metrics]({relative.get('parse_tree_metrics', '')})

- Analysis coverage: fraction of reference CDBC witnesses accepted and parsed by both grammars.
- Unlabeled constituent F1: agreement about constituent boundaries, ignoring labels.
- Mapped labeled constituent F1: agreement after candidate nonterminal names are mapped to reference names.
- Exact rates: fraction of analyzed witnesses with fully identical constituent multisets.

Interpret F1 together with analysis coverage. High F1 on low coverage does not indicate good overall performance.
""",
        "counterexample_counts": f"""## Counterexample counts

![Counterexample counts]({relative.get('counterexample_counts', '')})

- Undergeneration: reference CDBC witnesses rejected by the candidate.
- Overgeneration: candidate CDBC witnesses rejected by the reference.
- Self-rejections indicate implementation or normalization inconsistency and are not grammar-difference evidence.
""",
    }

    body = [
        "# BNF comparison plots",
        "",
        f"These figures compare **{reference_label}** with **{candidate_label}**.",
        "",
    ]
    for key in PLOT_ORDER:
        if key in paths:
            body.append(sections[key].rstrip())
            body.append("")
    body.extend(
        [
            "## Scope",
            "",
            "These plots summarize generated tests over the configured normalized surface language. No counterexample found is not a proof that the context-free grammars are equivalent.",
            "",
        ]
    )
    guide.write_text("\n".join(body), encoding="utf-8")
    return guide


def _normalize_plot_selection(selected_plots: Iterable[str] | None) -> tuple[str, ...]:
    if selected_plots is None:
        return PLOT_ORDER
    requested = set(selected_plots)
    unknown = sorted(requested - set(PLOT_ORDER))
    if unknown:
        raise ValueError(
            "Unknown plot name(s): " + ", ".join(unknown) + ". Valid names: "
            + ", ".join(PLOT_ORDER)
        )
    if not requested:
        raise ValueError("selected_plots cannot be empty")
    return tuple(name for name in PLOT_ORDER if name in requested)


def _write_plot_manifest(
    output_dir: Path,
    paths: Mapping[str, Path],
    *,
    reference_label: str,
    candidate_label: str,
    file_format: str,
    dpi: int,
    guide_path: Path | None,
) -> Path:
    """Write machine-readable figure metadata for reproducibility."""
    manifest_path = output_dir / "plot_manifest.json"
    manifest = {
        "schema_version": 1,
        "reference_label": reference_label,
        "candidate_label": candidate_label,
        "file_format": file_format,
        "dpi": dpi,
        "plots": {name: path.name for name, path in paths.items()},
        "plot_guide": guide_path.name if guide_path is not None else None,
        "primary_systematic_criterion": "CDBC",
        "rate_storage": "fractions in JSON; percentages in figures",
    }
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest_path


def generate_comparison_plots(
    result: Mapping[str, Any],
    output_dir: str | Path,
    *,
    reference_label: str = "Reference",
    candidate_label: str = "Candidate",
    file_format: str = "png",
    dpi: int = 200,
    selected_plots: Iterable[str] | None = None,
    write_guide: bool = True,
    annotate_heatmap: bool = True,
) -> Dict[str, str]:
    """Generate selected paper-style comparison plots.

    Parameters
    ----------
    result:
        Full dictionary returned by ``compare_grammars``.
    output_dir:
        Directory in which figure files are written.
    file_format:
        ``png``, ``pdf``, or ``svg``. Vector formats are recommended for paper
        figures; PNG is convenient for GitHub previews.
    dpi:
        Raster resolution used by Matplotlib. Relevant mainly for PNG.
    selected_plots:
        Iterable containing any of ``PLOT_ORDER``. ``None`` generates all.
    write_guide:
        Write a GitHub-readable ``PLOT_GUIDE.md`` beside the figures.
    annotate_heatmap:
        Draw numeric percentages in the nonterminal heatmap where legible.

    Returns
    -------
    dict[str, str]
        Paths to generated figures, the optional guide, and a JSON manifest.
    """
    normalized_format = file_format.lower().lstrip(".")
    if normalized_format not in {"png", "pdf", "svg"}:
        raise ValueError("file_format must be one of: png, pdf, svg")
    if dpi <= 0:
        raise ValueError("dpi must be positive")

    selection = _normalize_plot_selection(selected_plots)
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)

    paths: dict[str, Path] = {}
    if "test_set_sizes" in selection:
        paths["test_set_sizes"] = plot_test_set_sizes(
            result,
            directory / f"test_set_sizes.{normalized_format}",
            reference_label=reference_label,
            candidate_label=candidate_label,
            dpi=dpi,
        )
    if "acceptance_matrix" in selection:
        paths["acceptance_matrix"] = plot_acceptance_matrix(
            result,
            directory / f"acceptance_matrix.{normalized_format}",
            reference_label=reference_label,
            candidate_label=candidate_label,
            dpi=dpi,
        )
    if "nonterminal_heatmap" in selection:
        paths["nonterminal_heatmap"] = plot_nonterminal_acceptance_heatmap(
            result,
            directory / f"nonterminal_acceptance_heatmap.{normalized_format}",
            reference_label=f"{reference_label} nonterminal",
            candidate_label=f"{candidate_label} nonterminal",
            annotate=annotate_heatmap,
            dpi=dpi,
        )
    if "parse_tree_metrics" in selection:
        paths["parse_tree_metrics"] = plot_parse_tree_metrics(
            result,
            directory / f"parse_tree_metrics.{normalized_format}",
            dpi=dpi,
        )
    if "counterexample_counts" in selection:
        paths["counterexample_counts"] = plot_counterexample_counts(
            result,
            directory / f"counterexample_counts.{normalized_format}",
            dpi=dpi,
        )

    guide_path = None
    if write_guide:
        guide_path = _write_plot_guide(
            directory,
            paths,
            reference_label=reference_label,
            candidate_label=candidate_label,
        )

    manifest_path = _write_plot_manifest(
        directory,
        paths,
        reference_label=reference_label,
        candidate_label=candidate_label,
        file_format=normalized_format,
        dpi=dpi,
        guide_path=guide_path,
    )

    output = {name: str(path) for name, path in paths.items()}
    if guide_path is not None:
        output["plot_guide"] = str(guide_path)
    output["plot_manifest"] = str(manifest_path)
    return output


__all__ = [
    "CRITERIA_ORDER",
    "PLOT_ORDER",
    "PlotDataError",
    "plot_test_set_sizes",
    "plot_acceptance_matrix",
    "plot_nonterminal_acceptance_heatmap",
    "plot_parse_tree_metrics",
    "plot_counterexample_counts",
    "generate_comparison_plots",
]
