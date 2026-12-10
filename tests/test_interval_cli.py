import csv
from fractions import Fraction
from itertools import combinations
import json
from pathlib import Path

import pytest

from conformal_batch_audit.cli import main


def interval_command(calibration: Path, batch: Path) -> list[str]:
    return ["check", "--intervals", "--calibration", str(calibration), "--batch", str(batch),
            "--coverage", "0.4", "--windows", "2", "--json"]


def test_interval_text_reports_adjustment_without_details(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    calibration, batch = tmp_path / "cal.csv", tmp_path / "batch.csv"
    calibration.write_text("y,lower,upper\n12,10,10\n14,10,10\n", encoding="utf-8")
    batch.write_text("y,lower,upper\n13,10,10\n", encoding="utf-8")

    command = ["check", "--intervals", "--closed", "--coverage", "0.6",
               "--calibration", str(calibration), "--batch", str(batch)]
    adjustment = "Interval adjustment: 4.0 per side (subtract from lower, add to upper)."
    assert main(command) == 0
    assert adjustment in capsys.readouterr().out.splitlines()

    assert main([*command, "--details"]) == 0
    detailed = capsys.readouterr().out
    assert "Cutoff score: 4.0." in detailed.splitlines()
    assert adjustment not in detailed


def test_interval_audit_matches_containment_and_rank_enumeration(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    calibration = [(1010, 1007, 1014), (1020, 1019, 1024),
                   (1032, 1030, 1031), (1038, 1041, 1043)]
    batch = [(1049, 1050, 1060), (1061, 1055, 1060), (1082, 1080, 1090), (1100, 1098, 1102)]
    cal_path, batch_path = tmp_path / "cal.csv", tmp_path / "batch.csv"
    for path, rows in ((cal_path, calibration), (batch_path, batch)):
        with path.open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.writer(file)
            writer.writerow([])
            writer.writerow([" Upper ", "timestamp", " Y", "loWER"])
            for hour, (y, lower, upper) in enumerate(rows):
                if hour == 1:
                    writer.writerow(["  "])
                writer.writerow([f"{upper:,}", hour, f"{y:,}", f"{lower:,}"])

    assert main(interval_command(cal_path, batch_path)) == 0
    report = json.loads(capsys.readouterr().out)

    # Find the first whole-unit expansion covering the second calibration point.
    def covered(row: tuple[int, int, int], expansion: int) -> bool:
        y, lower, upper = row
        return lower - expansion <= y <= upper + expansion

    cutoff = next(k for k in range(-10, 11) if sum(covered(row, k) for row in calibration) >= 2)
    misses = tuple(i for i, row in enumerate(batch, 1) if not covered(row, cutoff))
    assert report["threshold"] == cutoff == -1
    assert report["miss_positions"] == list(misses) == [1, 2]
    assert report["strongest_window"] == [1, 2, 2]
    assert report["coverage"] == 0.5

    # Enumerate pooled calibration positions, then fixed-count batch orderings.
    ranks = list(combinations(range(1, 9), 4))
    count_tail = Fraction(sum(8 - cal_ranks[1] - 2 >= len(misses) for cal_ranks in ranks), len(ranks))
    layouts = list(combinations(range(1, 5), len(misses)))
    scan_tail = Fraction(sum(second == first + 1 for first, second in layouts), len(layouts))
    assert Fraction(report["p_values"]["count"]["exact"]) == count_tail
    assert Fraction(report["p_values"]["scan"]["exact"]) == scan_tail


def test_interval_scores_keep_decimal_differences_near_the_cutoff(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    cal_path, batch_path = tmp_path / "cal.csv", tmp_path / "batch.csv"
    cal_path.write_text("y,lower,upper\n1.00000000000000000000000000001,0,0.7\n"
                        "0.5,0,1\n2,0,1\n3,0,1\n", encoding="utf-8")
    batch_path.write_text("y,lower,upper\n1,0,0.7\n-0.30000000000000000000000000002,0,1\n"
                          "1,0,1\n1.30000000000000000000000000002,0,1\n", encoding="utf-8")

    assert main(interval_command(cal_path, batch_path)) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["threshold"] == "0.30000000000000000000000000001"
    assert report["miss_positions"] == [2, 4]
    assert report["tie_seed_used"] is None


@pytest.mark.parametrize(
    "tie_options,tie_mode,misses",
    [("--closed", "closed", []), ("--tie-seed 0x14", "replay", [12])],
)
def test_interval_check_and_planned_audit_agree_at_the_cutoff(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
    tie_options: str, tie_mode: str, misses: list[int],
) -> None:
    calibration, batch = tmp_path / "cal.csv", tmp_path / "batch.csv"
    for path, rows in ((calibration, 9), (batch, 12)):
        path.write_text("y,lower,upper\n" + "10,0,10\n" * rows, encoding="utf-8")
    design = ["--coverage", "0.9", "--windows", "3,4", *tie_options.split()]
    files = ["--calibration", str(calibration), "--batch", str(batch), "--json"]

    assert main(["plan", "--intervals", "--n-calibration", "9", "--batch-size", "12", *design]) == 0
    payload = capsys.readouterr().out
    plan = json.loads(payload)
    assert plan["rank"] == 9
    assert plan["coverage"] == "0.9"
    assert plan["windows"] == [3, 4]
    assert plan["input_format"] == "intervals"
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(payload, encoding="utf-8")

    assert main(["audit", "--plan", str(plan_path), *files]) == 0
    planned = json.loads(capsys.readouterr().out)
    assert main(["check", "--intervals", *design, *files]) == 0
    checked = json.loads(capsys.readouterr().out)
    for report in (planned, checked):
        assert report["threshold"] == 0
        assert report["miss_positions"] == misses
        assert report["tie_mode"] == tie_mode
        assert report["alert"] is False
        assert report["exact_alarm_size"] is None
    assert planned["p_values"] == checked["p_values"]


def test_interval_plan_binding_matches_bytes_and_alert_exits_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    calibration, batch = tmp_path / "cal.csv", tmp_path / "batch.csv"
    calibration.write_text("y,lower,upper\n" + "10,0,10\n" * 9, encoding="utf-8")
    batch.write_text("y,lower,upper\n" + "11,0,10\n" * 12, encoding="utf-8")
    design = ["--intervals", "--closed", "--coverage", "0.9", "--windows", "3,4"]
    files = ["--calibration", str(calibration), "--batch", str(batch)]
    assert main(["plan", "--n-calibration", "9", "--batch-size", "12", *design, *files]) == 0
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(capsys.readouterr().out, encoding="utf-8")
    audit = ["audit", "--plan", str(plan_path), *files, "--json"]

    assert main(audit) == 1
    planned = json.loads(capsys.readouterr().out)
    assert planned["miss_count"] == 12
    assert planned["alert"] is True
    assert main(["check", *design, *files]) == 1
    assert "ALERT" in capsys.readouterr().out

    # The added newline leaves the interval values unchanged but changes the file bytes.
    with batch.open("a", encoding="utf-8") as file:
        file.write("\n")
    with pytest.raises(SystemExit) as error:
        main(audit)
    output = capsys.readouterr()
    assert error.value.code == 2
    assert output.out == ""
    assert f"{batch}: SHA-256 does not match the frozen plan" in output.err


@pytest.mark.parametrize(
    "csv_text,location,message",
    [
        ("\nY,Lower\n3,1\n", "line 2, column 'upper'", "missing required column"),
        ("y,lower,Upper,upper\n", "line 1, column 'upper'", "duplicate header"),
        ("y,lower,upper\n\n2,1\n", "line 3, column 'upper'", "missing field"),
        ('y,lower,upper\n""\n2,1,3\n3,1,4\n', "line 2, column 'lower'", "missing field"),
        ("y,lower,upper\n1,200,1,3\n", "line 2, column 4", "quote values with commas"),
        ('y,lower,upper\n"12,34",1,3\n', "line 2, column 'y'", "'.' as the decimal point"),
        ("y,lower,upper\n2,NaN,3\n", "line 2, column 'lower'", "finite decimal"),
        ("y,lower,upper\n2,3,1\n", "line 2, column 'upper'", "greater than or equal to lower"),
        ("y,lower,upper\n2,1,\n", "line 2, column 'upper'", "finite decimal"),
        ("y,lower,upper\n1,0,1e10000000\n", "line 2, column 'upper'", "exact decimal range"),
    ],
)
def test_interval_input_errors_identify_file_line_and_column(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], csv_text: str, location: str, message: str,
) -> None:
    cal_path, batch_path = tmp_path / "cal.csv", tmp_path / "batch.csv"
    cal_path.write_text("y,lower,upper\n1,0,3\n2,0,4\n3,0,5\n4,0,6\n", encoding="utf-8")
    batch_path.write_text(csv_text, encoding="utf-8")

    with pytest.raises(SystemExit) as error:
        main(interval_command(cal_path, batch_path))
    output = capsys.readouterr()
    assert error.value.code == 2
    assert output.out == ""
    assert f"{batch_path}: {location}" in output.err
    assert message in output.err


@pytest.mark.parametrize(
    "options,calibration_csv,batch_csv,columns",
    [
        (["--intervals"], "y,lower,upper\n" + "2,0,0\n" * 3,
         "id,id,y,lower,upper\n001,999,10,0,0\n", "columns 1 and 2"),
        ([], "score\n1\n2\n3\n", 'score,ID," id "\n10,001,999\n', "columns 2 and 3"),
    ],
)
def test_check_rejects_duplicate_normalized_headers_before_export(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], options: list[str],
    calibration_csv: str, batch_csv: str, columns: str,
) -> None:
    calibration, batch, output = (tmp_path / name for name in ("dup-cal.csv", "dup.csv", "dup-out.csv"))
    calibration.write_text(calibration_csv, encoding="utf-8")
    batch.write_text(batch_csv, encoding="utf-8")

    with pytest.raises(SystemExit) as error:
        main(["check", *options, "--closed", "--calibration", str(calibration), "--batch", str(batch),
              "--coverage", "0.5", "--windows", "1", "--misses-output", str(output)])
    captured = capsys.readouterr()
    assert error.value.code == 2
    assert captured.out == ""
    assert f"{batch}: line 1, column 'id'" in captured.err
    assert columns in captured.err
    assert "rename" in captured.err
    assert not output.exists()
