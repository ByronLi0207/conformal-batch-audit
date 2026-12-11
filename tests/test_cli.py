import csv
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
from math import comb
from os import environ, link
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from conformal_batch_audit.cli import main
from conformal_batch_audit import core


def write_scores(path: Path, values: list[object]) -> None:
    with path.open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["score"])
        writer.writerows([value] for value in values)


def write_plan(path: Path, **changes: object) -> None:
    plan = dict(n_calibration=4, rank=3, batch_size=5, windows=[2, 4], alpha="1/20",
                tie_seed=1)
    plan.update(changes)
    path.write_text(json.dumps(plan), encoding="utf-8")


def test_issued_review_preserves_model_on_legacy_console(tmp_path: Path) -> None:
    batch, output = (tmp_path / name for name in ("batch.csv", "review.csv"))
    model = "v2-\u0394-\u00b5"
    batch.write_text(
        f"y,lower,upper,timestamp,Model\n13,0,10,2026-01-16T01:00Z,{model}\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [sys.executable, "-m", "conformal_batch_audit.cli", "review-intervals",
         "--batch", str(batch), "--unit", "kW", "--output", str(output)],
        env={**environ, "PYTHONIOENCODING": "cp1252"},
        encoding="cp1252", capture_output=True,
    )

    assert result.returncode == 0, result.stderr
    assert "3 kW above the upper limit at 2026-01-16T01:00:00Z (model v2-\\u0394-\u00b5)." in result.stdout
    with output.open(encoding="utf-8-sig", newline="") as report:
        header, row = csv.reader(report)
    assert row[header.index("Model")] == model


def test_plan_emits_explicit_frozen_design(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["plan", "--n-calibration", "4", "--rank", "3", "--batch-size", "5",
                 "--windows", "2,4", "--alpha", ".05", "--tie-seed", "1"]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "n_calibration": 4, "rank": 3, "batch_size": 5, "windows": [2, 4],
        "alpha": "1/20", "tie_seed": "0x1",
        "analysis_mode": "randomized", "alarm_rule": "product",
    }


