import csv
from fractions import Fraction
import json
import os
from pathlib import Path

import pytest

from conformal_batch_audit.cli import main


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


@pytest.fixture
def day_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> tuple[Path, Path, Path, Path]:
    plan = tmp_path / "plan.json"
    assert main(["plan", "--intervals", "--closed", "--coverage", "0.9", "--n-calibration", "168",
                 "--batch-size", "24", "--windows", "4,7"]) == 0
    plan.write_text(capsys.readouterr().out, encoding="utf-8")
    calibration, batch = (EXAMPLES / f"isne-{name}.csv" for name in ("calibration", "batch"))
    command = ["audit", "--plan", str(plan), "--calibration", str(calibration), "--json"]

    report, detail = tmp_path / "day.json", tmp_path / "flags #1.csv"
    assert main([*command, "--batch", str(batch), "--misses-output", str(detail)]) == 1
    report.write_text(capsys.readouterr().out, encoding="utf-8")

    covered_batch = tmp_path / "covered.csv"
    with batch.open(encoding="utf-8", newline="") as source:
        raw = csv.DictReader(source)
        rows = [dict(row, timestamp=row["timestamp"].replace("-16T", "-17T"), y=row["lower"]) for row in raw]
    with covered_batch.open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=["timestamp", "y", "lower", "upper"])
        writer.writeheader()
        writer.writerows(rows)
    covered_report, covered_detail = tmp_path / "covered.json", tmp_path / "covered-detail.csv"
    assert main([*command, "--batch", str(covered_batch), "--id-column", "timestamp",
                 "--misses-output", str(covered_detail)]) == 0
    covered_report.write_text(capsys.readouterr().out, encoding="utf-8")
    return report, detail, covered_report, covered_detail


