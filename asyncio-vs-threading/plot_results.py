from __future__ import annotations

import argparse
import csv
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any

import matplotlib
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter

matplotlib.use("Agg")

import matplotlib.pyplot as plt


MODEL_COLORS = {
    "asyncio": "#1b9e77",
    "threading": "#d95f02",
}

MODEL_LABELS = {
    "asyncio": "Asyncio",
    "threading": "Threading",
}

WORKLOAD_ORDER = ["sleep", "local-http", "mixed-http", "cpu", "external-http"]

METRICS = {
    "throughput_ops_per_second": "Throughput (ops/s)",
    "p95_ms": "P95 latency (ms)",
    "peak_rss_mb": "Peak RSS (MB)",
    "cpu_percent": "CPU (%)",
}

ANNOTATED_METRICS = {"throughput_ops_per_second", "peak_rss_mb", "p95_ms"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Plot asyncio vs threading benchmark CSV results.")
    parser.add_argument("input_csv", nargs="+", type=Path)
    parser.add_argument("--output-dir", type=Path, default=Path("plots"))
    parser.add_argument("--formats", nargs="+", choices=["png", "svg"], default=["png"])
    return parser.parse_args()


def load_rows(paths: list[Path]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for path in paths:
        with path.open("r", newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            rows.extend(reader)
    return rows


def median_by_group(rows: list[dict[str, str]]) -> dict[tuple[str, str, int], dict[str, float]]:
    grouped: dict[tuple[str, str, int], list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        key = (row["workload"], row["model"], int(row["concurrency"]))
        grouped[key].append(row)

    summary: dict[tuple[str, str, int], dict[str, float]] = {}
    for key, group_rows in grouped.items():
        summary[key] = {
            metric: statistics.median(float(row[metric]) for row in group_rows)
            for metric in METRICS
        }
    return summary


def nice_title(workload: str) -> str:
    return workload.replace("-", " ").title()


def workload_sort_key(workload: str) -> tuple[int, str]:
    try:
        return (WORKLOAD_ORDER.index(workload), workload)
    except ValueError:
        return (len(WORKLOAD_ORDER), workload)


def apply_style() -> None:
    plt.rcParams.update(
        {
            "figure.facecolor": "#fbfaf6",
            "axes.facecolor": "#fffdf8",
            "axes.edgecolor": "#2f2f2f",
            "axes.labelcolor": "#222222",
            "axes.titlecolor": "#111111",
            "text.color": "#111111",
            "xtick.color": "#222222",
            "ytick.color": "#222222",
            "grid.color": "#cfc7bb",
            "grid.alpha": 0.35,
            "font.size": 11,
            "axes.titlesize": 15,
            "axes.labelsize": 12,
            "legend.fontsize": 11,
            "lines.solid_capstyle": "round",
            "lines.solid_joinstyle": "round",
        }
    )


def metric_formatter(metric: str) -> FuncFormatter | None:
    if metric == "throughput_ops_per_second":
        return FuncFormatter(lambda value, _: f"{value:,.0f}")
    if metric in {"peak_rss_mb", "cpu_percent"}:
        return FuncFormatter(lambda value, _: f"{value:,.0f}")
    return None


def annotate_last_point(axis: Axes, metric: str, model: str, x: int, y: float) -> None:
    if metric not in ANNOTATED_METRICS:
        return
    if metric == "throughput_ops_per_second":
        label = f"{MODEL_LABELS.get(model, model)} {y:,.0f}"
    elif metric == "peak_rss_mb":
        label = f"{MODEL_LABELS.get(model, model)} {y:.1f} MB"
    else:
        label = f"{MODEL_LABELS.get(model, model)} {y:.0f} ms"
    axis.annotate(
        label,
        xy=(x, y),
        xytext=(8, 0),
        textcoords="offset points",
        fontsize=8,
        color=MODEL_COLORS.get(model, "#444444"),
        va="center",
        bbox={"boxstyle": "round,pad=0.15", "fc": "#fffdf8", "ec": "none", "alpha": 0.82},
    )


def save_figure(fig: Figure, output_dir: Path, stem: str, formats: list[str]) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    for image_format in formats:
        fig.savefig(str(output_dir / f"{stem}.{image_format}"), dpi=180)


def make_workload_figure() -> tuple[Figure, list[Axes], Axes]:
    fig = plt.figure(figsize=(12.6, 8.9), constrained_layout=True)
    grid = fig.add_gridspec(3, 2, height_ratios=[0.16, 1, 1])
    header_axis = fig.add_subplot(grid[0, :])
    header_axis.axis("off")
    axes = [
        fig.add_subplot(grid[1, 0]),
        fig.add_subplot(grid[1, 1]),
        fig.add_subplot(grid[2, 0]),
        fig.add_subplot(grid[2, 1]),
    ]
    return fig, axes, header_axis


def add_header(header_axis: Axes, title: str, handles: list[Any], labels: list[str]) -> None:
    header_axis.text(0.5, 0.8, title, ha="center", va="center", fontsize=17, fontweight="semibold")
    if handles:
        header_axis.legend(
            handles,
            labels,
            loc="lower center",
            bbox_to_anchor=(0.5, 0.02),
            ncol=max(1, len(handles)),
            frameon=False,
            handlelength=2.5,
            columnspacing=1.4,
        )


def style_axis(axis: Axes, metric: str) -> None:
    axis.grid(True)
    formatter = metric_formatter(metric)
    if formatter is not None:
        axis.yaxis.set_major_formatter(formatter)
    axis.spines["top"].set_alpha(0.65)
    axis.spines["right"].set_alpha(0.65)


def plot_workload(
    workload: str,
    summary: dict[tuple[str, str, int], dict[str, float]],
    output_dir: Path,
    formats: list[str],
) -> None:
    apply_style()
    fig, axes_flat, header_axis = make_workload_figure()
    models = sorted({model for workload_name, model, _ in summary if workload_name == workload})

    for axis, (metric, label) in zip(axes_flat, METRICS.items()):
        for model in models:
            points = sorted(
                (
                    concurrency,
                    summary[(workload, model, concurrency)][metric],
                )
                for workload_name, model_name, concurrency in summary
                if workload_name == workload and model_name == model
            )
            if not points:
                continue
            axis.plot(
                [point[0] for point in points],
                [point[1] for point in points],
                marker="o",
                linewidth=2.8,
                markersize=7,
                color=MODEL_COLORS.get(model, "#444444"),
                label=MODEL_LABELS.get(model, model),
            )
            last_x, last_y = points[-1]
            annotate_last_point(axis, metric, model, last_x, last_y)
        axis.set_title(label)
        axis.set_xlabel("Concurrency")
        style_axis(axis, metric)

    axes_flat[0].set_ylabel("Ops/s")
    axes_flat[1].set_ylabel("Milliseconds")
    axes_flat[2].set_ylabel("MB")
    axes_flat[3].set_ylabel("Percent")
    handles, labels = axes_flat[0].get_legend_handles_labels()
    add_header(header_axis, f"Asyncio vs Threading: {nice_title(workload)}", handles, labels)
    save_figure(fig, output_dir, workload, formats)
    plt.close(fig)


def plot_dashboard(summary: dict[tuple[str, str, int], dict[str, float]], output_dir: Path, formats: list[str]) -> None:
    apply_style()
    workloads = sorted({workload for workload, _, _ in summary}, key=workload_sort_key)
    fig = plt.figure(figsize=(16.6, 3.9 * len(workloads) + 1.2), constrained_layout=True)
    grid = fig.add_gridspec(len(workloads) + 1, len(METRICS), height_ratios=[0.14] + [1] * len(workloads))
    header_axis = fig.add_subplot(grid[0, :])
    header_axis.axis("off")
    axes_grid = []
    for row_index in range(len(workloads)):
        axes_grid.append([fig.add_subplot(grid[row_index + 1, column_index]) for column_index in range(len(METRICS))])

    for row_index, workload in enumerate(workloads):
        models = sorted({model for workload_name, model, _ in summary if workload_name == workload})
        for column_index, (metric, label) in enumerate(METRICS.items()):
            axis = axes_grid[row_index][column_index]
            for model in models:
                points = sorted(
                    (
                        concurrency,
                        summary[(workload, model, concurrency)][metric],
                    )
                    for workload_name, model_name, concurrency in summary
                    if workload_name == workload and model_name == model
                )
                if not points:
                    continue
                axis.plot(
                    [point[0] for point in points],
                    [point[1] for point in points],
                    marker="o",
                    linewidth=2.2,
                    markersize=4.6,
                    color=MODEL_COLORS.get(model, "#444444"),
                    label=MODEL_LABELS.get(model, model),
                )
            if row_index == 0:
                axis.set_title(label)
            axis.set_xlabel("Concurrency")
            style_axis(axis, metric)
            if column_index == 0:
                axis.set_ylabel(nice_title(workload), fontweight="semibold")
    handles, labels = axes_grid[0][0].get_legend_handles_labels()
    add_header(header_axis, "Asyncio vs Threading Dashboard", handles, labels)
    save_figure(fig, output_dir, "dashboard", formats)
    plt.close(fig)


def write_summary_markdown(summary: dict[tuple[str, str, int], dict[str, float]], output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    workloads = sorted({workload for workload, _, _ in summary})
    lines = ["# Plot Summary", ""]
    for workload in workloads:
        lines.append(f"## {nice_title(workload)}")
        lines.append("")
        lines.append("| Model | Concurrency | Throughput (ops/s) | P95 (ms) | Peak RSS (MB) | CPU (%) |")
        lines.append("| --- | ---: | ---: | ---: | ---: | ---: |")
        for model in sorted({model for workload_name, model, _ in summary if workload_name == workload}):
            points = sorted(
                (
                    concurrency,
                    summary[(workload, model, concurrency)],
                )
                for workload_name, model_name, concurrency in summary
                if workload_name == workload and model_name == model
            )
            for concurrency, metrics in points:
                lines.append(
                    f"| {model} | {concurrency} | {metrics['throughput_ops_per_second']:.2f} | {metrics['p95_ms']:.2f} | {metrics['peak_rss_mb']:.2f} | {metrics['cpu_percent']:.2f} |"
                )
        lines.append("")
    (output_dir / "plot-summary.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    args = parse_args()
    rows = load_rows(args.input_csv)
    if not rows:
        raise RuntimeError("No rows found in the provided CSV files")
    summary = median_by_group(rows)
    workloads = sorted({workload for workload, _, _ in summary}, key=workload_sort_key)
    for workload in workloads:
        plot_workload(workload, summary, args.output_dir, args.formats)
    plot_dashboard(summary, args.output_dir, args.formats)
    write_summary_markdown(summary, args.output_dir)


if __name__ == "__main__":
    main()