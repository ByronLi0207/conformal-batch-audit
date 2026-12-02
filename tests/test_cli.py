import csv
import json
from pathlib import Path

import pytest

from conformal_batch_audit.cli import main


def write_scores(path: Path, values: list[float]) -> None:
    with path.open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["score"])
        writer.writerows([value] for value in values)


def write_plan(path: Path, **changes: object) -> None:
    plan = dict(n_calibration=4, rank=3, batch_size=5, windows=[2, 4], alpha="1/20",
                tie_seed=1)
    plan.update(changes)
    path.write_text(json.dumps(plan), encoding="utf-8")


def test_plan_emits_explicit_frozen_design(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["plan", "--n-calibration", "4", "--rank", "3", "--batch-size", "5",
                 "--windows", "2,4", "--alpha", ".05", "--tie-seed", "1"]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "n_calibration": 4, "rank": 3, "batch_size": 5, "windows": [2, 4],
        "alpha": "1/20", "tie_seed": 1,
    }


def test_audit_scores_uses_plan_and_stable_exact_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    plan, cal, batch = [tmp_path / name for name in ("plan.json", "cal.csv", "audit.csv")]
    write_plan(plan)
    write_scores(cal, [3, 1, 2, 4])
    write_scores(batch, [0, 5, 6, 2, 1.5])
    args = ["audit", "--plan", str(plan), "--calibration", str(cal), "--batch", str(batch),
            "--json"]
    assert main(args) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["threshold"] == 3
    assert report["miss_positions"] == [2, 3]
    assert report["strongest_window"] == [2, 3, 2]
    assert set(report["p_values"]) == {"count", "scan", "product", "min", "iid"}
    assert report["p_values"]["scan"]["exact"] == "2/5"
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out) == report


@pytest.mark.parametrize(
    "csv_text,reason",
    [
        ("other\n1\n2\n3\n4\n5\n", "score"),
        ("score\nNaN\n2\n3\n4\n5\n", "finite"),
        ("score\n1\n2\n3\n4\n", "batch size"),
        ("score\n1,2\n2\n3\n4\n5\n", "row 2"),
    ],
)
def test_invalid_csv_or_frozen_size_fails_cleanly(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], csv_text: str, reason: str,
) -> None:
    plan, cal, batch = [tmp_path / name for name in ("plan.json", "cal.csv", "audit.csv")]
    write_plan(plan)
    write_scores(cal, [1, 2, 3, 4])
    batch.write_text(csv_text, encoding="utf-8")
    with pytest.raises(SystemExit) as error:
        main(["audit", "--plan", str(plan), "--calibration", str(cal), "--batch", str(batch)])
    assert error.value.code == 2
    assert reason in capsys.readouterr().err


def test_invalid_alpha_is_reported(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as error:
        main(["plan", "--n-calibration", "4", "--rank", "3", "--batch-size", "5",
              "--windows", "2,4", "--alpha", "1"])
    assert error.value.code == 2
    assert "alpha" in capsys.readouterr().err