def test_summarize_audits_csv(tmp_path: Path, capsys: pytest.CaptureFixture[str],
                              day_files: tuple[Path, Path, Path, Path]) -> None:
    report, detail, covered_report, covered_detail = day_files
    output = tmp_path / "daily.csv"
    assert main(["summarize-audits", "--day", "1/17/2024", str(covered_report), str(covered_detail),
                 "--day", "2024-01-16", str(report), str(detail), "--output", str(output)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "Summarized 2 days of audited coverage (1 alert)."
    assert Path(lines[-1].removeprefix("Wrote ").removesuffix(".")) == output

    # Forecasts are points. Sort absolute calibration errors independently,
    # then count containment in the symmetric band after the rank-153 expansion.
    with (EXAMPLES / "isne-calibration.csv").open(encoding="utf-8", newline="") as file:
        adjustment = sorted(abs(int(row["y"]) - int(row["lower"])) for row in csv.DictReader(file))[152]
    with (EXAMPLES / "isne-batch.csv").open(encoding="utf-8", newline="") as file:
        covered = sum(abs(int(row["y"]) - int(row["lower"])) <= adjustment for row in csv.DictReader(file))
    assert (adjustment, covered) == (769, 17)

    with output.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        rows = list(reader)
        assert reader.fieldnames == ["Batch date", "Rows", "Audited coverage (%)", "Strongest window start (UTC)",
                                     "Strongest window end (UTC)", "Detail file", "Target coverage (%)",
                                     "Cutoff rank", "Windows (rows)", "Audit decision"]
    first, second = rows
    assert first["Batch date"] == "2024-01-17"
    assert first["Audit decision"] == "No alert"
    assert float(first["Audited coverage (%)"]) == 100
    assert first["Strongest window start (UTC)"] == first["Strongest window end (UTC)"] == ""
    assert second["Batch date"] == "2024-01-16"
    assert second["Audit decision"] == "Alert"
    assert int(second["Rows"]) == 24
    assert float(second["Audited coverage (%)"]) == pytest.approx(100 * float(Fraction(covered, 24)), abs=0.01)
    assert second["Strongest window start (UTC)"] == "2024-01-16T06:00:00Z"
    assert second["Strongest window end (UTC)"] == "2024-01-16T09:00:00Z"
    assert second["Detail file"] == "flags #1.csv"
    assert float(second["Target coverage (%)"]) == 90
    assert int(second["Cutoff rank"]) == 153
    assert second["Windows (rows)"] == "4, 7"


@pytest.mark.parametrize("legacy_detail", [False, True], ids=["compact", "legacy"])
def test_summarize_audits_markdown_links_to_detail(tmp_path: Path, capsys: pytest.CaptureFixture[str],
                                                    day_files: tuple[Path, Path, Path, Path], legacy_detail: bool) -> None:
    report, detail, covered_report, covered_detail = day_files
    if legacy_detail:
        with detail.open(encoding="utf-8", newline="") as file:
            header, *records = csv.reader(file)
        y_index = header.index("y")
        with detail.open("w", encoding="utf-8", newline="") as file:
            writer = csv.writer(file)
            writer.writerow([*header, "actual_y"])
            writer.writerows([*row, row[y_index]] for row in records)
    share = tmp_path / "share"
    share.mkdir()
    output = share / "daily.md"
    assert main(["summarize-audits", "--day", "2024-01-17", str(covered_report), str(covered_detail),
                 "--day", "2024/01/16", str(report), str(detail),
                 "--format", "markdown", "--output", str(output)]) == 0
    assert "2 days" in capsys.readouterr().out
    result = output.read_text(encoding="utf-8")
    assert "Target coverage is 90%. Cutoff rank is 153. Window widths are 4, 7 rows." in result
    header, _, first, second = [line for line in result.splitlines() if line.startswith("|")]
    assert header == "| Batch date | Audit decision | Audited coverage | Strongest window (UTC) | Detail file |"
    assert first.startswith("| 2024-01-17 | No alert | 24/24 (100.00%) |  |")
    assert second.startswith("| 2024-01-16 | Alert | 17/24 (")
    assert "2024-01-16T06:00:00Z to 2024-01-16T09:00:00Z" in second
    assert "[../flags #1.csv](../flags%20%231.csv)" in second


def test_summarize_audits_rejects_a_different_detail_file(tmp_path: Path, capsys: pytest.CaptureFixture[str],
                                                         day_files: tuple[Path, Path, Path, Path]) -> None:
    report, _, _, wrong_detail = day_files
    output = tmp_path / "daily.csv"
    with pytest.raises(SystemExit) as error:
        main(["summarize-audits", "--day", "2024-01-16", str(report), str(wrong_detail), "--output", str(output)])
    assert error.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert f"{wrong_detail}: line 2, column 'missed'" in captured.err
    assert "matching" in captured.err
    assert not output.exists()


def test_summarize_audits_omits_empty_window_columns(tmp_path: Path, capsys: pytest.CaptureFixture[str],
                                                      day_files: tuple[Path, Path, Path, Path]) -> None:
    _, _, report, detail = day_files
    output = tmp_path / "daily.csv"
    detail.write_text(detail.read_text(encoding="utf-8-sig"), encoding="utf-8-sig")
    assert main(["summarize-audits", "--day", "2024-01-17", str(report), str(detail), "--output", str(output)]) == 0
    assert capsys.readouterr().out.splitlines()[0] == "Summarized 1 day of audited coverage (0 alerts)."
    with output.open(encoding="utf-8-sig", newline="") as file:
        row = next(csv.DictReader(file))
    assert "Strongest window start (UTC)" not in row
    assert "Strongest window end (UTC)" not in row
    assert row["Audit decision"] == "No alert"


@pytest.mark.parametrize("date_text, problem", [("2024-02-30", "invalid date"), ("1/16/2024", "duplicate batch date")])
def test_summarize_audits_validates_day_labels(tmp_path: Path, capsys: pytest.CaptureFixture[str],
                                               day_files: tuple[Path, Path, Path, Path],
                                               date_text: str, problem: str) -> None:
    report, detail, covered_report, covered_detail = day_files
    with pytest.raises(SystemExit) as error:
        main(["summarize-audits", "--day", "2024-01-16", str(report), str(detail),
              "--day", date_text, str(covered_report), str(covered_detail), "--output", str(tmp_path / "daily.csv")])
    assert error.value.code == 2
    assert problem in capsys.readouterr().err


def test_summarize_audits_uses_explicit_endpoint_ids_and_converts_offsets(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    calibration, batch, plan, detail, report, output = (
        tmp_path / name for name in ("cal.csv", "batch.csv", "plan.json", "flags.csv", "audit.json", "daily.csv")
    )
    calibration.write_text("score\n" + "\n".join(str(i) for i in range(1, 10)) + "\n", encoding="utf-8")
    batch.write_text("score, Delivery Time ,Time,row_number,missed\n" + "".join(
        f"{score},2026-10-19T{hour:02d}:00:00-07:00,{hour:02d}:00,reading-{hour},n/a\n"
        for hour, score in enumerate([1, 10, 11, 3, 4], start=13)
    ), encoding="utf-8")
    plan.write_text(json.dumps({"n_calibration": 9, "rank": 8, "batch_size": 5, "windows": [2],
                                "alpha": "1/10000", "tie_seed": None}), encoding="utf-8")
    assert main(["audit", "--plan", str(plan), "--calibration", str(calibration), "--batch", str(batch),
                 "--closed", "--json", "--id-column", "delivery time", "--misses-output", str(detail)]) == 0
    report.write_text(capsys.readouterr().out, encoding="utf-8")
    command = ["summarize-audits", "--day", "2026-10-19", str(report), str(detail), "--output", str(output)]
    assert main(command) == 0
    with output.open(encoding="utf-8-sig", newline="") as file:
        row = next(csv.DictReader(file))
    assert row["Strongest window start (UTC)"] == "2026-10-19T21:00:00Z"
    assert row["Strongest window end (UTC)"] == "2026-10-19T22:00:00Z"
    assert row["Audit decision"] == "No alert"
    assert "Target coverage (%)" not in row

    detail.write_text(detail.read_text(encoding="utf-8").replace("T14:00:00-07:00", "T14:15:00-07:00"),
                      encoding="utf-8")
    capsys.readouterr()
    with pytest.raises(SystemExit) as error:
        main([*command, "--overwrite-output"])
    assert error.value.code == 2
    assert f"{detail}: line 3, column 'delivery time': endpoint disagrees with JSON" in capsys.readouterr().err


@pytest.fixture
def greenhouse_audit(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> tuple[Path, Path]:
    plan, report, detail = (tmp_path / name for name in ("plan.json", "monday.json", "monday-misses.csv"))
    assert main(["plan", "--intervals", "--closed", "--coverage", "0.9", "--n-calibration", "19",
                 "--batch-size", "12", "--windows", "3,4", "--actual-column", "Observed C",
                 "--lower-column", "P05 C", "--upper-column", "P95 C"]) == 0
    plan.write_text(capsys.readouterr().out, encoding="utf-8")
    assert main(["audit", "--plan", str(plan),
                 "--calibration", str(EXAMPLES / "synthetic-greenhouse-calibration.csv"),
                 "--batch", str(EXAMPLES / "synthetic-greenhouse-monday.csv"),
                 "--id-column", "Forecast ID", "--json", "--misses-output", str(detail)]) == 1
    report.write_text(capsys.readouterr().out, encoding="utf-8")
    return report, detail


@pytest.mark.parametrize("labeled", [False, True], ids=["day", "batch"])
def test_summarize_audits_selects_target_time_separately_from_forecast_id(
    tmp_path: Path, greenhouse_audit: tuple[Path, Path], labeled: bool,
) -> None:
    report, detail = greenhouse_audit
    output = tmp_path / "week.csv"
    args = ["--batch", "2026-12-07", "Monday vent test"] if labeled else ["--day", "2026-12-07"]
    assert main(["summarize-audits", *args, str(report), str(detail),
                 "--time-column", "Target UTC", "--output", str(output)]) == 0
    with output.open(encoding="utf-8-sig", newline="") as file:
        row = next(csv.DictReader(file))
    assert row["Strongest window start (UTC)"] == "2026-12-07T01:30:00Z"
    assert row["Strongest window end (UTC)"] == "2026-12-07T03:00:00Z"
    assert row["Audited coverage (%)"] == "58.33"


def test_summarize_audits_explicit_time_accepts_bom_crlf_and_non_ascii_header(
    tmp_path: Path, greenhouse_audit: tuple[Path, Path],
) -> None:
    report, detail = greenhouse_audit
    with detail.open(encoding="utf-8-sig", newline="") as file:
        header, *records = csv.reader(file)
    position = header.index("Target UTC")
    header[position] = "Targ\u00e9t UTC"
    records[3][position] = "2026-12-06T17:30:00-08:00"
    with detail.open("w", encoding="utf-8-sig", newline="") as file:
        csv.writer(file, lineterminator="\r\n").writerows([header, *records])

    output = tmp_path / "week.csv"
    assert main(["summarize-audits", "--day", "2026-12-07", str(report), str(detail),
                 "--time-column", " TARG\u00c9T UTC ", "--output", str(output)]) == 0
    with output.open(encoding="utf-8-sig", newline="") as file:
        row = next(csv.DictReader(file))
    assert row["Strongest window start (UTC)"] == "2026-12-07T01:30:00Z"
    assert row["Strongest window end (UTC)"] == "2026-12-07T03:00:00Z"


@pytest.mark.parametrize(("damage", "problem"), [
    ("missing header", "column 'target utc' is missing from the detail header"),
    ("ambiguous header", "column 'target utc' is repeated in the detail header"),
    ("blank time", "line 5, column 'target utc': expected a timestamp with a time zone"),
    ("local time", "line 5, column 'target utc': expected a timestamp with a time zone"),
    ("wrong ID", "line 5, column 'forecast id': endpoint disagrees with JSON"),
])
def test_summarize_audits_explicit_time_rejects_ambiguous_or_mismatched_details(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], greenhouse_audit: tuple[Path, Path],
    damage: str, problem: str,
) -> None:
    report, detail = greenhouse_audit
    with detail.open(encoding="utf-8-sig", newline="") as file:
        header, *records = csv.reader(file)
    position = header.index("Target UTC")
    if damage == "missing header":
        header[position] = "Prediction UTC"
    elif damage == "ambiguous header":
        header[header.index("timestamp")] = " TARGET UTC "
    elif damage == "wrong ID":
        records[3][header.index("Forecast ID")] = "G03-wrong"
    else:
        records[3][position] = "" if damage == "blank time" else "2026-12-07T01:30:00"
    with detail.open("w", encoding="utf-8", newline="") as file:
        csv.writer(file).writerows([header, *records])
    output = tmp_path / "week.csv"
    output.write_text("previous report\n", encoding="utf-8")

    with pytest.raises(SystemExit) as error:
        main(["summarize-audits", "--day", "2026-12-07", str(report), str(detail),
              "--time-column", "Target UTC", "--output", str(output), "--overwrite-output"])

    assert error.value.code == 2
    assert problem in capsys.readouterr().err
    assert output.read_text(encoding="utf-8") == "previous report\n"


def test_summarize_audits_explicit_time_handles_one_row_without_a_window(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    batch, report, detail, output = (tmp_path / name for name in ("one.csv", "one.json", "misses.csv", "week.csv"))
    source = (EXAMPLES / "synthetic-greenhouse-monday.csv").read_text(encoding="utf-8").splitlines()
    batch.write_text("\n".join(source[:2]) + "\n", encoding="utf-8")
    assert main(["check", "--intervals", "--closed", "--coverage", "0.9",
                 "--calibration", str(EXAMPLES / "synthetic-greenhouse-calibration.csv"),
                 "--batch", str(batch), "--actual-column", "Observed C", "--lower-column", "P05 C",
                 "--upper-column", "P95 C", "--id-column", "Forecast ID", "--json",
                 "--misses-output", str(detail)]) == 0
    report.write_text(capsys.readouterr().out, encoding="utf-8")

    assert main(["summarize-audits", "--day", "2026-12-07", str(report), str(detail),
                 "--time-column", "Target UTC", "--output", str(output)]) == 0
    with output.open(encoding="utf-8-sig", newline="") as file:
        row = next(csv.DictReader(file))
    assert row["Rows"] == "1"
    assert row["Audited coverage (%)"] == "100.00"
    assert "Strongest window start (UTC)" not in row


def test_summarize_audits_reports_distinct_batches_on_the_same_date(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    plan = tmp_path / "plan.json"
    assert main(["plan", "--intervals", "--closed", "--coverage", "0.9", "--n-calibration", "19",
                 "--batch-size", "12", "--windows", "3,4", "--actual-column", "observed_passengers",
                 "--lower-column", "p05_passengers", "--upper-column", "p95_passengers"]) == 0
    plan.write_text(capsys.readouterr().out, encoding="utf-8")
    output = tmp_path / "week.csv"
    summary = ["summarize-audits", "--time-column", "target_utc", "--output", str(output)]
    for period, label, status in [("am", "Morning peak", 1), ("pm", "Evening peak", 0)]:
        report, detail = tmp_path / f"{period}.json", tmp_path / f"{period}-misses.csv"
        assert main(["audit", "--plan", str(plan), "--json",
                     "--calibration", str(EXAMPLES / "synthetic-transit-calibration.csv"),
                     "--batch", str(EXAMPLES / f"synthetic-transit-{period}.csv"), "--id-column", "trip_id",
                     "--misses-output", str(detail)]) == status
        report.write_text(capsys.readouterr().out, encoding="utf-8")
        summary.extend(("--batch", "2026-12-08", label, str(report), str(detail)))

    assert main(summary) == 0
    assert capsys.readouterr().out.splitlines()[0] == "Summarized 2 batches of audited coverage (1 alert)."
    with output.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        morning, evening = reader
        assert reader.fieldnames[:2] == ["Batch date", "Batch label"]
    assert morning["Batch date"] == evening["Batch date"] == "2026-12-08"
    assert (morning["Batch label"], morning["Audit decision"], morning["Audited coverage (%)"]) == (
        "Morning peak", "Alert", "58.33",
    )
    assert morning["Strongest window start (UTC)"] == "2026-12-08T14:45:00Z"
    assert morning["Detail file"] == "am-misses.csv"
    assert (evening["Batch label"], evening["Audit decision"], evening["Audited coverage (%)"]) == (
        "Evening peak", "No alert", "91.67",
    )
    assert evening["Strongest window start (UTC)"] == ""
    assert evening["Detail file"] == "pm-misses.csv"


@pytest.mark.parametrize("repeated_file", ["json", "detail"])
def test_labeled_audits_reject_reused_input_on_one_date(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], day_files: tuple[Path, Path, Path, Path],
    repeated_file: str,
) -> None:
    report, detail, _, _ = day_files
    other_report, other_detail = tmp_path / "other.json", tmp_path / "other.csv"
    if repeated_file == "json":
        other_report.symlink_to(report)
        other_detail.write_bytes(detail.read_bytes())
        repeated_path = other_report
    else:
        other_report.write_bytes(report.read_bytes())
        os.link(detail, other_detail)
        repeated_path = other_detail
    output = tmp_path / "daily.csv"
    output.write_text("previous report\n", encoding="utf-8")

    with pytest.raises(SystemExit) as error:
        main(["summarize-audits",
              "--batch", "2024-01-16", "AM", str(report), str(detail),
              "--batch", "1/16/2024", "PM", str(other_report), str(other_detail),
              "--output", str(output), "--overwrite-output"])

    assert error.value.code == 2
    assert f"{repeated_path}: audit file already used for 2024-01-16" in capsys.readouterr().err
    assert output.read_text(encoding="utf-8") == "previous report\n"


@pytest.mark.parametrize(("options", "problem"), [
    ("blank", "--batch needs a nonempty label"),
    ("duplicate", "duplicate batch label 'morning peak' for 2024-01-16"),
    ("mixed", "not allowed with argument --day"),
    ("missing", "expected 4 arguments"),
])
def test_labeled_audits_validate_input_options_without_replacing_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], day_files: tuple[Path, Path, Path, Path],
    options: str, problem: str,
) -> None:
    report, detail, other_report, other_detail = day_files
    output = tmp_path / "daily.csv"
    output.write_text("previous report\n", encoding="utf-8")
    morning = ["--batch", "2024-01-16", "Morning Peak", str(report), str(detail)]
    if options == "blank":
        inputs = ["--batch", "2024-01-16", " \t", str(report), str(detail)]
    elif options == "duplicate":
        inputs = [*morning, "--batch", "1/16/2024", " morning peak ", str(other_report), str(other_detail)]
    elif options == "mixed":
        inputs = ["--day", "2024-01-16", str(other_report), str(other_detail), *morning]
    else:
        inputs = ["--batch", "2024-01-16", str(report), str(detail)]

    with pytest.raises(SystemExit) as error:
        main(["summarize-audits", *inputs, "--output", str(output), "--overwrite-output"])

    assert error.value.code == 2
    assert problem in capsys.readouterr().err
    assert output.read_text(encoding="utf-8") == "previous report\n"


def test_labeled_audit_one_row_with_bom_crlf_and_escaped_label(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    calibration, batch, report, detail, output = (
        tmp_path / name for name in ("calibration.csv", "batch.csv", "audit.json", "flags.csv", "daily.md")
    )
    calibration.write_text("score\n" + "\n".join(str(n) for n in range(1, 20)), encoding="utf-8")
    batch.write_bytes(("score,trip_id,target_utc,timestamp\r\n"
                       "1,001,2026-12-08T14:00:00Z,2026-12-08T15:00:00Z\r\n").encode("utf-8-sig"))
    assert main(["check", "--calibration", str(calibration), "--batch", str(batch), "--coverage", "0.9",
                 "--closed", "--windows", "1", "--id-column", "trip_id", "--misses-output", str(detail),
                 "--json"]) == 0
    report.write_text(capsys.readouterr().out, encoding="utf-8")
    detail.write_bytes(detail.read_text(encoding="utf-8").replace("\n", "\r\n").encode("utf-8-sig"))

    assert main(["summarize-audits", "--batch", "12/8/2026", " Caf\u00e9 | Route _12_ ", str(report),
                 str(detail), "--time-column", "target_utc", "--format", "markdown", "--output", str(output)]) == 0

    assert "Summarized 1 batch of audited coverage (0 alerts)." in capsys.readouterr().out
    table = [line for line in output.read_text(encoding="utf-8").splitlines() if line.startswith("|")]
    assert table[0] == "| Batch date | Batch label | Audit decision | Audited coverage | Detail file |"
    assert table[2] == (
        "| 2026-12-08 | Caf\u00e9 \\| Route \\_12\\_ | No alert | 1/1 (100.00%) | [flags.csv](flags.csv) |"
    )


def test_labeled_audit_rejects_decimal_comma_in_json_numeric_field(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], day_files: tuple[Path, Path, Path, Path],
) -> None:
    report, detail, _, _ = day_files
    payload = json.loads(report.read_text(encoding="utf-8"))
    payload["coverage"] = "70,83"
    report.write_text(json.dumps(payload), encoding="utf-8")
    output = tmp_path / "daily.csv"

    with pytest.raises(SystemExit) as error:
        main(["summarize-audits", "--batch", "2024-01-16", "AM", str(report), str(detail),
              "--output", str(output)])

    assert error.value.code == 2
    assert "coverage disagrees with the miss count and batch size" in capsys.readouterr().err
    assert not output.exists()
