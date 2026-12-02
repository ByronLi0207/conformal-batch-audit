"""Independently confirm the selected power contrasts and cover the search grid."""

import argparse
import csv
from decimal import Decimal
from fractions import Fraction
from itertools import product
import json
from math import log, sqrt
from pathlib import Path
import random

from conformal_batch_audit import AuditPlan, ExactAudit

from .study import Decisions, PairedResults, bit_pattern


HERE = Path(__file__).resolve().parent
FIRST_SEED = 2026120501
CONFIRMATION_REPS = 20_000
ERROR = 0.05


def localized_pairs(path: Path, design: dict) -> list[dict[str, str]]:
    widths = design["burst_widths"]
    backgrounds = [Decimal(str(value)) for value in design["global_shifts"]]
    shifts = [Decimal(str(value)) for value in design["burst_shifts"]]
    expected = set(product(widths, backgrounds, shifts))
    if len(expected) != len(widths) * len(backgrounds) * len(shifts):
        raise ValueError("the declared burst grid has duplicate cells")

    observed = {}
    with path.open(newline="", encoding="utf-8") as file:
        for row in csv.DictReader(file):
            if row["scenario"] != "additive" or row["baseline"] != "min":
                continue
            width = int(row["burst_width"])
            if width == 0:
                continue
            cell = (width, Decimal(row["global_shift"]), Decimal(row["burst_shift"]))
            if cell in observed:
                raise ValueError(f"duplicate burst grid cell {cell}")
            if cell not in expected:
                raise ValueError(f"undeclared burst grid cell {cell}")
            observed[cell] = row
    missing = expected - observed.keys()
    if missing:
        raise ValueError(f"missing burst grid cells {sorted(missing)}")
    return list(observed.values())


def confirm(contrast: dict, decisions: Decisions, seed: int) -> dict:
    plan = decisions.audit.plan
    rng = random.Random(seed)
    results = PairedResults()
    width, background, shift = (contrast[key] for key in ("burst_width", "global_shift", "burst_shift"))
    for _ in range(CONFIRMATION_REPS):
        cutoff = rng.betavariate(plan.rank, plan.n_calibration + 1 - plan.rank)
        scores = [rng.random() for _ in range(plan.batch_size)]
        start = rng.randrange(plan.batch_size - width + 1)
        region = ((1 << width) - 1) << start
        background_bits = bit_pattern(scores, cutoff - background)
        shifted_bits = bit_pattern(scores, cutoff - background - shift)
        chances, _ = decisions.by_pattern(background_bits | (region & shifted_bits))
        results.record(chances, rng.random())
    power, pairs = results.summaries({}, CONFIRMATION_REPS)
    pair = next(row for row in pairs if row["baseline"] == "min")
    return {"seed": seed, "power": {row["method"]: row["rate"] for row in power},
            **{key: pair[key] for key in ("product_only", "baseline_only", "difference",
                                         "mcse", "mc_lower", "mc_upper")}}


def results() -> dict:
    design = json.loads((HERE / "design.json").read_text(encoding="utf-8"))
    original = localized_pairs(HERE / "paired.csv", design)
    cells = len(original)
    settings = design["plan"]
    plan = AuditPlan(settings["n_calibration"], settings["rank"], settings["batch_size"],
                     tuple(settings["windows"]))
    decisions = Decisions(ExactAudit(plan), Fraction(settings["alpha"]))
    radius = sqrt(2 * log(2 * cells / ERROR) / design["replicates"])
    keys = ("largest_product_gain_vs_min", "largest_product_loss_vs_min")
    extremes = [rule(original, key=lambda row: float(row["difference"])) for rule in (max, min)]
    contrasts = []
    for i, (key, source) in enumerate(zip(keys, extremes)):
        selected = {"burst_width": int(source["burst_width"]),
                    "global_shift": float(source["global_shift"]), "burst_shift": float(source["burst_shift"])}
        estimate = float(source["difference"])
        contrasts.append({
            "selection": key,
            "shift": selected,
            "original_difference": estimate,
            "original_pointwise_interval": [float(source["mc_lower"]), float(source["mc_upper"])],
            "original_simultaneous_interval": [max(-1.0, estimate - radius), min(1.0, estimate + radius)],
            "independent_confirmation": confirm(selected, decisions, FIRST_SEED + i),
        })
    return {"search_cells": cells, "original_replicates_per_cell": design["replicates"],
            "confirmation_replicates_per_cell": CONFIRMATION_REPS, "confidence": 1 - ERROR,
            "simultaneous_radius": radius, "contrasts": contrasts}


def render(data: dict) -> str:
    rows = [
        "# Simultaneous uncertainty and independent power confirmation",
        "",
        f"The original matched-size power grid compares product and minimum fusion over "
        f"{data['search_cells']} localized-burst cells with "
        f"{data['original_replicates_per_cell']:,} paired repetitions per cell. The two cases below "
        "were selected for the largest positive and negative differences in that grid.",
        "",
        r"For a cell, each paired decision difference lies in $[-1,1]$. With $M$ cells, $N$ repetitions "
        r"per cell and error probability $\delta$, use radius $\sqrt{2\log(2M/\delta)/N}$. "
        "Hoeffding's bound and a union bound give "
        f"simultaneous {data['confidence']:.0%} coverage over the full search grid with "
        f"radius {data['simultaneous_radius'] * 100:.2f} percentage points. Shared draws across cells "
        "are compatible with this bound. The simultaneous intervals cover the two selected contrasts "
        "as well as every other cell in the search.",
        "",
        f"The independent confirmation uses {data['confirmation_replicates_per_cell']:,} fresh trials "
        "per selected cell. Product and minimum use common inputs and boundary uniforms within each "
        "confirmation trial. The confirmation seeds are recorded in the evidence. All table entries "
        "are percentage points, and the confirmation intervals are pointwise Monte Carlo intervals "
        "for the cells selected from the original data.",
        "",
        "| Selected case | Original estimate | Original simultaneous interval | Independent estimate | Independent 95% interval |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]

    def points(value: float) -> str:
        return f"{100 * value:+.2f}"

    for contrast in data["contrasts"]:
        config, new = contrast["shift"], contrast["independent_confirmation"]
        label = f"Width {config['burst_width']}, shift {config['burst_shift']:.2f}, background {config['global_shift']:.2f}"
        simultaneous = " to ".join(map(points, contrast["original_simultaneous_interval"]))
        independent = f"{points(new['mc_lower'])} to {points(new['mc_upper'])}"
        rows.append(f"| {label} | {points(contrast['original_difference'])} | {simultaneous} "
                    f"| {points(new['difference'])} | {independent} |")
    rows += [
        "",
        "The intervals quantify uncertainty from Monte Carlo sampling under the specified score laws. "
        "Prospective power depends on the event and score distributions at deployment.",
        "",
        "[Exact settings and simulation summaries](r5_power_confirmation.json) · [Original study](study.json)",
        "",
    ]
    return "\n".join(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    data = results()
    for name, payload in (("r5_power_confirmation.json", json.dumps(data, indent=2) + "\n"),
                          ("r5_power_confirmation.md", render(data))):
        path = HERE / name
        if args.check:
            if path.read_text(encoding="utf-8") != payload:
                parser.error(f"{name} has changed")
        else:
            path.write_text(payload, encoding="utf-8")
    print(f"Power confirmation: {data['search_cells']} search cells and "
          f"{data['confirmation_replicates_per_cell']:,} fresh paired trials per selected cell.")


if __name__ == "__main__":
    main()