def test_plan_rejects_infeasible_window_before_writing_json(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as error:
        main(["plan", "--n-calibration", "39", "--rank", "36", "--batch-size", "22",
              "--windows", "21"])
    output = capsys.readouterr()
    assert error.value.code == 2
    assert output.out == ""
    assert "workspace" in output.err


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


@pytest.mark.parametrize("command", ["check", "audit"])
def test_json_preserves_explicit_window_endpoint_ids(
    command: str, tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    plan, calibration, batch = (tmp_path / name for name in ("plan.json", "cal.csv", "batch.csv"))
    write_scores(calibration, [3, 1, 2, 4])
    batch.write_text(
        'score,timestamp,Order ID\n0,A,0001\n\n5,B, 0002\n6,C,"0003, dock"\n2,D,0004\n1.5,E,0005\n',
        encoding="utf-8",
    )
    files = ["--calibration", str(calibration), "--batch", str(batch)]
    design = ["--coverage", "0.6", "--windows", "2,4", "--closed"]
    if command == "audit":
        assert main(["plan", "--n-calibration", "4", "--batch-size", "5", *design, *files]) == 0
        plan.write_text(capsys.readouterr().out, encoding="utf-8")
        design = ["--plan", str(plan)]

    assert main([command, *design, *files, "--json", "--id-column", " order id "]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["strongest_window"] == [2, 3, 2]
    assert report["strongest_window_endpoints"] == {
        "column": "Order ID", "start_id": " 0002", "end_id": "0003, dock",
    }

    assert main([command, *design, *files, "--json"]) == 0
    default = json.loads(capsys.readouterr().out)
    assert default["strongest_window"] == [2, 3, 2]
    assert "strongest_window_endpoints" not in default


@pytest.mark.parametrize(
    "csv_text,reason",
    [
        ("score\n1_._2\n2\n3\n4\n5\n", "finite decimal"),
        ("score\n\u0661\n2\n3\n4\n5\n", "finite decimal"),
        ("score\n1\n2\n3\n4\n", "batch size"),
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


def test_score_csv_exports_work_for_check_and_frozen_audit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    plan, cal, batch = [tmp_path / name for name in ("plan.json", "cal.csv", "batch.csv")]
    cal.write_bytes(b'\xef\xbb\xbf\r\n Site , ScOrE \r\nA,"1,001"\r\nA,"1,004"\r\n'
                    b'A,"1,002"\r\nA,"1,003"\r\n')
    batch.write_bytes(b'\xef\xbb\xbf sCORe , Owner , Note \r\n"1,000",A,\r\n\r\n  \r\n'
                      b'"1,005",A,"two\r\nlines"\r\n"1,006",A,\r\n"1,002",A,\r\n')
    files = ["--calibration", str(cal), "--batch", str(batch)]
    assert main(["check", *files, "--coverage", "0.6", "--windows", "2", "--json"]) == 0
    direct = json.loads(capsys.readouterr().out)
    assert direct["threshold"] == 1003
    assert direct["miss_positions"] == [2, 3]

    assert main(["plan", "--n-calibration", "4", "--rank", "3", "--batch-size", "4",
                 "--windows", "2", *files]) == 0
    plan.write_text(capsys.readouterr().out, encoding="utf-8")
    assert main(["audit", "--plan", str(plan), *files, "--json"]) == 0
    frozen = json.loads(capsys.readouterr().out)
    assert frozen["miss_positions"] == direct["miss_positions"]
    assert frozen["p_values"] == direct["p_values"]
    assert frozen["plan"]["input_sha256"]["batch"] == sha256(batch.read_bytes()).hexdigest()


@pytest.mark.parametrize("grouped,expected", [
    ("1,250", 1250),
    ("12,480", 12480),
    ("1,250.5", 1250.5),
    ("+123,456,789.5", 123456789.5),
    ("-1,250.5", -1250.5),
])
def test_check_reads_quoted_thousands_by_default(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], grouped: str, expected: float,
) -> None:
    cal, batch = tmp_path / "cal.csv", tmp_path / "batch.csv"
    write_scores(cal, [grouped])
    write_scores(batch, [-2000])

    assert main(["check", "--closed", "--coverage", "0.5", "--json",
                 "--calibration", str(cal), "--batch", str(batch)]) == 0
    output = capsys.readouterr()
    assert output.err == ""
    assert json.loads(output.out)["threshold"] == expected


@pytest.mark.parametrize(
    "csv_text, location, repair",
    [
        ('site,score\nA,\n', "line 2, column 'score'", "missing value"),
        ('score\n""\n', "line 2, column 'score'", "missing value"),
        ('site,score\nA\n', "line 2, column 'score'", "missing field"),
        ('score,site\n1,200,A\n', "line 2, column 3", "quote values with commas"),
        ('score\n"0,125"\n', "line 2, column 'score'", "without a leading zero"),
        ('score\n"01,125"\n', "line 2, column 'score'", "without a leading zero"),
        ('score\n"1,25"\n', "line 2, column 'score'", "three digits after each comma"),
        ('score\n"12,34,567"\n', "line 2, column 'score'", "three digits after each comma"),
        ('score\n"1,2500"\n', "line 2, column 'score'", "three digits after each comma"),
        ('\n Score ,score\n', "line 2, column 'score'", "duplicate header"),
        ('score,site,site\n', "line 1, column 'site'", "duplicate header"),
        ('\nsite\nA\n', "line 2, column 'score'", "missing required column"),
        ('score\n"4"x\n', "line 2", "check the quoting"),
        ('site,score\n"two\nlines",oops\n', "line 2, column 'score'", "finite decimal"),
        ('score\n\n  \n', "line 1", "expected at least one data row"),
    ],
)
def test_score_csv_errors_give_location_and_repair(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], csv_text: str, location: str, repair: str,
) -> None:
    cal, batch = [tmp_path / name for name in ("cal.csv", "batch.csv")]
    write_scores(cal, [1, 2, 3, 4])
    batch.write_text(csv_text, encoding="utf-8")

    with pytest.raises(SystemExit) as error:
        main(["check", "--calibration", str(cal), "--batch", str(batch), "--coverage", "0.6"])
    assert error.value.code == 2
    output = capsys.readouterr()
    assert output.out == ""
    assert f"{batch}: {location}" in output.err
    assert repair in output.err


def test_invalid_alpha_is_reported(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as error:
        main(["plan", "--n-calibration", "4", "--rank", "3", "--batch-size", "5",
              "--windows", "2,4", "--alpha", "1"])
    assert error.value.code == 2
    assert "alpha" in capsys.readouterr().err


def test_extreme_alpha_round_trips_as_exact_fraction(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    plan, cal, batch = (tmp_path / name for name in ("plan.json", "cal.csv", "audit.csv"))
    command = ["plan", "--n-calibration", "4", "--rank", "3", "--batch-size", "5", "--windows", "2,4"]
    assert main(command + ["--alpha", "1e-5000"]) == 0
    saved = capsys.readouterr().out
    data = json.loads(saved)
    numerator, denominator = data["alpha"].split("/")
    assert numerator == "0x1" and denominator.startswith("0x")
    assert Fraction(int(numerator, 0), int(denominator, 0)) == Fraction(1, 10**5000)
    assert main(command + ["--alpha", data["alpha"]]) == 0
    assert capsys.readouterr().out == saved

    plan.write_text(saved, encoding="utf-8")
    write_scores(cal, [" -2. ", " +.0 ", "1.e+0", "2e0"])
    write_scores(batch, [3, 4, 5, 6, 7])
    assert run_audit(plan, cal, batch) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["plan"]["alpha"] == data["alpha"]
    assert report["threshold"] == 1
    assert report["product_alert"] is False
    assert report["exact_product_size"] == "0"


def run_audit(
    plan: Path, cal: Path, batch: Path, *, as_json: bool = True, closed: bool = False, details: bool = False,
) -> int:
    args = ["audit", "--plan", str(plan), "--calibration", str(cal), "--batch", str(batch)]
    return main(args + (["--json"] if as_json else []) + (["--closed"] if closed else []) +
                (["--details"] if details else []))


def test_plan_can_bind_both_exact_csv_files_and_detect_reordering(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    examples = Path(__file__).resolve().parents[1] / "examples"
    plan, cal, batch = (tmp_path / name for name in ("plan.json", "cal.csv", "audit.csv"))
    shutil.copyfile(examples / "calibration.csv", cal)
    shutil.copyfile(examples / "dispersed.csv", batch)
    command = ["plan", "--n-calibration", "39", "--rank", "36", "--batch-size", "40",
               "--windows", "4,7", "--calibration", str(cal), "--batch", str(batch)]
    assert main(command) == 0
    saved = capsys.readouterr().out
    frozen = json.loads(saved)
    assert frozen["input_sha256"] == {
        "calibration": sha256(cal.read_bytes()).hexdigest(),
        "batch": sha256(batch.read_bytes()).hexdigest(),
    }
    plan.write_text(saved, encoding="utf-8")
    assert run_audit(plan, cal, batch) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["plan"]["input_sha256"] == frozen["input_sha256"]
    assert report["product_alert"] is False

    calibration_bytes = cal.read_bytes()
    cal.write_bytes(calibration_bytes + b"\n")
    with pytest.raises(SystemExit) as error:
        run_audit(plan, cal, batch)
    output = capsys.readouterr()
    assert error.value.code == 2 and output.out == ""
    assert str(cal) in output.err and "SHA-256" in output.err
    cal.write_bytes(calibration_bytes)

    scores = batch.read_text(encoding="utf-8").splitlines()[1:]
    write_scores(batch, sorted(scores, key=Decimal))
    with pytest.raises(SystemExit) as error:
        run_audit(plan, cal, batch)
    output = capsys.readouterr()
    assert error.value.code == 2 and output.out == ""
    assert str(batch) in output.err and "SHA-256" in output.err
    del frozen["input_sha256"]
    plan.write_text(json.dumps(frozen), encoding="utf-8")
    assert run_audit(plan, cal, batch) == 1
    assert json.loads(capsys.readouterr().out)["product_alert"] is True


def test_plan_rejects_incomplete_file_binding(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as error:
        main(["plan", "--n-calibration", "4", "--rank", "3", "--batch-size", "5",
              "--windows", "2,4", "--calibration", str(tmp_path / "cal.csv")])
    output = capsys.readouterr()
    assert error.value.code == 2 and output.out == ""
    assert "must be supplied together" in output.err


@pytest.mark.parametrize("key,new_value", [("rank", 4), ("alpha", "1/100000")])
def test_plan_rejects_duplicate_keys(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], key: str, new_value: object,
) -> None:
    plan, cal, batch = (tmp_path / name for name in ("plan.json", "cal.csv", "audit.csv"))
    write_plan(plan)
    original = plan.read_text(encoding="utf-8")
    plan.write_text(original[:-1] + f", {json.dumps(key)}: {json.dumps(new_value)}}}",
                    encoding="utf-8")
    write_scores(cal, [1, 2, 3, 4])
    write_scores(batch, [0, 5, 6, 2, 1.5])
    with pytest.raises(SystemExit) as error:
        run_audit(plan, cal, batch)
    assert error.value.code == 2
    assert f"duplicate plan key '{key}'" in capsys.readouterr().err


def test_closed_audit_covers_exact_decimal_ties_and_exposes_conservative_bound(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan, cal, batch = (tmp_path / name for name in ("plan.json", "cal.csv", "audit.csv"))
    write_plan(plan, n_calibration=4, rank=3, batch_size=4, windows=[2], tie_seed=None)
    write_scores(cal, [0, 1, "1.5000000000000000001", 2])
    write_scores(batch, ["1.5000000000000000000", "1.50000000000000000010",
                        "1.5000000000000000002", 2])

    def unexpected_draw(limit: int) -> int:
        pytest.fail(f"closed scoring drew a random tie code with limit {limit}")

    monkeypatch.setattr(core, "randbelow", unexpected_draw)
    assert run_audit(plan, cal, batch, closed=True) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["threshold"] == "1.5000000000000000001"
    assert report["miss_positions"] == [3, 4]
    assert report["coverage"] == 0.5
    assert report["tied_audit_count"] == 1
    assert report["tie_mode"] == "closed"
    assert report["calibration_method"] == "max-completion"
    assert report["tie_seed_used"] is report["exact_product_size"] is None
    assert set(report["p_values"]) == {"count", "product_bound"}
    bound = Fraction(report["p_values"]["product_bound"]["exact"])
    assert report["product_alert"] == (bound <= Fraction(1, 20))

    assert run_audit(plan, cal, batch, as_json=False, closed=True, details=True) == 0
    printed = capsys.readouterr().out
    assert "Count and clustering p-value upper bound" in printed
    assert "1 score equal to the cutoff counted as covered" in printed


def test_closed_audit_rejects_fixed_replay_plan(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    plan, cal, batch = (tmp_path / name for name in ("plan.json", "cal.csv", "audit.csv"))
    write_plan(plan)
    write_scores(cal, [1, 2, 3, 4])
    write_scores(batch, [0, 5, 6, 2, 1.5])
    with pytest.raises(SystemExit) as error:
        run_audit(plan, cal, batch, closed=True)
    assert error.value.code == 2
    assert "--closed cannot be used with a fixed tie_seed" in capsys.readouterr().err


def test_large_design_exports_tiny_positive_tail(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    plan, cal, batch = (tmp_path / name for name in ("plan.json", "cal.csv", "audit.csv"))
    write_plan(plan, n_calibration=999, rank=999, batch_size=1500, windows=[1], tie_seed=None)
    write_scores(cal, list(range(999)))
    write_scores(batch, [1000] * 1500)
    assert run_audit(plan, cal, batch) == 1
    report = json.loads(capsys.readouterr().out)
    product = report["p_values"]["product"]
    assert product["value"] is None
    assert 0 < Decimal(product["scientific"]) < Decimal("1e-324")
    assert Fraction(product["exact"]) == Fraction(1, comb(2499, 999))
    iid = report["p_values"]["iid"]
    assert iid["value"] is None
    assert Decimal(iid["scientific"]) == Decimal("1e-4500")
    assert iid["exact_encoding"] == "hex"
    numerator, denominator = iid["exact"].split("/")
    assert Fraction(int(numerator, 16), int(denominator, 16)) == Fraction(1, 1000 ** 1500)
    assert report["product_alert"] is True

    assert run_audit(plan, cal, batch, as_json=False, details=True) == 1
    printed = capsys.readouterr().out
    assert "p = 1.0000000e-4500" in printed
    assert not any(line.endswith("p = 0") for line in printed.splitlines())


@pytest.mark.parametrize("lower,higher", [
    ("0.5", "0.50000000000000001"),
    ("9007199254740992", "9007199254740993"),
])
def test_distinct_decimal_scores_do_not_become_ties(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], lower: str, higher: str,
) -> None:
    plan, cal, batch = (tmp_path / name for name in ("plan.json", "cal.csv", "audit.csv"))
    write_plan(plan, n_calibration=39, rank=39, batch_size=1, windows=[1], tie_seed=0)
    write_scores(cal, [lower] * 39)
    write_scores(batch, [higher])
    assert run_audit(plan, cal, batch) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["miss_positions"] == [1]
    assert report["product_alert"] is True
    assert report["p_values"]["product"]["exact"] == "1/40"

    write_scores(cal, [higher] * 39)
    write_scores(batch, [lower])
    assert run_audit(plan, cal, batch) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["threshold"] == higher
    assert report["miss_positions"] == []


def test_fixed_tie_code_reports_replay_without_size_claim(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    plan, cal, batch = (tmp_path / name for name in ("plan.json", "cal.csv", "audit.csv"))
    write_plan(plan, n_calibration=39, rank=36, batch_size=40, windows=[4, 7], tie_seed=0)
    write_scores(cal, [0] * 39)
    write_scores(batch, [0] * 40)
    assert run_audit(plan, cal, batch) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["tie_mode"] == "replay"
    assert report["tie_seed_used"] == report["plan"]["tie_seed"] == "0x0"
    assert report["exact_product_size"] is None
    assert report["miss_count"] == 40

    assert run_audit(plan, cal, batch, as_json=False) == 1
    text = capsys.readouterr().out
    assert "Scope: replay only" in text
    assert "false-alarm guarantee" in text
    assert "Tie replay code" not in text


@pytest.mark.parametrize("closed", [False, True])
@pytest.mark.parametrize("rank,alpha,exact,verdict", [
    (2, "333333331/1000000000", "1/3", "No alert"),
    (2, "1/3", "1/3", "ALERT"),
    (1, "666666668/1000000000", "2/3", "ALERT"),
])
def test_text_uses_exact_product_value_when_rounding_changes_relation_to_alpha(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
    rank: int, alpha: str, exact: str, verdict: str, closed: bool,
) -> None:
    plan, cal, batch = (tmp_path / name for name in ("plan.json", "cal.csv", "audit.csv"))
    write_plan(plan, n_calibration=2, rank=rank, batch_size=1, windows=[1], tie_seed=None, alpha=alpha)
    write_scores(cal, [1, 2])
    write_scores(batch, [3])
    assert run_audit(plan, cal, batch, as_json=False, closed=closed) == int(verdict == "ALERT")
    output = capsys.readouterr().out
    assert output.startswith(f"{verdict}:")
    assert f"= {exact} (exact) (limit {Fraction(alpha)})" in output


def test_scan_p_one_has_no_localized_window(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    plan, cal, batch = (tmp_path / name for name in ("plan.json", "cal.csv", "audit.csv"))
    write_plan(plan, windows=[5], tie_seed=None)
    write_scores(cal, [1, 2, 3, 4])
    write_scores(batch, [0, 5, 6, 2, 1.5])
    assert run_audit(plan, cal, batch) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["p_values"]["scan"]["exact"] == "1"
    assert report["strongest_window"] is None
    assert run_audit(plan, cal, batch, as_json=False) == 0
    output = capsys.readouterr().out
    assert "Strongest window" not in output
    assert "No window stands out for clustering." in output


def test_trusted_plan_fingerprint_detects_changed_alpha_even_with_same_bound_csvs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    plan, cal, batch = (tmp_path / name for name in ("plan.json", "cal.csv", "audit.csv"))
    write_scores(cal, [1, 2])
    write_scores(batch, [3])
    assert main(["plan", "--n-calibration", "2", "--rank", "2", "--batch-size", "1",
                 "--windows", "1", "--alpha", "1/4", "--calibration", str(cal),
                 "--batch", str(batch)]) == 0
    plan.write_text(capsys.readouterr().out, encoding="utf-8")
    digest = sha256(plan.read_bytes()).hexdigest()
    args = ["audit", "--plan", str(plan), "--calibration", str(cal), "--batch", str(batch)]
    assert main(args + ["--json", "--plan-sha256", digest]) == 0
    original = json.loads(capsys.readouterr().out)
    assert original["plan_sha256"] == digest
    assert original["product_alert"] is False
    verified = args + ["--plan-sha256", digest]
    assert main(verified) == 0
    assert "SHA-256" not in capsys.readouterr().out
    assert main(verified + ["--details"]) == 0
    detailed = capsys.readouterr().out
    assert detailed.count("SHA-256") == 1
    assert "SHA-256 verified for the saved plan and both input files." in detailed

    edited = original["plan"]
    edited["alpha"] = "1/2"
    plan.write_text(json.dumps(edited), encoding="utf-8")
    assert main(args + ["--json"]) == 1
    changed = json.loads(capsys.readouterr().out)
    assert changed["plan"]["input_sha256"] == edited["input_sha256"]
    assert changed["product_alert"] is True
    with pytest.raises(SystemExit) as error:
        main(args + ["--plan-sha256", digest])
    output = capsys.readouterr()
    assert error.value.code == 2 and output.out == ""
    assert "plan SHA-256" in output.err


def test_frozen_plan_pins_tie_analysis_with_same_bound_csvs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan, cal, batch = (tmp_path / name for name in ("plan.json", "cal.csv", "audit.csv"))
    write_scores(cal, [0] * 4)
    write_scores(batch, [0] * 5)
    monkeypatch.setattr(core, "randbelow", lambda limit: limit - 1)
    create = ["plan", "--n-calibration", "4", "--rank", "4", "--batch-size", "5",
              "--windows", "5", "--calibration", str(cal), "--batch", str(batch)]
    args = ["audit", "--plan", str(plan), "--calibration", str(cal), "--batch", str(batch), "--json"]

    assert main(create) == 0
    plan.write_text(capsys.readouterr().out, encoding="utf-8")
    digest = sha256(plan.read_bytes()).hexdigest()
    assert main(args + ["--plan-sha256", digest]) == 1
    ordinary = json.loads(capsys.readouterr().out)
    assert ordinary["p_values"]["product"]["exact"] == "1/126"
    assert ordinary["alert"] is True
    with pytest.raises(SystemExit) as error:
        main(args + ["--plan-sha256", digest, "--closed"])
    output = capsys.readouterr()
    assert error.value.code == 2 and output.out == ""
    assert "analysis mode" in output.err

    assert main(create + ["--closed"]) == 0
    plan.write_text(capsys.readouterr().out, encoding="utf-8")
    closed_digest = sha256(plan.read_bytes()).hexdigest()
    assert main(args + ["--plan-sha256", closed_digest]) == 0
    closed = json.loads(capsys.readouterr().out)
    assert closed["plan"]["analysis_mode"] == "closed"
    assert closed["plan"]["input_sha256"] == ordinary["plan"]["input_sha256"]
    assert closed["p_values"]["product_bound"]["exact"] == "1"
    assert closed["alert"] is False


def test_legacy_plan_requires_mode_and_rule_only_for_digest_attestation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    plan, cal, batch = (tmp_path / name for name in ("plan.json", "cal.csv", "audit.csv"))
    write_plan(plan, tie_seed=None)
    write_scores(cal, [0] * 4)
    write_scores(batch, [0] * 5)
    assert run_audit(plan, cal, batch, closed=True) == 0
    assert json.loads(capsys.readouterr().out)["tie_mode"] == "closed"
    digest = sha256(plan.read_bytes()).hexdigest()
    with pytest.raises(SystemExit) as error:
        main(["audit", "--plan", str(plan), "--calibration", str(cal), "--batch", str(batch),
              "--plan-sha256", digest])
    output = capsys.readouterr()
    assert error.value.code == 2 and output.out == ""
    assert "analysis_mode and alarm_rule" in output.err


@pytest.mark.parametrize("closed", [False, True])
def test_count_alarm_is_prespecified_and_distinct_from_product_diagnostic(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], closed: bool,
) -> None:
    plan, cal, batch = (tmp_path / name for name in ("plan.json", "cal.csv", "audit.csv"))
    write_scores(cal, list(range(39)))
    write_scores(batch, [40 if i % 4 == 0 else 0 for i in range(40)])
    create = ["plan", "--n-calibration", "39", "--rank", "36", "--batch-size", "40",
              "--windows", "4,7", "--alarm-rule", "count", "--calibration", str(cal), "--batch", str(batch)]
    assert main(create + (["--closed"] if closed else [])) == 0
    plan.write_text(capsys.readouterr().out, encoding="utf-8")
    args = ["audit", "--plan", str(plan), "--calibration", str(cal), "--batch", str(batch),
            "--plan-sha256", sha256(plan.read_bytes()).hexdigest()]
    assert main(args + ["--json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["plan"]["alarm_rule"] == "count"
    assert report["alert"] is True and "product_alert" not in report
    assert report["p_values"]["count"]["exact"] == "810788632/22084063295"
    product = "product_bound" if closed else "product"
    assert report["p_values"][product]["exact"] == "166688964339/1651887934466"
    assert report["exact_alarm_size"] == (None if closed else "810788632/22084063295")
    assert main(args + ["--details"]) == 1
    output = capsys.readouterr().out
    assert output.startswith("ALERT: Miss count")
    diagnostic = "product upper bound" if closed else "product (diagnostic)"
    assert diagnostic in output


def test_fresh_tie_draw_keeps_size_and_exports_replay_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan, cal, batch = (tmp_path / name for name in ("plan.json", "cal.csv", "audit.csv"))
    write_plan(plan, tie_seed=None)
    write_scores(cal, [0] * 4)
    write_scores(batch, [0] * 5)
    calls = []

    def randbelow(limit: int) -> int:
        calls.append(limit)
        return 258

    monkeypatch.setattr(core, "randbelow", randbelow)
    assert run_audit(plan, cal, batch) == 0
    report = json.loads(capsys.readouterr().out)
    assert calls == [362880]
    assert report["tie_mode"] == "random"
    assert report["tie_seed_used"] == "0x102"
    assert report["exact_product_size"] is not None

    write_plan(plan, tie_seed=report["tie_seed_used"])
    assert run_audit(plan, cal, batch) == 0
    replay = json.loads(capsys.readouterr().out)
    assert calls == [362880]
    assert replay["tie_mode"] == "replay"
    assert replay["p_values"] == report["p_values"]
    assert replay["miss_positions"] == report["miss_positions"]
    assert replay["exact_product_size"] is None


def test_large_tie_code_can_cross_json_and_be_replayed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan, cal, batch = (tmp_path / name for name in ("plan.json", "cal.csv", "audit.csv"))
    write_plan(plan, n_calibration=1800, rank=1621, batch_size=1, windows=[1], tie_seed=None)
    write_scores(cal, [0] * 1800)
    write_scores(batch, [0])
    monkeypatch.setattr(core, "randbelow", lambda limit: limit - 1)
    assert run_audit(plan, cal, batch) == 0
    output = capsys.readouterr().out
    report = json.loads(output)
    code = report["tie_seed_used"]
    assert code.startswith("0x")
    assert int(code, 16).bit_length() > 14300

    node = shutil.which("node")
    if node:
        process = subprocess.run(
            [node, "-e", "process.stdout.write(JSON.stringify(JSON.parse(require('fs').readFileSync(0))))"],
            input=output, text=True, capture_output=True, check=True,
        )
        assert json.loads(process.stdout)["tie_seed_used"] == code

    write_plan(plan, n_calibration=1800, rank=1621, batch_size=1, windows=[1], tie_seed=code)
    assert run_audit(plan, cal, batch) == 0
    replay = json.loads(capsys.readouterr().out)
    assert replay["tie_seed_used"] == code
    assert replay["miss_positions"] == report["miss_positions"]


EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


@pytest.mark.parametrize("command", ["check", "plan", "audit"])
@pytest.mark.parametrize("alias", ["same path", "symlink", "hard link"])
def test_cli_rejects_same_calibration_and_batch_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], command: str, alias: str,
) -> None:
    cal = tmp_path / "calibration.csv"
    write_scores(cal, [1, 2, 3])
    batch = cal if alias == "same path" else tmp_path / "batch.csv"
    if alias == "symlink":
        batch.symlink_to(cal)
    elif alias == "hard link":
        link(cal, batch)
    files = ["--calibration", str(cal), "--batch", str(batch)]
    plan = tmp_path / "plan.json"
    digest = sha256(cal.read_bytes()).hexdigest()
    write_plan(plan, n_calibration=3, rank=2, batch_size=3, windows=[1], tie_seed=None,
               analysis_mode="closed", alarm_rule="product",
               input_sha256={"calibration": digest, "batch": digest})
    design = {
        "check": ["--closed", "--coverage", "0.5"],
        "plan": ["--closed", "--n-calibration", "3", "--rank", "2", "--batch-size", "3"],
        "audit": ["--plan", str(plan), "--details"],
    }

    with pytest.raises(SystemExit) as error:
        main([command, *design[command], *files])
    output = capsys.readouterr()
    assert error.value.code == 2 and output.out == ""
    assert str(cal) in output.err and str(batch) in output.err
    assert "same file" in output.err and "held-out batch" in output.err


@pytest.mark.parametrize("command,option,first,second", [
    ("check", "--alpha", "0.01", "0.000001"),
    ("check", "--alpha", "0.05", "0.05"),
    ("check", "--coverage", "0.85", "0.9"),
    ("check", "--windows", "3,5", "4,7"),
    ("plan", "--rank", "35", "36"),
    ("plan", "--alarm-rule", "count", "product"),
])
def test_cli_rejects_repeated_design_options(
    capsys: pytest.CaptureFixture[str], command: str, option: str, first: str, second: str,
) -> None:
    if command == "check":
        args = ["--calibration", str(EXAMPLES / "calibration.csv"),
                "--batch", str(EXAMPLES / "clustered.csv")]
        if option != "--coverage":
            args.extend(["--coverage", "0.9"])
    else:
        args = ["--n-calibration", "39", "--batch-size", "40"]
        if option != "--rank":
            args.extend(["--rank", "36"])

    with pytest.raises(SystemExit) as error:
        main([command, *args, option, first, f"{option}={second}"])
    output = capsys.readouterr()
    assert error.value.code == 2 and output.out == ""
    assert option in output.err and "more than once" in output.err
    assert repr(first) in output.err and repr(second) in output.err


def test_check_matches_the_saved_plan_when_given_the_same_windows(
    capsys: pytest.CaptureFixture[str],
) -> None:
    files = ["--calibration", str(EXAMPLES / "calibration.csv"), "--batch", str(EXAMPLES / "clustered.csv")]
    assert main(["audit", "--plan", str(EXAMPLES / "plan.json"), *files, "--json"]) == 1
    planned = json.loads(capsys.readouterr().out)
    assert main(["check", *files, "--coverage", "0.9", "--windows", "4,7", "--json"]) == 1
    direct = json.loads(capsys.readouterr().out)
    assert direct["plan"]["rank"] == planned["plan"]["rank"] == 36
    assert direct["p_values"] == planned["p_values"]
    assert direct["alert"] is True


def test_check_chooses_windows_from_the_batch_length_alone(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    batch = tmp_path / "batch.csv"
    write_scores(batch, [0] * 200)
    assert main(["check", "--calibration", str(EXAMPLES / "calibration.csv"),
                 "--batch", str(batch), "--coverage", "0.9", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["plan"]["windows"] == [4, 7]
    assert report["alert"] is False


def test_check_alert_status_and_default_report(capsys: pytest.CaptureFixture[str]) -> None:
    args = ["check", "--calibration", str(EXAMPLES / "calibration.csv"), "--coverage", "0.9"]
    batch = EXAMPLES / "clustered.csv"
    assert main(args + ["--batch", str(batch)]) == 1
    report = capsys.readouterr().out.splitlines()
    assert report[0].startswith("ALERT: Count and clustering p = 4.429639e-05")
    assert str(batch) in report[0]
    assert "Windows checked: 4, 7 rows." in report
    assert "Strongest window: rows 13–19, 6 misses." in report
    assert not any("iid" in line or "diagnostic" in line or "Cutoff score" in line for line in report)
    assert main(args + ["--batch", str(EXAMPLES / "dispersed.csv")]) == 0
    assert capsys.readouterr().out.startswith("No alert:")


def test_check_defaults_to_the_only_window_for_a_single_row(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    calibration, batch = tmp_path / "cal.csv", tmp_path / "batch.csv"
    write_scores(calibration, [0])
    write_scores(batch, [1])

    assert main(["check", "--calibration", str(calibration), "--batch", str(batch),
                 "--coverage", "0.5", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["plan"]["windows"] == [1]
    assert report["miss_positions"] == [1]
    assert report["p_values"]["scan"]["exact"] == "1"
    assert report["p_values"]["product"]["exact"] == "1/2"


def test_check_reports_infinite_coverage_as_an_input_error(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as error:
        main(["check", "--calibration", str(EXAMPLES / "calibration.csv"),
              "--batch", str(EXAMPLES / "dispersed.csv"), "--coverage", "Infinity"])
    assert error.value.code == 2
    assert "coverage must be a decimal such as 0.9" in capsys.readouterr().err


def test_check_reports_too_few_calibration_scores(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["check", "--calibration", str(EXAMPLES / "calibration.csv"),
              "--batch", str(EXAMPLES / "dispersed.csv"), "--coverage", "0.99"])
    assert "At least 99 are needed" in capsys.readouterr().err
