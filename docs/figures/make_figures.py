"""Render the README figure from the recorded exact audit results."""

import json
from fractions import Fraction
from pathlib import Path
from typing import Any

from figure_style import COLORS, SANS, finish, new_figure, style_axes


FIGURE_DIR = Path(__file__).resolve().parent
SOURCE = Path("validation/exact.json")
REPO = FIGURE_DIR.parents[1]


def p_label(value: float) -> str:
    if value >= 0.001:
        return f"{value:.3f}"
    mantissa, exponent = f"{value:.2e}".split("e")
    return f"{mantissa} × $10^{{{int(exponent)}}}$"


def plot_example(results: dict[str, Any]) -> None:
    design = results["design"]
    examples = results["examples"]
    batch_size = design["batch_size"]
    alpha = Fraction(design["alpha"])
    dispersed, clustered = examples["dispersed"], examples["clustered"]
    coverage = dispersed["coverage"]
    miss_count = dispersed["miss_count"]
    fig, ax = new_figure(title="", subtitle="", height_px=560, dpi=220)
    style_axes(ax, grid_axis=None)
    ax.set_xlim(-8.5, batch_size + 12.5)
    ax.set_ylim(-0.68, 1.64)
    ax.set_yticks([])
    ax.set_xticks([])
    ax.text(-8.4, 1.53, "Batch", color=COLORS["dek"], fontsize=9.5, va="center", family=SANS)
    ax.text(batch_size + 2.0, 1.53, "Product p-value", color=COLORS["dek"],
            fontsize=9.5, va="center", family=SANS)

    positions = range(1, batch_size + 1)
    for y, label, example in ((0.96, "Dispersed", dispersed), (0.24, "Clustered", clustered)):
        misses = set(example["miss_positions"])
        covered = [position for position in positions if position not in misses]
        ax.hlines(y, 1, batch_size, color=COLORS["grid"], linewidth=0.65)
        ax.scatter(covered, [y] * len(covered), s=16, color=COLORS["neutral"], zorder=3)
        ax.vlines(sorted(misses), y - 0.16, y + 0.16, color=COLORS["main"], linewidth=2.55)
        ax.text(-8.4, y, label, color=COLORS["ink"], fontsize=11.2, va="center", family=SANS)
        ax.text(batch_size + 2.0, y, p_label(example["p_values"]["product"]["value"]),
                color=COLORS["ink"], fontsize=11.2, va="center", family=SANS)

    axis_y = -0.20
    ax.hlines(axis_y, 1, batch_size, color=COLORS["neutral"], linewidth=0.75)
    ticks = sorted({1, batch_size, *range(10, batch_size, 10)})
    for tick in ticks:
        ax.vlines(tick, axis_y, axis_y - 0.09, color=COLORS["neutral"], linewidth=0.75)
        ax.text(tick, axis_y - 0.16, str(tick), color=COLORS["muted"], fontsize=8.8,
                ha="center", va="center", family=SANS)
    ax.text((batch_size + 1) / 2, -0.56, "Prediction position", color=COLORS["dek"],
            fontsize=9.2, ha="center", va="center", family=SANS)
    finish(fig, note=None, source=None, credit=None, path=FIGURE_DIR / "audit-example.png")


def main() -> None:
    results = json.loads((REPO / SOURCE).read_text(encoding="utf-8"))
    plot_example(results)
    print("Rendered docs/figures/audit-example.png.")


if __name__ == "__main__":
    main()
