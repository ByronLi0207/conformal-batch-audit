import csv
import json
from pathlib import Path
import shutil
import subprocess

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


def test_plan_emits_explicit_frozen_design(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["plan", "--n-calibration", "4", "--rank", "3", "--batch-size", "5",
                 "--windows", "2,4", "--alpha", ".05", "--tie-seed", "1"]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "n_calibration": 4, "rank": 3, "batch_size": 5, "windows": [2, 4],
        "alpha": "1/20", "tie_seed": "0x1",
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


def run_audit(plan: Path, cal: Path, batch: Path, *, as_json: bool = True) -> int:
    args = ["audit", "--plan", str(plan), "--calibration", str(cal), "--batch", str(batch)]
    return main(args + (["--json"] if as_json else []))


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
    assert run_audit(plan, cal, batch) == 0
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
    assert run_audit(plan, cal, batch) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["tie_mode"] == "replay"
    assert report["tie_seed_used"] == report["plan"]["tie_seed"] == "0x0"
    assert report["exact_product_size"] is None
    assert report["miss_count"] == 40

    assert run_audit(plan, cal, batch, as_json=False) == 0
    text = capsys.readouterr().out
    assert "Replay only" in text
    assert "false-alarm guarantee" in text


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
