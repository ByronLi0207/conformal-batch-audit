import csv
from fractions import Fraction
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path

import pytest

from conformal_batch_audit.cli import main


def interval_command(calibration: Path, batch: Path) -> list[str]:
    return ["check", "--intervals", "--calibration", str(calibration), "--batch", str(batch),
            "--coverage", "0.4", "--windows", "2", "--json"]


def test_interval_text_reports_adjustment_with_and_without_details(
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
    detailed = capsys.readouterr().out.splitlines()
    assert "Cutoff score: 4.0." in detailed
    assert detailed.count(adjustment) == 1


@pytest.mark.parametrize("command", ["check", "plan"])
def test_interval_commands_list_all_missing_columns_and_how_to_select_them(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], command: str,
) -> None:
    calibration, batch = tmp_path / "cal.csv", tmp_path / "batch.csv"
    calibration.write_text("y,lower,upper\n12,10,10\n14,10,10\n", encoding="utf-8")
    batch.write_text("\nactual,lower_90,upper_90\n13,10,10\n", encoding="utf-8-sig")

    args = [command, "--intervals", "--coverage", "0.6", "--calibration", str(calibration), "--batch", str(batch)]
    if command == "plan":
        args += ["--n-calibration", "2", "--batch-size", "1"]
    with pytest.raises(SystemExit) as error:
        main(args)
    captured = capsys.readouterr()
    assert error.value.code == 2 and captured.out == ""
    assert f"{batch}: line 2, columns 'y', 'lower', 'upper': missing required columns" in captured.err
    assert "rename or add" in captured.err.lower()
    assert all(flag in captured.err for flag in ("--actual-column", "--lower-column", "--upper-column"))
    if command == "plan":
        assert "plan --intervals" in captured.err


@pytest.mark.parametrize("command", ["check", "audit", "bound audit"])
def test_interval_evaluators_use_selected_columns_for_scoring_and_export(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], command: str,
) -> None:
    calibration, batch, plan, output = (tmp_path / name for name in ("cal.csv", "batch.csv", "plan.json", "misses.csv"))
    header = "UPPER_90, Actual ,lower_90"
    calibration_rows = ["1010,1012,1010", "1010,1014,1010"]
    batch_row = '1010,"1,015",1010'
    if command == "bound audit":
        header += ",y,lower,upper"
        calibration_rows = [f"{row},0,0,0" for row in calibration_rows]
        batch_row += ",0,0,0"
    calibration.write_text("\n".join([header, *calibration_rows, ""]), encoding="utf-8-sig")
    batch.write_text(f"{header}\n{batch_row}\n", encoding="utf-8-sig")
    files = ["--calibration", str(calibration), "--batch", str(batch)]
    design = ["--intervals", "--closed", "--coverage", "0.6"]
    if command == "check":
        evaluate = ["check", *design]
    else:
        bound_inputs = files if command == "bound audit" else []
        assert main(["plan", *design, "--n-calibration", "2", "--batch-size", "1", *bound_inputs]) == 0
        plan.write_text(capsys.readouterr().out, encoding="utf-8")
        evaluate = ["audit", "--plan", str(plan)]

    assert main([*evaluate, *files, "--actual-column", " ACTUAL ", "--lower-column", "Lower_90",
                 "--upper-column", "upper_90", "--misses-output", str(output), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["threshold"] == 4
    assert report["miss_positions"] == [1]
    with output.open(encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)
        row, = reader
    assert row["missed"] == "true"
    assert Fraction(row["actual_y"]) == 1015
    assert Fraction(row["calibrated_lower"]) == 1006
    assert Fraction(row["calibrated_upper"]) == 1014


@pytest.mark.parametrize("bind_files", [True, False], ids=["bound", "design-only"])
def test_interval_plan_saves_custom_headers_for_audit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], bind_files: bool,
) -> None:
    calibration, batch, plan_path = (tmp_path / name for name in ("cal.csv", "batch.csv", "plan.json"))
    calibration.write_text("load,Lo,hi\n12,10,10\n14,10,10\n", encoding="utf-8-sig")
    batch.write_text("hi,load,Lo\n10,15,10\n", encoding="utf-8-sig")
    files = ["--calibration", str(calibration), "--batch", str(batch)]
    design = ["--intervals", "--closed", "--coverage", "0.6"]
    columns = ["--actual-column", " LOAD ", "--lower-column", "Lo", "--upper-column", "hi"]
    binding = files if bind_files else []

    assert main(["plan", *design, "--n-calibration", "2", "--batch-size", "1", *columns, *binding]) == 0
    payload = capsys.readouterr().out
    plan = json.loads(payload)
    assert plan["interval_columns"] == {"actual": "load", "lower": "lo", "upper": "hi"}
    if bind_files:
        assert plan["input_sha256"] == {
            "calibration": sha256(calibration.read_bytes()).hexdigest(),
            "batch": sha256(batch.read_bytes()).hexdigest(),
        }
    else:
        assert "input_sha256" not in plan
    plan_path.write_text(payload, encoding="utf-8")

    audit = ["audit", "--plan", str(plan_path), *files, "--json"]
    if bind_files:
        audit += ["--plan-sha256", sha256(plan_path.read_bytes()).hexdigest()]
    assert main(audit) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["plan"] == plan
    assert report["threshold"] == 4
    assert report["miss_positions"] == [1]
    assert main([*audit, "--lower-column", " LO "]) == 0
    assert json.loads(capsys.readouterr().out) == report


