import csv
from pathlib import Path
import shutil
import sys

import pytest

from validation import r5_power_confirmation as confirmation


def test_read_only_confirmation_rejects_a_duplicate_replacing_a_grid_cell(tmp_path, monkeypatch):
    source = Path(confirmation.__file__).parent
    for name in ("design.json", "r5_power_confirmation.json", "r5_power_confirmation.md"):
        shutil.copyfile(source / name, tmp_path / name)

    with (source / "paired.csv").open(newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        fields, rows = reader.fieldnames, list(reader)
    eligible = [i for i, row in enumerate(rows) if row["scenario"] == "additive" and
                row["baseline"] == "min" and int(row["burst_width"]) > 0]
    minimum = min(float(rows[i]["difference"]) for i in eligible)
    maximum = max(float(rows[i]["difference"]) for i in eligible)
    first, second, *_ = (i for i in eligible if minimum < float(rows[i]["difference"]) < maximum)
    rows[first] = rows[second].copy()
    with (tmp_path / "paired.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    monkeypatch.setattr(confirmation, "HERE", tmp_path)
    monkeypatch.setattr(sys, "argv", ["r5_power_confirmation", "--check"])
    with pytest.raises(ValueError, match="duplicate burst grid cell"):
        confirmation.main()
