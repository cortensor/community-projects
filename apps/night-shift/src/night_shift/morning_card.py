"""Morning chart card: a PNG with the last 24 hours, posted to the channel after the report."""

from __future__ import annotations

import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
from PIL import Image, ImageDraw, ImageFont

from night_shift.charts import axis_ticks, window_points
from night_shift.config import NightShiftConfig
from night_shift.status_page import collect_status_data
from night_shift.storage import get_last_report
from night_shift.telegram import TelegramDeliveryResult, send_telegram_photo

CARD_W, CARD_H = 1200, 675
CARDS_FILE = "morning-cards.jsonl"
INK = (22, 26, 29)
MUTED = (86, 96, 106)
ACCENT = (17, 75, 60)
BAD = (155, 28, 28)
GRID = (228, 224, 214)
BG = (247, 246, 242)
PANEL = (255, 255, 255)
DEPLOY = (183, 121, 31)


def _font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    names = ("DejaVuSans-Bold.ttf", "arialbd.ttf") if bold else ("DejaVuSans.ttf", "arial.ttf")
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def _fmt(value: float) -> str:
    return f"{value:,.0f}" if abs(value) >= 10 else f"{value:.1f}"


def _line_panel(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    points: list[tuple[datetime, float]],
    *,
    title: str,
    unit: str,
    start: datetime,
    end: datetime,
    marks: list[datetime],
) -> None:
    x0, y0, x1, y1 = box
    draw.rectangle(box, fill=PANEL, outline=GRID)
    draw.text((x0 + 16, y0 + 12), title, font=_font(22, bold=True), fill=INK)
    if len(points) < 2:
        draw.text((x0 + 16, y0 + 50), "Not enough samples yet.", font=_font(18), fill=MUTED)
        return
    values = [v for _, v in points]
    lo, hi = min(values), max(values)
    if hi == lo:
        hi, lo = hi + 1.0, max(0.0, lo - 1.0)
    latest = points[-1][1]
    draw.text(
        (x1 - 16, y0 + 14),
        f"now {_fmt(latest)} {unit} · 24 h range {_fmt(min(values))} to {_fmt(max(values))}",
        font=_font(18),
        fill=MUTED,
        anchor="ra",
    )
    px0, py0, px1, py1 = x0 + 64, y0 + 52, x1 - 16, y1 - 34
    span = (end - start).total_seconds()

    def x(at: datetime) -> float:
        return px0 + (px1 - px0) * max(0.0, min(1.0, (at - start).total_seconds() / span))

    def y(value: float) -> float:
        return py1 - (py1 - py0) * (value - lo) / (hi - lo)

    for value, label in axis_ticks(lo, hi, _fmt):
        gy = y(value)
        draw.line((px0, gy, px1, gy), fill=GRID, width=1)
        draw.text((px0 - 8, gy), label, font=_font(15), fill=MUTED, anchor="rm")
    for hours in (0, 6, 12, 18, 24):
        at = start + timedelta(hours=hours)
        draw.text((x(at), py1 + 8), at.strftime("%H:%M"), font=_font(15), fill=MUTED, anchor="ma")
    for at in marks:
        if start <= at <= end:
            draw.line((x(at), py0, x(at), py1), fill=DEPLOY, width=2)
    segment: list[tuple[float, float]] = []
    prev: datetime | None = None
    for at, value in points:
        if prev is not None and (at - prev).total_seconds() > 3600 and len(segment) > 1:
            draw.line(segment, fill=ACCENT, width=3)
            segment = []
        segment.append((x(at), y(value)))
        prev = at
    if len(segment) > 1:
        draw.line(segment, fill=ACCENT, width=3)
    lx, ly = segment[-1]
    draw.ellipse((lx - 5, ly - 5, lx + 5, ly + 5), fill=ACCENT)


