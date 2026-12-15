"""Deterministic streak-risk analysis.

The model never computes dates. Every number in a StreakGuard report comes
from this module, so a judge can reproduce it without a model at all.
"""
from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo


@dataclass
class ProjectConfig:
    name: str
    timezone: str = "Asia/Jakarta"
    daily_points: int = 0
    bonus_streak_days: int = 7
    bonus_points: int = 0


@dataclass
class ProjectReport:
    name: str
    timezone: str
    checkin_days: list[str] = field(default_factory=list)
    total_checkins: int = 0
    current_streak: int = 0
    best_streak: int = 0
    missed_days: list[str] = field(default_factory=list)
    points_earned: int = 0
    bonus_reached: bool = False
    checked_in_today: bool = False
    hours_until_reset: float = 0.0
    verdict: str = "unknown"  # safe | at_risk | broken | no_data
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "timezone": self.timezone,
            "checkin_days": self.checkin_days,
            "total_checkins": self.total_checkins,
            "current_streak": self.current_streak,
            "best_streak": self.best_streak,
            "missed_days": self.missed_days,
            "points_earned": self.points_earned,
            "bonus_reached": self.bonus_reached,
            "checked_in_today": self.checked_in_today,
            "hours_until_reset": round(self.hours_until_reset, 2),
            "verdict": self.verdict,
            "reasons": self.reasons,
        }


def parse_timestamp(raw: str) -> datetime:
    """Parse an ISO-8601 timestamp; naive values are treated as UTC."""
    text = raw.strip().replace("Z", "+00:00")
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def load_configs(path: str | Path) -> dict[str, ProjectConfig]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    configs: dict[str, ProjectConfig] = {}
    for entry in data["projects"]:
        cfg = ProjectConfig(
            name=entry["name"],
            timezone=entry.get("timezone", "Asia/Jakarta"),
            daily_points=int(entry.get("daily_points", 0)),
            bonus_streak_days=int(entry.get("bonus_streak_days", 7)),
            bonus_points=int(entry.get("bonus_points", 0)),
        )
        configs[cfg.name] = cfg
    return configs


def load_checkins(path: str | Path) -> list[tuple[str, datetime]]:
    rows: list[tuple[str, datetime]] = []
    with Path(path).open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None or "project" not in reader.fieldnames \
                or "timestamp" not in reader.fieldnames:
            raise ValueError("CSV must have 'project' and 'timestamp' columns")
        for line_no, row in enumerate(reader, start=2):
            project = (row.get("project") or "").strip()
            raw_ts = (row.get("timestamp") or "").strip()
            if not project and not raw_ts:
                continue
            if not project or not raw_ts:
                raise ValueError(f"line {line_no}: missing project or timestamp")
            rows.append((project, parse_timestamp(raw_ts)))
    return rows


def analyze_project(
    cfg: ProjectConfig,
    timestamps: list[datetime],
    now: datetime,
) -> ProjectReport:
    tz = ZoneInfo(cfg.timezone)
    local_now = now.astimezone(tz)
    today = local_now.date()
    report = ProjectReport(name=cfg.name, timezone=cfg.timezone)

    # The day boundary that matters is the project's local day, not UTC.
    # A 06:30 WIB check-in is still "yesterday" in UTC; counting UTC days
    # silently breaks streaks. This is the bug StreakGuard exists to catch.
    days = sorted({ts.astimezone(tz).date() for ts in timestamps})
    report.checkin_days = [d.isoformat() for d in days]
    report.total_checkins = len(timestamps)
    report.checked_in_today = today in days

    next_reset = datetime.combine(today + timedelta(days=1),
                                  datetime.min.time(), tzinfo=tz)
    report.hours_until_reset = (next_reset - local_now).total_seconds() / 3600

    if not days:
        report.verdict = "no_data"
        report.reasons.append("no check-ins recorded for this project")
        return report

    streak = best = 1
    missed: list[str] = []
    for prev, cur in zip(days, days[1:]):
        gap = (cur - prev).days
        if gap == 1:
            streak += 1
        else:
            for i in range(1, gap):
                missed.append((prev + timedelta(days=i)).isoformat())
            streak = 1
        best = max(best, streak)
    report.best_streak = best
    report.missed_days = missed

    last = days[-1]
    if last == today:
        report.current_streak = streak
    elif last == today - timedelta(days=1):
        report.current_streak = streak
    else:
        report.current_streak = 0

    report.bonus_reached = best >= cfg.bonus_streak_days
    report.points_earned = len(days) * cfg.daily_points + (
        cfg.bonus_points if report.bonus_reached else 0)

    if report.current_streak == 0:
        report.verdict = "broken"
        report.reasons.append(
            f"last check-in {last.isoformat()}, streak already reset")
    elif report.checked_in_today:
        report.verdict = "safe"
        report.reasons.append(
            f"checked in today, streak {report.current_streak} day(s)")
    elif report.hours_until_reset <= 6:
        report.verdict = "at_risk"
        report.reasons.append(
            f"not checked in today and only "
            f"{report.hours_until_reset:.1f}h until local reset")
    else:
        report.verdict = "at_risk"
        report.reasons.append("not checked in today yet")
    if missed:
        report.reasons.append(
            f"{len(missed)} missed day(s) in history: {', '.join(missed)}")
    if cfg.bonus_points and not report.bonus_reached:
        remaining = cfg.bonus_streak_days - report.current_streak
        if remaining > 0:
            report.reasons.append(
                f"{remaining} more consecutive day(s) to the "
                f"{cfg.bonus_points}-point streak bonus")
    return report


def analyze_all(
    configs: dict[str, ProjectConfig],
    checkins: list[tuple[str, datetime]],
    now: datetime | None = None,
) -> dict:
    now = now or datetime.now(timezone.utc)
    by_project: dict[str, list[datetime]] = {name: [] for name in configs}
    unknown: set[str] = set()
    for project, ts in checkins:
        if project in by_project:
            by_project[project].append(ts)
        else:
            unknown.add(project)
    reports = [
        analyze_project(cfg, by_project[name], now).to_dict()
        for name, cfg in configs.items()
    ]
    return {
        "generated_at": now.astimezone(timezone.utc).isoformat(),
        "projects": reports,
        "unknown_projects_in_log": sorted(unknown),
        "summary": {
            "safe": sum(1 for r in reports if r["verdict"] == "safe"),
            "at_risk": sum(1 for r in reports if r["verdict"] == "at_risk"),
            "broken": sum(1 for r in reports if r["verdict"] == "broken"),
            "no_data": sum(1 for r in reports if r["verdict"] == "no_data"),
        },
    }
