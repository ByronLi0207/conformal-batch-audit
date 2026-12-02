"""Render the README figure and cover from the recorded exact audit results."""

import json
from fractions import Fraction
from pathlib import Path
from typing import Any

import figure_style
from figure_style import COLORS, finish, label_bars, new_figure, style_axes


FIGURE_DIR = Path(__file__).resolve().parent
SOURCE = Path("validation/exact.json")
REPO = FIGURE_DIR.parents[1]
CREDIT = "ByronLi0207/conformal-batch-audit"
SUPERSCRIPT = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")
# Matplotlib ships separate regular and bold DejaVu faces. Some system
# collections resolve both weights to their regular face in raster output.
SANS = "DejaVu Sans"


def p_label(value: float) -> str:
    if value >= 0.001:
        return f"{value:.3f}"
    mantissa, exponent = f"{value:.2e}".split("e")
    power = str(int(exponent)).translate(SUPERSCRIPT)
    return f"{mantissa} × 10{power}"


def plot_example(results: dict[str, Any]) -> None:
    design = results["design"]
    examples = results["examples"]
    batch_size = design["batch_size"]
    alpha = Fraction(design["alpha"])
    dispersed, clustered = examples["dispersed"], examples["clustered"]
    coverage = dispersed["coverage"]
    miss_count = dispersed["miss_count"]
    fig, ax = new_figure(
        title=f"Only clustered misses triggered an alert in two batches with {coverage:.0%} coverage.",
        subtitle=f"Miss positions in two {batch_size}-prediction synthetic batches using one shared cutoff.",
        height_px=900,
        dpi=220,
        title_chars=42,
        subtitle_chars=85,
    )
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
        ax.scatter(covered, [y] * len(covered), s=13, color=COLORS["neutral"], zorder=3)
        ax.vlines(sorted(misses), y - 0.15, y + 0.15, color=COLORS["main"], linewidth=2.25)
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
    fig._layout["u"] = 0.86
    finish(
        fig,
        note=f"Blue marks a miss. Each batch missed {miss_count} of {batch_size}. The audit cutoff is {float(alpha):.0%}.",
        source=SOURCE.as_posix(),
        credit=CREDIT,
        path=FIGURE_DIR / "audit-example.png",
    )


def plot_cover(results: dict[str, Any]) -> None:
    design = results["design"]
    sizes = results["nonrandomized_null_sizes"]
    joint = sizes["product"]["value"]
    naive = sizes["iid"]["value"]
    alpha = float(Fraction(design["alpha"]))
    fig, ax = new_figure(
        title=f"The naive binomial flags {naive:.2%} of null batches versus {joint:.2%} for the joint audit.",
        subtitle=(f"Exact false-alarm rates at a {alpha:.0%} cutoff "
                  f"({design['n_calibration']} calibration scores, {design['batch_size']} predictions)."),
        dpi=220,
        title_chars=47,
        subtitle_chars=83,
    )
    rates = [100 * joint, 100 * naive]
    cutoff = 100 * alpha
    centers = [0.14, 0.86]
    bars = ax.barh(centers, rates, height=0.42, color=[COLORS["neutral"], COLORS["main"]])
    label_bars(ax, bars, fmt="{:.2f}%", pad=0.30)
    ax.set_yticks(centers, ["Exact joint audit", "Naive binomial"])
    ax.tick_params(axis="y", labelsize=11.0, colors=COLORS["ink"], pad=10)
    ax.set_xlim(0, 12.7)
    ax.set_ylim(1.63, -0.63)
    ax.set_xticks([0, 2.5, 5, 7.5, 10], ["0", "2.5", "5", "7.5", "10%"])
    ax.axvline(cutoff, color=COLORS["ink"], linewidth=0.9, linestyle=(0, (4, 3)), zorder=4)
    ax.text(cutoff + 0.13, -0.45, f"Nominal false-alarm level, {alpha:.0%}",
            color=COLORS["ink"], fontsize=9.5, family=SANS, va="center")
    finish(
        fig,
        note="Rates average over calibration and audit draws under exchangeability.",
        source=SOURCE.as_posix(),
        credit=CREDIT,
        path=FIGURE_DIR / "cover.png",
        note_size=10.0,
    )


def main() -> None:
    figure_style.SANS = SANS
    results = json.loads((REPO / SOURCE).read_text(encoding="utf-8"))
    plot_example(results)
    plot_cover(results)
    print("Rendered docs/figures/audit-example.png and docs/figures/cover.png.")


if __name__ == "__main__":
    main()
