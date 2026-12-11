import csv
from fractions import Fraction
import json
import os
from pathlib import Path

import pytest

from conformal_batch_audit.cli import main


def test_interval_check_and_audit_print_direction_and_next_step(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    calibration, batch, plan = (tmp_path / name for name in ("cal.csv", "batch.csv", "plan.json"))
    calibration.write_text("y,lower,upper\n5,0,10\n2,0,10\n0,0,10\n-1,0,10\n", encoding="utf-8")
    # The cutoff is -2. Row 3 falls outside both shrunken bounds and the seed makes row 4 a miss.
    batch.write_text("y,lower,upper\n0,0,10\n9,0,10\n1,0,2\n2,0,10\n" + "5,0,10\n" * 5, encoding="utf-8")
    files = ["--calibration", str(calibration), "--batch", str(batch)]
    design = ["--intervals", "--coverage", "0.4", "--windows", "2", "--tie-seed", "0x1"]
    expected = ("Misses by direction: 1 below, 1 above, 1 outside both bounds, 1 at the cutoff. "
                "Next: Check forecasts and actuals in the strongest window.")

    assert main(["check", *files, *design]) == 0
    assert expected in capsys.readouterr().out.splitlines()

    assert main(["plan", "--n-calibration", "4", "--batch-size", "9", *design, *files]) == 0
    plan.write_text(capsys.readouterr().out, encoding="utf-8")
    assert main(["audit", "--plan", str(plan), *files]) == 0
    assert expected in capsys.readouterr().out.splitlines()


def test_interval_export_preserves_records_and_matches_exact_containment(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    calibration, batch, output, plan = (
        tmp_path / name for name in ("cal.csv", "batch.csv", "misses.csv", "plan.json")
    )
    calibration.write_text(
        ' Y ,LoWeR,UPPER\r\n  "1,008",1006,1013\r\n1018.2,1017,1020\r\n'
        '1026,1022,1025\r\n1030,1033,1037\r\n', encoding="utf-8-sig",
    )
    fields = [" Y ", "LoWeR", "UPPER", " TimeStamp ", "time", "ID", "Order Id", "note"]
    originals = [
        ["1,051", "1050", "1060", "2026-03-04T08:00:00Z", "08:00", "001", "S-104", "first\r\nshift"],
        ["1,061", "1055", "1060", "2026-03-04T09:00:00Z", "09:00", "002", "S-105", "review, damaged"],
        ["1082", "1080", "1090", "2026-03-04T10:00:00Z", "10:00", "003", "S-106", ""],
        ["1100.8", "1098", "1102", "2026-03-04T11:00:00Z", "11:00", "004", "S-107", "  endpoint"],
    ]
    with batch.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerows([[], fields, originals[0]])
        file.write(" \r\n")
        writer.writerows(originals[1:])

    files = ["--calibration", str(calibration), "--batch", str(batch)]
    design = ["--intervals", "--coverage", "0.4", "--windows", "2", "--closed"]
    export = ["--misses-output", str(output)]
    assert main(["check", *files, *design]) == 0
    default_summary = capsys.readouterr().out
    assert main(["check", *files, *design, *export]) == 0
    summary = capsys.readouterr().out
    assert summary == default_summary
    assert summary.startswith("No alert:")
    assert "Strongest window: rows 1–2, 2 misses (timestamp: 2026-03-04T08:00:00Z to 2026-03-04T09:00:00Z)." in summary

    with output.open(encoding="utf-8", newline="") as file:
        header, *records = csv.reader(file)
    assert header == fields + ["row_number", "missed", "calibrated_lower", "calibrated_upper", "actual_y"]
    assert [row[:len(fields)] for row in records] == originals

    # Exhaustively try tenths of a unit and use closed containment on the
    # calibration rows to find the first expansion covering the required two.
    calibration_rows = [(1008, 1006, 1013), (Fraction("1018.2"), 1017, 1020),
                        (1026, 1022, 1025), (1030, 1033, 1037)]
    expansion = next(q for q in (Fraction(tenth, 10) for tenth in range(-50, 51))
                     if sum(lo - q <= y <= hi + q for y, lo, hi in calibration_rows) >= 2)
    assert expansion == Fraction("-1.2")
    expected = []
    for index, row in enumerate(originals, 1):
        y, lo, hi = (Fraction(cell.replace(",", "")) for cell in row[:3])
        lower, upper = lo - expansion, hi + expansion
        expected.append((index, y < lower or y > upper, lower, upper, y))
    actual = [(int(index), miss == "true", Fraction(lo), Fraction(hi), Fraction(y))
              for index, miss, lo, hi, y in (row[len(fields):] for row in records)]
    assert [row[len(fields) + 1] for row in records] == ["true", "true", "false", "false"]
    assert actual == expected
    assert actual[0] == (1, True, Fraction("1051.2"), Fraction("1058.8"), Fraction(1051))

    assert main(["plan", "--n-calibration", "4", "--batch-size", "4", *design, *files]) == 0
    plan.write_text(capsys.readouterr().out, encoding="utf-8")
    checked = output.read_bytes()
    assert main(["audit", "--plan", str(plan), *files, *export,
                 "--overwrite-misses-output", "--id-column", " order ID "]) == 0
    assert "Strongest window: rows 1–2, 2 misses (Order Id: S-104 to S-105)." in capsys.readouterr().out
    assert output.read_bytes() == checked


def test_randomized_export_uses_same_misses_as_json_at_cutoff(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    calibration, batch, output = (tmp_path / name for name in ("cal.csv", "batch.csv", "misses.csv"))
    calibration.write_text("y,lower,upper\n" + "10,0,10\n" * 9, encoding="utf-8")
    batch.write_text("y,lower,upper,id\n" + "".join(f"10,0,10,L{n:02d}\n" for n in range(1, 13)),
                     encoding="utf-8")
    argv = ["check", "--intervals", "--coverage", "0.9", "--windows", "3,4", "--tie-seed", "0x14",
            "--calibration", str(calibration), "--batch", str(batch), "--json"]
    assert main(argv) == 0
    original_report = json.loads(capsys.readouterr().out)
    assert main([*argv, "--misses-output", str(output)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report == original_report
    with output.open(encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)
        records = list(reader)
        assert reader.fieldnames == ["y", "lower", "upper", "id", "row_number", "missed",
                                     "calibrated_lower", "calibrated_upper"]
    assert [int(row["row_number"]) for row in records if row["missed"] == "true"] == report["miss_positions"] == [12]
    assert [(Fraction(row["calibrated_upper"]), Fraction(row["y"])) for row in records] == [(10, 10)] * 12


@pytest.mark.parametrize("tie_flags", [(), ("--closed",)], ids=["randomized", "closed"])
def test_interval_report_and_export_keep_precision_near_the_cutoff(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], tie_flags: tuple[str, ...],
) -> None:
    calibration, batch, output = (tmp_path / name for name in ("cal.csv", "batch.csv", "misses.csv"))
    calibration.write_text("y,lower,upper\n1.00000000000000000000000000001,0,0.7\n"
                           "0.5,0,1\n2,0,1\n3,0,1\n", encoding="utf-8")
    batch.write_text("y,lower,upper\n1,0,0.7\n-0.30000000000000000000000000002,0,1\n"
                     "1,0,1\n1.30000000000000000000000000002,0,1\n", encoding="utf-8")
    command = ["check", "--intervals", "--coverage", "0.4", "--windows", "2",
               "--calibration", str(calibration), "--batch", str(batch),
               "--json", "--misses-output", str(output), *tie_flags]
    assert main(command) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["threshold"] == "0.30000000000000000000000000001"
    assert report["miss_positions"] == [2, 4]
    assert report["tie_seed_used"] is None
    with output.open(encoding="utf-8", newline="") as file:
        records = list(csv.DictReader(file))
    expected = Fraction("1.00000000000000000000000000001")
    assert Fraction(records[0]["calibrated_upper"]) == expected
    assert Fraction(records[1]["calibrated_lower"]) == Fraction("0.7") - expected
    assert [row["missed"] for row in records] == ["false", "true", "false", "true"]


def test_score_export_without_id_preserves_alert_summary_and_exit_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    calibration, batch, output = (tmp_path / name for name in ("cal.csv", "batch.csv", "misses.csv"))
    calibration.write_text("score\n1\n2\n3\n4\n", encoding="utf-8")
    batch.write_text('score," ROW_NUMBER ",missed\n11,001,N\n12,002,N\n13,003,S\n14,004,S\n',
                     encoding="utf-8")
    args = ["check", "--coverage", "0.8", "--windows", "2", "--closed",
            "--calibration", str(calibration), "--batch", str(batch)]
    assert main(args) == 1
    summary = capsys.readouterr().out
    assert main([*args, "--misses-output", str(output)]) == 1
    assert capsys.readouterr().out == summary
    with output.open(encoding="utf-8", newline="") as file:
        assert list(csv.reader(file)) == [
            ["score", " ROW_NUMBER ", "missed", "row_number_2", "missed_2"],
            ["11", "001", "N", "1", "true"], ["12", "002", "N", "2", "true"],
            ["13", "003", "S", "3", "true"], ["14", "004", "S", "4", "true"],
        ]


@pytest.mark.parametrize(
    "batch_csv,extra,location,fix",
    [
        ("score,id\r\n\r\n,002\r\n", [], "line 3, column 'score'", "enter a finite decimal"),
        ("score,id\r\n\r\nNaN,002\r\n", [], "line 3, column 'score'", "expected a finite decimal"),
        ("\nscore,id\n1,001\n", ["--id-column", "external"], "line 2, column 'external'", "header"),
        ("score,ID, Id\n1,001,A\n", ["--id-column", "id"], "line 1, column 'id'", "rename"),
        ('score,id\r\n\r\n1," "\r\n', ["--id-column", "id"], "line 3, column 'id'", "enter"),
    ],
)
def test_export_errors_locate_input_problem_before_creating_csv(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
    batch_csv: str, extra: list[str], location: str, fix: str,
) -> None:
    calibration, batch, output = (tmp_path / name for name in ("cal.csv", "batch.csv", "misses.csv"))
    calibration.write_text("score\n1\n2\n3\n4\n", encoding="utf-8")
    batch.write_text(batch_csv, encoding="utf-8-sig")
    with pytest.raises(SystemExit) as error:
        main(["check", "--coverage", "0.6", "--calibration", str(calibration),
              "--batch", str(batch), "--misses-output", str(output), *extra])
    captured = capsys.readouterr()
    assert error.value.code == 2
    assert captured.out == ""
    assert f"{batch}: {location}" in captured.err
    assert fix in captured.err
    assert not output.exists()


@pytest.mark.parametrize("alias", ["direct", "symlink", "samefile"])
def test_misses_output_cannot_replace_batch_input(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], alias: str,
) -> None:
    calibration, batch = (tmp_path / name for name in ("cal.csv", "batch.csv"))
    calibration.write_text("score\n1\n2\n3\n4\n", encoding="utf-8")
    original = b"score,id\r\n1,A\r\n2,B\r\n"
    batch.write_bytes(original)
    output = batch
    if alias == "symlink":
        output = tmp_path / "export.csv"
        output.symlink_to(batch)
    if alias == "samefile":
        output = tmp_path / "BATCH.csv"
        if not output.exists():
            os.link(batch, output)

    with pytest.raises(SystemExit) as error:
        main(["check", "--coverage", "0.6", "--calibration", str(calibration),
              "--batch", str(batch), "--misses-output", str(output), "--overwrite-misses-output"])
    captured = capsys.readouterr()
    assert error.value.code == 2
    assert captured.out == ""
    assert "misses output matches an input file; choose a different output file" in captured.err
    assert batch.read_bytes() == output.read_bytes() == original


def test_existing_misses_output_requires_explicit_overwrite(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    calibration, batch, output = (tmp_path / name for name in ("cal.csv", "batch.csv", "misses.csv"))
    calibration.write_text("score\n1\n2\n3\n4\n", encoding="utf-8")
    batch.write_text("score\n1\n2\n", encoding="utf-8")
    output.write_text("previous review approved\n", encoding="utf-8")
    output.chmod(0o644)
    command = ["check", "--closed", "--coverage", "0.6", "--calibration", str(calibration),
               "--batch", str(batch), "--misses-output", str(output)]

    with pytest.raises(SystemExit) as error:
        main(command)
    captured = capsys.readouterr()
    assert error.value.code == 2
    assert captured.out == ""
    assert str(output) in captured.err
    assert "--overwrite-misses-output" in captured.err
    assert output.read_text(encoding="utf-8") == "previous review approved\n"
    assert output.stat().st_mode & 0o777 == 0o644

    assert main([*command, "--overwrite-misses-output"]) == 0
    assert output.read_text(encoding="utf-8").splitlines() == [
        "score,row_number,missed", "1,1,false", "2,2,false",
    ]
    assert output.stat().st_mode & 0o777 == 0o644