def test_interval_audit_rejects_conflicting_saved_header_selection(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    calibration, batch, plan_path = (tmp_path / name for name in ("cal.csv", "batch.csv", "plan.json"))
    calibration.write_text("load,lo,hi,y\n12,10,10,0\n14,10,10,0\n", encoding="utf-8-sig")
    batch.write_text("load,lo,hi,y\n15,10,10,0\n", encoding="utf-8-sig")
    files = ["--calibration", str(calibration), "--batch", str(batch)]
    assert main(["plan", "--intervals", "--closed", "--coverage", "0.6",
                 "--n-calibration", "2", "--batch-size", "1"]) == 0
    plan = json.loads(capsys.readouterr().out)
    plan["interval_columns"] = {"actual": "load", "lower": "lo", "upper": "hi"}
    plan_path.write_text(json.dumps(plan), encoding="utf-8")

    with pytest.raises(SystemExit) as error:
        main(["audit", "--plan", str(plan_path), *files, "--actual-column", "y", "--json"])
    result = capsys.readouterr()
    assert error.value.code == 2 and not result.out
    assert f"{plan_path}: interval_columns" in result.err
    assert "--actual-column 'y'" in result.err and "use 'load'" in result.err


@pytest.mark.parametrize(
    "input_format,columns,fix",
    [
        ("intervals", {"actual": "load", "lower": "lo"}, "nonempty CSV header names"),
        ("intervals", {"actual": " ", "lower": "lo", "upper": "hi"}, "nonempty CSV header names"),
        ("intervals", {"actual": 1, "lower": "lo", "upper": "hi"}, "nonempty CSV header names"),
        ("score", {"actual": "load", "lower": "lo", "upper": "hi"}, "plan --intervals"),
    ],
)
def test_invalid_saved_interval_columns_name_plan_and_how_to_fix(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], input_format: str, columns: dict, fix: str,
) -> None:
    calibration, batch, plan_path = (tmp_path / name for name in ("cal.csv", "batch.csv", "plan.json"))
    for path in (calibration, batch):
        path.write_text("score\n1\n", encoding="utf-8-sig")
    plan = {"n_calibration": 1, "rank": 1, "batch_size": 1, "windows": [1], "alpha": "0.05",
            "analysis_mode": "closed", "alarm_rule": "product", "input_format": input_format,
            "interval_columns": columns}
    plan_path.write_text(json.dumps(plan), encoding="utf-8")

    with pytest.raises(SystemExit) as error:
        main(["audit", "--plan", str(plan_path), "--calibration", str(calibration), "--batch", str(batch)])
    result = capsys.readouterr()
    assert error.value.code == 2 and not result.out
    assert f"{plan_path}: interval_columns" in result.err
    assert fix in result.err


@pytest.mark.parametrize("command", ["check", "audit", "plan"])
def test_score_commands_reject_interval_column_options(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], command: str,
) -> None:
    calibration, batch, plan = (tmp_path / name for name in ("cal.csv", "batch.csv", "plan.json"))
    calibration.write_text("score\n2\n4\n", encoding="utf-8")
    batch.write_text("score\n3\n", encoding="utf-8")
    if command == "check":
        evaluate = ["check", "--coverage", "0.6"]
        action = "check --intervals"
    elif command == "audit":
        assert main(["plan", "--n-calibration", "2", "--batch-size", "1", "--coverage", "0.6"]) == 0
        plan.write_text(capsys.readouterr().out, encoding="utf-8")
        evaluate = ["audit", "--plan", str(plan)]
        action = "plan --intervals"
    else:
        evaluate = ["plan", "--n-calibration", "2", "--batch-size", "1", "--coverage", "0.6"]
        action = "plan --intervals"

    with pytest.raises(SystemExit) as error:
        main([*evaluate, "--calibration", str(calibration), "--batch", str(batch), "--actual-column", "y"])
    captured = capsys.readouterr()
    assert error.value.code == 2 and captured.out == ""
    assert "--actual-column" in captured.err and action in captured.err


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
