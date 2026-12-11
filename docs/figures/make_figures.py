"""Render the README figure from the recorded exact audit results."""

import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager


FIGURE_DIR = Path(__file__).resolve().parent
SOURCE = Path("validation/exact.json")
REPO = FIGURE_DIR.parents[1]
COLORS = {
    "ink": "#2a2a2a",
    "dek": "#565656",
    "muted": "#818181",
    "grid": "#d9d9d9",
    "main": "#006699",
    "neutral": "#b3b3b3",
}
FONT_DIRS = (
    "/System/Library/Fonts/Supplemental", "/Library/Fonts", "C:/Windows/Fonts",
    "/usr/share/fonts/truetype/liberation", "/usr/share/fonts/truetype/msttcorefonts",
)
FONT_FILES = (
    "Arial.ttf", "Arial Bold.ttf", "Arial Italic.ttf", "arial.ttf", "arialbd.ttf",
    "LiberationSans-Regular.ttf", "LiberationSans-Bold.ttf",
)


def sans_family() -> str:
    for directory in FONT_DIRS:
        for name in FONT_FILES:
            font = Path(directory) / name
            if font.exists():
                try:
                    font_manager.fontManager.addfont(str(font))
                except Exception:
                    pass
    installed = {font.name for font in font_manager.fontManager.ttflist}
    return next((name for name in ("Arial", "Liberation Sans") if name in installed), "DejaVu Sans")


def p_label(value: float) -> str:
    if value >= 0.001:
        return f"{value:.3f}"
    mantissa, exponent = f"{value:.2e}".split("e")
    return f"{mantissa} × $10^{{{int(exponent)}}}$"


def plot_example(results: dict[str, Any]) -> None:
    design = results["design"]
    examples = results["examples"]
    batch_size = design["batch_size"]
    dispersed, clustered = examples["dispersed"], examples["clustered"]
    family = sans_family()
    width, height, dpi = 1600, 560, 220
    left, right, bottom, top = 0.07, 0.93, 0.17, 0.883
    fig = plt.figure(figsize=(width / dpi, height / dpi), dpi=dpi, facecolor="white")
    ax = fig.add_axes([left + 0.02, bottom, right - left - 0.03, top - bottom])
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.set_axisbelow(True)
    ax.grid(False)
    ax.set_facecolor("white")
    ax.set_xlim(-8.5, batch_size + 12.5)
    ax.set_ylim(-0.68, 1.64)
    ax.set_yticks([])
    ax.set_xticks([])
    ax.text(-8.4, 1.53, "Batch", color=COLORS["dek"], fontsize=9.5, va="center", family=family)
    ax.text(batch_size + 2.0, 1.53, "Product p-value", color=COLORS["dek"],
            fontsize=9.5, va="center", family=family)

    positions = range(1, batch_size + 1)
    for y, label, example in ((0.96, "Dispersed", dispersed), (0.24, "Clustered", clustered)):
        misses = set(example["miss_positions"])
        covered = [position for position in positions if position not in misses]
        ax.hlines(y, 1, batch_size, color=COLORS["grid"], linewidth=0.65)
        ax.scatter(covered, [y] * len(covered), s=16, color=COLORS["neutral"], zorder=3)
        ax.vlines(sorted(misses), y - 0.16, y + 0.16, color=COLORS["main"], linewidth=2.55)
        ax.text(-8.4, y, label, color=COLORS["ink"], fontsize=11.2, va="center", family=family)
        ax.text(batch_size + 2.0, y, p_label(example["p_values"]["product"]["value"]),
                color=COLORS["ink"], fontsize=11.2, va="center", family=family)

    axis_y = -0.20
    ax.hlines(axis_y, 1, batch_size, color=COLORS["neutral"], linewidth=0.75)
    ticks = sorted({1, batch_size, *range(10, batch_size, 10)})
    for tick in ticks:
        ax.vlines(tick, axis_y, axis_y - 0.09, color=COLORS["neutral"], linewidth=0.75)
        ax.text(tick, axis_y - 0.16, str(tick), color=COLORS["muted"], fontsize=8.8,
                ha="center", va="center", family=family)
    ax.text((batch_size + 1) / 2, -0.56, "Prediction position", color=COLORS["dek"],
            fontsize=9.2, ha="center", va="center", family=family)
    fig.canvas.draw()
    box = ax.get_tightbbox(fig.canvas.get_renderer())
    overflow = left - box.x0 / width
    if overflow > 0:
        position = ax.get_position()
        ax.set_position([position.x0 + overflow, position.y0, position.width - overflow, position.height])
    fig.savefig(FIGURE_DIR / "audit-example.png", dpi=dpi, facecolor="white")
    plt.close(fig)


def main() -> None:
    results = json.loads((REPO / SOURCE).read_text(encoding="utf-8"))
    plot_example(results)
    print("Rendered docs/figures/audit-example.png.")


if __name__ == "__main__":
    main()
