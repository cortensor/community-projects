"""Plain inline SVG line charts for the status page (no JavaScript, readable on a phone)."""

from __future__ import annotations

import html
from datetime import datetime, timedelta, timezone
from typing import Any

WIDTH = 880
HEIGHT = 190
PAD_LEFT = 56
PAD_RIGHT = 12
PAD_TOP = 14
PAD_BOTTOM = 26


def _ts(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _fmt(value: float) -> str:
    if abs(value) >= 1000:
        return f"{value:,.0f}"
    if abs(value) >= 10:
        return f"{value:.0f}"
    return f"{value:.1f}"


def axis_ticks(lo: float, hi: float, fmt=None) -> list[tuple[float, str]]:
    """Bottom, middle and top gridline values with labels that never repeat.

    A range of 18 to 19 nodes has its middle line at 18.5; whole-number labels
    printed it as "18", so the axis read 19 / 18 / 18. When rounding makes two
    labels equal, every label gets one decimal.
    """
    fmt = fmt or _fmt
    values = [lo, lo + (hi - lo) * 0.5, hi]
    labels = [fmt(v) for v in values]
    if len(set(labels)) < len(labels):
        labels = [f"{v:,.1f}" for v in values]
    return list(zip(values, labels))


def _axis_start(now: datetime, days: int, since: datetime | None) -> datetime:
    """The x axis starts at the run's first start when that is inside the window."""
    earliest = now - timedelta(days=days)
    if since is not None and earliest < since < now:
        return since
    return earliest


def window_points(
    history: list[dict[str, Any]], *, now: datetime, days: int = 7, scale: float = 1.0
) -> list[tuple[datetime, float]]:
    """(time, value) pairs from metric history rows inside the last `days` days."""
    start = now - timedelta(days=days)
    points: list[tuple[datetime, float]] = []
    for row in history:
        at = _ts(row.get("collected_at"))
        if at is None or at < start or at > now:
            continue
        try:
            points.append((at, float(row["metric_value"]) * scale))
        except (KeyError, TypeError, ValueError):
            continue
    return sorted(points)


def line_chart_svg(
    points: list[tuple[datetime, float]],
    *,
    title: str,
    unit: str,
    now: datetime,
    days: int = 7,
    marks: list[tuple[datetime, str]] | None = None,
    since: datetime | None = None,
) -> str:
    """One series over the last `days` days; each point is one collection."""
    label = html.escape(title)
    if len(points) < 2:
        return f"<figure class='chart'><figcaption>{label}</figcaption><p class='sub'>Not enough samples yet.</p></figure>"
    start = _axis_start(now, days, since)
    span = (now - start).total_seconds()
    values = [v for _, v in points]
    lo, hi = min(values), max(values)
    if hi == lo:
        hi, lo = hi + 1.0, max(0.0, lo - 1.0)
    pad = (hi - lo) * 0.08
    lo, hi = lo - pad, hi + pad
    plot_w = WIDTH - PAD_LEFT - PAD_RIGHT
    plot_h = HEIGHT - PAD_TOP - PAD_BOTTOM

    def x(at: datetime) -> float:
        return PAD_LEFT + plot_w * max(0.0, min(1.0, (at - start).total_seconds() / span))

    def y(value: float) -> float:
        return PAD_TOP + plot_h * (1.0 - (value - lo) / (hi - lo))

    # Break the line where collections stopped for more than an hour, so a gap shows as a gap.
    segments: list[list[str]] = [[]]
    prev: datetime | None = None
    for at, value in points:
        if prev is not None and (at - prev).total_seconds() > 3600:
            segments.append([])
        segments[-1].append(f"{x(at):.1f},{y(value):.1f}")
        prev = at
    lines = "".join(
        f"<polyline points='{' '.join(seg)}' fill='none' stroke='#114b3c' stroke-width='1.6' />"
        for seg in segments
        if len(seg) > 1
    )
    singles = "".join(
        f"<circle cx='{seg[0].split(',')[0]}' cy='{seg[0].split(',')[1]}' r='2' fill='#114b3c' />"
        for seg in segments
        if len(seg) == 1
    )

    grid = ""
    for value, tick_label in axis_ticks(lo, hi):
        gy = y(value)
        grid += (
            f"<line x1='{PAD_LEFT}' x2='{WIDTH - PAD_RIGHT}' y1='{gy:.1f}' y2='{gy:.1f}' stroke='#e4e0d6' />"
            f"<text x='{PAD_LEFT - 6}' y='{gy + 4:.1f}' text-anchor='end'>{html.escape(tick_label)}</text>"
        )
    day = start.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    while day <= now:
        dx = x(day)
        grid += (
            f"<line x1='{dx:.1f}' x2='{dx:.1f}' y1='{PAD_TOP}' y2='{HEIGHT - PAD_BOTTOM}' stroke='#efece4' />"
            f"<text x='{dx:.1f}' y='{HEIGHT - 8}' text-anchor='middle'>{day.strftime('%d %b')}</text>"
        )
        day += timedelta(days=1)
    for at, text in marks or []:
        if start <= at <= now:
            mx = x(at)
            grid += (
                f"<line x1='{mx:.1f}' x2='{mx:.1f}' y1='{PAD_TOP}' y2='{HEIGHT - PAD_BOTTOM}' stroke='#b7791f' stroke-dasharray='3 3' />"
                f"<title>{html.escape(text)}</title>"
            )

    last_at, last_value = points[-1]
    summary = (
        f"latest {_fmt(last_value)} {unit} · range {_fmt(min(values))}–{_fmt(max(values))} {unit} · "
        f"{len(points)} samples"
    )
    return (
        f"<figure class='chart'><figcaption>{label} <span class='sub'>{html.escape(summary)}</span></figcaption>"
        f"<svg viewBox='0 0 {WIDTH} {HEIGHT}' role='img' aria-label='{label}: {html.escape(summary)}' "
        f">{grid}{lines}{singles}"
        f"<circle cx='{x(last_at):.1f}' cy='{y(last_value):.1f}' r='3' fill='#114b3c' /></svg></figure>"
    )


def scatter_by_series_svg(
    series: dict[str, list[tuple[datetime, float | None]]],
    *,
    title: str,
    now: datetime,
    ceiling: float,
    days: int = 7,
    since: datetime | None = None,
) -> str:
    """Daily Portal latency per model: a dot per answer, a cross at the ceiling for no answer."""
    label = html.escape(title)
    if not any(series.values()):
        return f"<figure class='chart'><figcaption>{label}</figcaption><p class='sub'>No probes yet.</p></figure>"
    colors = ("#114b3c", "#2b6cb0", "#b7791f", "#805ad5")
    start = _axis_start(now, days, since)
    span = (now - start).total_seconds()
    plot_w = WIDTH - PAD_LEFT - PAD_RIGHT
    plot_h = HEIGHT - PAD_TOP - PAD_BOTTOM

    def x(at: datetime) -> float:
        return PAD_LEFT + plot_w * max(0.0, min(1.0, (at - start).total_seconds() / span))

    def y(value: float) -> float:
        return PAD_TOP + plot_h * (1.0 - min(value, ceiling) / ceiling)

    body = ""
    for frac in (0.0, 0.5, 1.0):
        value = ceiling * frac
        body += (
            f"<line x1='{PAD_LEFT}' x2='{WIDTH - PAD_RIGHT}' y1='{y(value):.1f}' y2='{y(value):.1f}' stroke='#e4e0d6' />"
            f"<text x='{PAD_LEFT - 6}' y='{y(value) + 4:.1f}' text-anchor='end'>{value:.0f} s</text>"
        )
    day = start.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    while day <= now:
        body += f"<text x='{x(day):.1f}' y='{HEIGHT - 8}' text-anchor='middle'>{day.strftime('%d %b')}</text>"
        day += timedelta(days=1)
    legend = ""
    for idx, (name, pts) in enumerate(series.items()):
        color = colors[idx % len(colors)]
        offset = (idx - 1.5) * 7
        for at, value in pts:
            if not start <= at <= now:
                continue
            cx = x(at) + offset
            if value is None:
                cy = y(ceiling)
                body += (
                    f"<path d='M{cx - 4:.1f},{cy - 4:.1f} L{cx + 4:.1f},{cy + 4:.1f} M{cx - 4:.1f},{cy + 4:.1f} "
                    f"L{cx + 4:.1f},{cy - 4:.1f}' stroke='{color}' stroke-width='2' />"
                )
            else:
                body += f"<circle cx='{cx:.1f}' cy='{y(value):.1f}' r='4' fill='{color}' />"
        legend += f"<span class='key' style='--c:{color}'>{html.escape(name)}</span>"
    return (
        f"<figure class='chart'><figcaption>{label} <span class='sub'>dot = answered, × = no answer</span>"
        f"<span class='legend'>{legend}</span></figcaption>"
        f"<svg viewBox='0 0 {WIDTH} {HEIGHT}' role='img' aria-label='{label}'>{body}</svg></figure>"
    )
