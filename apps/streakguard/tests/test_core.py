import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from streakguard.core import (ProjectConfig, analyze_all, analyze_project,
                              load_checkins, load_configs, parse_timestamp)

NOW = datetime(2026, 12, 16, 2, 0, tzinfo=timezone.utc)  # 09:00 WIB


class TestTimezoneStreak(unittest.TestCase):
    def test_morning_wib_checkins_form_a_seven_day_streak(self):
        # 06:30 WIB daily = 23:30 UTC the day before; one late-night
        # check-in at 23:41 WIB. Counting UTC days breaks this streak.
        cfg = ProjectConfig("Loqua", "Asia/Jakarta", 300, 7, 1000)
        stamps = [parse_timestamp(s) for s in [
            "2026-12-08T23:30:00Z", "2026-12-09T23:30:00Z",
            "2026-12-10T23:30:00Z", "2026-12-11T23:30:00Z",
            "2026-12-12T23:30:00Z", "2026-12-13T23:30:00Z",
            "2026-12-15T16:41:00Z",
        ]]
        report = analyze_project(cfg, stamps, NOW)
        self.assertEqual(report.best_streak, 7)
        self.assertTrue(report.bonus_reached)
        self.assertEqual(report.points_earned, 3100)
        self.assertEqual(report.missed_days, [])

    def test_missed_day_is_named(self):
        cfg = ProjectConfig("PushChain", "UTC", 100, 7, 500)
        stamps = [parse_timestamp(s) for s in [
            "2026-12-13T02:00:00Z", "2026-12-14T02:00:00Z",
            "2026-12-16T02:00:00Z",
        ]]
        report = analyze_project(cfg, stamps, NOW)
        self.assertEqual(report.missed_days, ["2026-12-15"])
        self.assertEqual(report.best_streak, 2)

    def test_at_risk_when_not_checked_in_today(self):
        cfg = ProjectConfig("SimpleChain", "Asia/Jakarta", 60, 3, 50)
        stamps = [parse_timestamp("2026-12-15T00:43:00Z")]  # 15 Dec WIB
        report = analyze_project(cfg, stamps, NOW)
        self.assertEqual(report.verdict, "at_risk")
        self.assertFalse(report.checked_in_today)
        self.assertGreater(report.hours_until_reset, 0)

    def test_broken_when_last_checkin_is_old(self):
        cfg = ProjectConfig("Old", "UTC", 10, 7, 0)
        stamps = [parse_timestamp("2026-12-10T02:00:00Z")]
        report = analyze_project(cfg, stamps, NOW)
        self.assertEqual(report.verdict, "broken")
        self.assertEqual(report.current_streak, 0)

    def test_no_data(self):
        cfg = ProjectConfig("Empty", "UTC", 10, 7, 0)
        report = analyze_project(cfg, [], NOW)
        self.assertEqual(report.verdict, "no_data")

    def test_example_files_end_to_end(self):
        root = Path(__file__).parent.parent
        report = analyze_all(
            load_configs(root / "examples/projects.json"),
            load_checkins(root / "examples/checkins.csv"),
            NOW,
        )
        by_name = {p["name"]: p for p in report["projects"]}
        self.assertEqual(by_name["Loqua"]["points_earned"], 3100)
        self.assertEqual(by_name["PushChain"]["missed_days"],
                         ["2026-12-15"])
        self.assertEqual(by_name["SimpleChain"]["verdict"], "at_risk")
        self.assertEqual(report["unknown_projects_in_log"], [])


if __name__ == "__main__":
    unittest.main()
