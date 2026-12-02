"""Regression checks for the fixed weather replay."""

import math
import unittest
from datetime import date, timedelta
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

from validation import weather


class WeatherTests(unittest.TestCase):
    def test_heat_event_plan_has_a_source_and_pre_event_fit(self) -> None:
        plan = weather.SeasonPlan.read(Path(weather.__file__).with_name("weather_event_plan.json"))
        self.assertEqual(plan.audit_start, date(2021, 6, 25))
        self.assertEqual(plan.audit_end, date(2021, 8, 3))
        self.assertEqual(plan.calibration_end + timedelta(days=1), plan.audit_start)
        self.assertEqual(len(plan.dates("audit")), 40)
        self.assertEqual(plan.windows, (4, 7))
        self.assertIn("extreme_heat_death_review_panel_report.pdf", plan.event_source)

    def test_event_replay_has_the_exact_scan_tail_for_four_consecutive_misses(self) -> None:
        source = Path(weather.__file__).parent
        plan = weather.SeasonPlan.read(source / "weather_event_plan.json")
        snapshot = (source / "weather_snapshot.csv").read_bytes()
        summary, rows = weather.replay(plan, snapshot, sha256(snapshot).hexdigest())
        audit = summary["audit"]
        self.assertEqual([index for index, row in enumerate(rows, start=1) if row.miss], [2, 3, 4, 5])
        self.assertEqual(audit["miss_count"], 4)
        self.assertEqual(audit["product_cutoff_status"], "all")
        # A four-day window containing all four misses must be a run of four.
        # No seven-day window has a local tail as small. There are m-3 such runs.
        expected = Fraction(len(rows) - 3, math.comb(len(rows), 4))
        self.assertEqual(audit["exact_p_value_ranges"]["scan"], [str(expected), str(expected)])
        self.assertIn("Event selection and daily dependence make the p-values descriptive.", weather.render_report(summary, rows))

    def test_source_keeps_daily_flags_and_missing_values(self) -> None:
        source = '"Date/Time","Max Temp (°C)","Max Temp Flag"\n2024-02-28,10.2,E\n2024-02-29,,M\n'
        rows = weather.parse_source(source, 2024)
        self.assertEqual(rows[date(2024, 2, 28)], ("10.2", "E"))
        self.assertEqual(rows[date(2024, 2, 29)], ("", "M"))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            weather.parse_source(source + "2024-02-28,10.2,\n", 2024)

    def test_harmonic_fit_reconstructs_known_cycle_and_calendar_alignment(self) -> None:
        start = date(2019, 1, 1)
        days = [start + timedelta(days=i) for i in range(370)]
        coefs = (11.0, 2.0, -3.0, 0.4, 1.1)
        rows = [(d, math.fsum(x * c for x, c in zip(weather.basis(d, 2000, 2), coefs))) for d in days]
        fitted = weather.fit_harmonics(rows, 2000, 2)
        for got, expected in zip(fitted, coefs):
            self.assertAlmostEqual(got, expected, places=10)
        self.assertEqual(weather.basis(date(2019, 3, 1), 2000, 2), weather.basis(date(2020, 3, 1), 2000, 2))

    def test_never_bridges_a_missing_day_for_lag_one(self) -> None:
        start = date(2024, 1, 1)
        rows = [(start + timedelta(days=d), y) for d, y in [(0, 1.0), (1, 2.0), (3, 10.0), (4, 4.0)]]
        result, pairs = weather.lag_one(rows)
        self.assertEqual(pairs, 2)
        self.assertAlmostEqual(result, 1.0)


    def test_missing_audit_positions_are_enumerated_without_reordering(self) -> None:
        self.assertEqual(
            list(weather.complete_words((None, 0, 1, None))),
            [(0, 0, 1, 0), (0, 0, 1, 1), (1, 0, 1, 0), (1, 0, 1, 1)],
        )

    def test_nominal_target_converts_to_rank_after_missing_calibration(self) -> None:
        target = Fraction(9, 10)
        self.assertEqual(weather.coverage_rank(39, target), 36)
        self.assertEqual(weather.coverage_rank(34, target), 32)

if __name__ == "__main__":
    unittest.main()
