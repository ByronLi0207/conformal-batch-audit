"""Measure exact-table build and cached evaluation in fresh, bounded processes."""

import argparse
import json
import platform
import resource
import signal
import statistics
import subprocess
import sys
import time
from pathlib import Path

from conformal_batch_audit import AuditPlan, ExactAudit


OUTPUT_DIR = Path(__file__).resolve().parents[1] / "_build"
DESIGNS = tuple(
    (m, windows)
    for m in (40, 200, 1000)
    for windows in ((4, 7), (4, 7, 14))
) + ((1500, (1,)), (1500, (1500,)), (1500, (1, 1500)))
REPEATS = 100


class BenchmarkTimeout(Exception):
    """The worker hit a prespecified wall-clock budget."""


def on_timeout(_signum, _frame):
    raise BenchmarkTimeout()


def peak_rss_mib():
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # Darwin reports bytes. Linux reports KiB.
    divisor = 1024 ** 2 if sys.platform == "darwin" else 1024
    return rss / divisor


def measure(m, windows, time_limit):
    signal.signal(signal.SIGALRM, on_timeout)
    started = time.perf_counter()
    detail = ""
    latency = None
    signal.setitimer(signal.ITIMER_REAL, time_limit)
    try:
        auditor = ExactAudit(AuditPlan(39, 36, m, tuple(windows)))
        elapsed = time.perf_counter() - started
        # A fixed roughly one-in-ten miss pattern. Timing excludes data input.
        word = tuple(int(position % 10 == 3) for position in range(m))
        samples = []
        for _ in range(REPEATS):
            before = time.perf_counter_ns()
            auditor.evaluate(word)
            samples.append((time.perf_counter_ns() - before) / 1_000_000)
        latency = statistics.median(samples)
        status = "complete"
    except BenchmarkTimeout:
        elapsed = time.perf_counter() - started
        status = "timeout"
        detail = "Worker reached the per-design wall-clock budget."
    except ValueError as error:
        elapsed = time.perf_counter() - started
        if "exact-workspace budget" not in str(error):
            raise
        status = "workspace_limit"
        detail = str(error)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
    return {
        "batch_size": m,
        "windows": windows,
        "status": status,
        "elapsed_seconds": round(elapsed, 6),
        "warm_median_milliseconds": None if latency is None else round(latency, 6),
        "peak_rss_mib": round(peak_rss_mib(), 3),
        "detail": detail,
    }


def render_table(result):
    lines = [
        "# Scale benchmark",
        "",
        "Each row used a fresh worker, the same calibration design, and a deterministic",
        "roughly one-in-ten miss pattern. Warm evaluation reuses the exact null table.",
        f"The timer covers table construction and {result['warm_repetitions']} warm",
        f"evaluations per completed design. Each worker had a {result['wall_budget_seconds']}-second",
        "wall budget. Peak memory is the worker's full resident-set high-water mark.",
        "",
        f"Runtime: Python {result['python_version']}, {result['platform']}.",
        "",
        "| Batch size | Window widths | Status | Build or time to stop (s) | "
        "Warm median audit (ms) | Peak RSS (MiB) |",
        "| ---: | --- | --- | ---: | ---: | ---: |",
    ]
    names = {
        "complete": "Complete",
        "timeout": "Time budget",
        "workspace_limit": "Workspace guard",
        "worker_unresponsive": "Worker timeout",
    }
    for row in result["designs"]:
        windows = ", ".join(map(str, row["windows"]))
        elapsed = f"{row['elapsed_seconds']:.3f}"
        warm = row["warm_median_milliseconds"]
        warm_text = f"{warm:.3f}" if warm is not None else "—"
        rss = row["peak_rss_mib"]
        rss_text = f"{rss:.1f}" if rss is not None else "—"
        lines.append(
            f"| {row['batch_size']} | {windows} | {names[row['status']]} | {elapsed} | "
            f"{warm_text} | {rss_text} |"
        )
    lines.extend([
        "",
        "Incomplete rows record the time to stop. A workspace guard rejects a design",
        "whose full packed suffix table would exceed the modeled memory budget.",
        "Timing and RSS depend on the machine and load.",
        "",
    ])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=float, default=30.0, help="wall seconds per design")
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    parser.add_argument("--worker", nargs="+", type=int, metavar="VALUE", help=argparse.SUPPRESS)
    options = parser.parse_args()
    if options.seconds <= 0:
        parser.error("--seconds must be positive")
    if options.worker:
        m, *windows = options.worker
        print(json.dumps(measure(m, windows, options.seconds)))
        return
    result = {
        "calibration_size": 39,
        "calibration_rank": 36,
        "wall_budget_seconds": options.seconds,
        "warm_repetitions": REPEATS,
        "python_version": platform.python_version(),
        "platform": f"{platform.system()} {platform.machine()}",
        "designs": [],
    }
    for m, windows in DESIGNS:
        command = [
            sys.executable, str(Path(__file__).resolve()), "--seconds", str(options.seconds),
            "--worker", str(m), *map(str, windows),
        ]
        try:
            worker = subprocess.run(command, check=True, capture_output=True, text=True,
                                    timeout=options.seconds + 5)
            row = json.loads(worker.stdout)
        except subprocess.TimeoutExpired:
            row = {
                "batch_size": m,
                "windows": list(windows),
                "status": "worker_unresponsive",
                "elapsed_seconds": options.seconds + 5,
                "warm_median_milliseconds": None,
                "peak_rss_mib": None,
                "detail": "Parent stopped a worker that did not report before its deadline.",
            }
        result["designs"].append(row)
        print(f"n={m}, windows={windows}: {row['status']}, "
              f"{row['elapsed_seconds']:.3f} s", flush=True)
    options.output_dir.mkdir(parents=True, exist_ok=True)
    (options.output_dir / "benchmark.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    (options.output_dir / "benchmark.md").write_text(render_table(result), encoding="utf-8")


if __name__ == "__main__":
    main()