def render_morning_card(status: dict[str, Any], *, report_date: str, now: datetime) -> bytes:
    """1200x675 PNG: run state on top, the last 24 hours of nodes and block time below."""
    img = Image.new("RGB", (CARD_W, CARD_H), BG)
    draw = ImageDraw.Draw(img)
    u = status.get("unattended") or {}
    draw.text((40, 30), "Cortensor Night Shift", font=_font(38, bold=True), fill=INK)
    draw.text((40, 80), f"Morning card · {report_date} · last 24 hours (UTC) · orange line = deploy", font=_font(20), fill=MUTED)

    up_h = float(u.get("running_hours") or 0)
    days, hours = divmod(int(round(up_h)), 24)
    restarts = u.get("automatic_restarts")
    stale = bool(u.get("stale"))
    state = f"{'NO HEARTBEAT' if stale else 'RUNNING'} · up {days} d {hours} h · {int(u.get('collection_cycles') or 0)} cycles · {'n/a' if restarts is None else restarts} crash restarts"
    draw.text((CARD_W - 40, 40), state, font=_font(22, bold=True), fill=BAD if stale else ACCENT, anchor="ra")

    probe_days = (status.get("portal_probe") or {}).get("days") or []
    probe_line = "Portal probe: not run yet"
    if probe_days:
        latest = probe_days[-1]
        parts = []
        for model, rec in sorted((latest.get("results") or {}).items()):
            if rec.get("ok"):
                parts.append(f"{model} {float(rec.get('latency_ms') or 0) / 1000:.0f} s")
            elif rec.get("timed_out"):
                parts.append(f"{model} no answer")
            else:
                parts.append(f"{model} {rec.get('error') or 'failed'}")
        probe_line = f"Portal probe {latest.get('date')}: " + " · ".join(parts)
    draw.text((40, 112), probe_line, font=_font(18), fill=MUTED)

    series = status.get("chart_series") or {}
    start = now - timedelta(hours=24)

    def last_day(key: str) -> list[tuple[datetime, float]]:
        rows = [{"collected_at": at, "metric_value": v} for at, v in series.get(key) or []]
        return window_points(rows, now=now, days=1)

    marks = []
    for raw in series.get("process_starts") or []:
        try:
            marks.append(datetime.fromisoformat(str(raw)))
        except ValueError:
            continue
    _line_panel(draw, (40, 145, CARD_W - 40, 400), last_day("active_nodes"),
                title="Active nodes (5 min)", unit="nodes", start=start, end=now, marks=marks)
    _line_panel(draw, (40, 412, CARD_W - 40, 650), last_day("block_time_s"),
                title="Average block time", unit="s", start=start, end=now, marks=marks)

    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()


def _already_sent(runs_dir: Path, report_date: str) -> bool:
    path = runs_dir / CARDS_FILE
    if not path.is_file():
        return False
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if rec.get("report_date") == report_date and rec.get("ok"):
            return True
    return False


def send_morning_card(
    config: NightShiftConfig,
    *,
    automatic_restarts: int | None = None,
    client: httpx.Client | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Post today's card once, after today's report exists. Every attempt is logged."""
    now = now or datetime.now(timezone.utc)
    report = get_last_report(config.db_path)
    today = now.date().isoformat()
    if not report or str(report.get("report_date")) != today:
        return {"ok": False, "status": "no_report_today", "report_date": today}
    if _already_sent(config.runs_dir, today):
        return {"ok": True, "status": "already_sent", "report_date": today}

    status = collect_status_data(
        db_path=config.db_path, runs_dir=config.runs_dir, automatic_restarts=automatic_restarts, now=now
    )
    png = render_morning_card(status, report_date=today, now=now)
    first_line = str(report.get("body") or "").splitlines()[0] if report.get("body") else "Night Shift"
    caption = f"{first_line} · last 24 hours of active nodes and block time"
    if config.public_status_url:
        caption += f"\nLive status: {config.public_status_url}"
    delivery: TelegramDeliveryResult = send_telegram_photo(
        png,
        caption=caption,
        bot_token=config.telegram_bot_token,
        chat_id=config.telegram_chat_id,
        client=client,
    )
    record = {
        "at": now.isoformat(),
        "report_date": today,
        "ok": delivery.ok,
        "status": delivery.status,
        "message_id": delivery.message_id,
        "error": delivery.error,
        "png_bytes": len(png),
    }
    config.runs_dir.mkdir(parents=True, exist_ok=True)
    with (config.runs_dir / CARDS_FILE).open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=True) + "\n")
    return record
