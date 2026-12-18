from __future__ import annotations

import base64
import html
import json
import re
from pathlib import Path
from typing import Any

from solguard.renderer import _build_deterministic_narrative, _fmt_pool_usd


PROJECT_ROOT = Path(__file__).resolve().parent.parent

FALLBACK_SVG = """
<svg viewBox="0 0 120 120" width="76" height="76" aria-label="SolGuard Minion" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <linearGradient id="danaGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#14F195"/>
      <stop offset="55%" stop-color="#38BDF8"/>
      <stop offset="100%" stop-color="#9945FF"/>
    </linearGradient>
  </defs>
  <circle cx="60" cy="60" r="56" fill="#0F172A" stroke="url(#danaGrad)" stroke-width="3"/>
  <path d="M30 58 C30 34, 90 34, 90 58 C90 72, 80 78, 60 78 C40 78, 30 72, 30 58 Z" fill="url(#danaGrad)"/>
  <circle cx="48" cy="56" r="6" fill="#0F172A"/><circle cx="72" cy="56" r="6" fill="#0F172A"/>
  <path d="M53 66 Q60 71 67 66" fill="none" stroke="#0F172A" stroke-width="2.5" stroke-linecap="round"/>
</svg>
"""


def get_mascot_html(size: int = 84) -> str:
    """Loads assets/dana_mascot.(png|jpg|jpeg|webp) as an inline Base64 circular avatar."""
    assets_dir = PROJECT_ROOT / "assets"
    if assets_dir.exists():
        for ext, mime in ((".png", "image/png"), (".jpg", "image/jpeg"), (".jpeg", "image/jpeg"), (".webp", "image/webp")):
            p = assets_dir / f"dana_mascot{ext}"
            if p.exists():
                b64 = base64.b64encode(p.read_bytes()).decode("ascii")
                return (
                    f'<img src="data:{mime};base64,{b64}" alt="SolGuard Minion" width="{size}" height="{size}" '
                    f'style="border-radius:50%;object-fit:cover;border:2.5px solid #14F195;'
                    f'box-shadow:0 0 18px rgba(153,69,255,0.35);flex-shrink:0;" />'
                )
    return FALLBACK_SVG


def _fmt_short_usd(val: float) -> str:
    if abs(val) < 1e-9:
        return "$0"
    if val >= 1_000_000_000:
        return f"${val / 1_000_000_000:.2f}B"
    if val >= 1_000_000:
        return f"${val / 1_000_000:.2f}M"
    if val >= 1_000:
        return f"${val / 1_000:.1f}K"
    if val >= 1:
        return f"${val:.2f}"
    return f"${val:.5f}"


def _fact_display(ledger: dict[str, Any], substr: str) -> str:
    for f in ledger.get("facts", []):
        if substr in f["label"].lower():
            return str(f["display"])
    return "N/A"


def _render_volume_bar_svg(series: list[dict[str, Any]], symbol: str, is_global: bool = False) -> str:
    if len(series) < 2:
        return ""
    w, h = 920, 255
    pl, pr, pt, pb = 72, 20, 26, 38
    pw, ph = w - pl - pr, h - pt - pb
    max_v = max((float(d.get("volume_usd") or 0.0) for d in series), default=0.0)
    if max_v <= 0:
        return ""

    n = len(series)
    slot = pw / n
    bar_w = max(7.0, slot * 0.68)

    grid_lines = []
    for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
        y = pt + ph - frac * ph
        lbl = _fmt_short_usd(max_v * frac)
        grid_lines.append(
            f'<line x1="{pl}" y1="{y:.1f}" x2="{w - pr}" y2="{y:.1f}" stroke="#1F2937" stroke-width="1"/>'
            f'<text x="{pl - 8}" y="{y + 4:.1f}" text-anchor="end" fill="#9CA3AF" font-size="11">{html.escape(lbl)}</text>'
        )

    bars = []
    hits = []
    x_labels = []
    step = max(1, n // 6)
    for idx, d in enumerate(series):
        v = float(d.get("volume_usd") or 0.0)
        close_p = float(d.get("close") or 0.0)
        bh = (v / max_v) * ph
        col_x = pl + idx * slot
        x = col_x + (slot - bar_w) / 2.0
        y = pt + ph - bh
        bid = f"vbar-{idx}"
        vol_str = _fmt_pool_usd(v)
        close_str = _fmt_short_usd(close_p)

        bars.append(
            f'<rect id="{bid}" class="vbar" x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{max(bh, 2.0):.1f}" rx="3" fill="#2563EB"/>'
        )
        hits.append(
            f'<rect class="vhit" x="{col_x:.1f}" y="{pt}" width="{slot:.1f}" height="{ph}" fill="transparent" '
            f'data-bar="{bid}" data-title="{html.escape(d["date"])}" '
            f'data-body="{html.escape(f"Volume: {vol_str}|Close: {close_str}")}"/>'
        )
        if idx % step == 0 or idx == n - 1:
            x_labels.append(
                f'<text x="{x + bar_w / 2:.1f}" y="{h - 14}" text-anchor="middle" fill="#9CA3AF" font-size="11">{html.escape(d["date"][5:])}</text>'
            )

    chart_title = f"{symbol} {'Global Daily Volume (CEX+DEX)' if is_global else 'Daily DEX Volume'} ({n}d)"
    sub = f"Interactive · Hover or tap bars · CoinGecko {'Market Chart' if is_global else 'OHLCV'}"
    return (
        f'<div class="chart-box">'
        f'<div class="chart-head"><span>{html.escape(chart_title)}</span><span class="chart-sub">{html.escape(sub)}</span></div>'
        f'<svg class="dana-svg" viewBox="0 0 {w} {h}" width="100%" height="auto" xmlns="http://www.w3.org/2000/svg">'
        f"{''.join(grid_lines)}"
        f'<text x="{w / 2:.0f}" y="{pt + ph / 2:.0f}" text-anchor="middle" fill="rgba(148,163,184,0.10)" font-size="26" font-weight="800">Dana · CoinGecko</text>'
        f"{''.join(bars)}"
        f"{''.join(hits)}"
        f"{''.join(x_labels)}"
        f"</svg></div>"
    )


def _render_price_line_svg(series: list[dict[str, Any]], symbol: str) -> str:
    if len(series) < 2:
        return ""
    w, h = 920, 235
    pl, pr, pt, pb = 76, 20, 24, 36
    pw, ph = w - pl - pr, h - pt - pb
    closes = [float(d["close"]) for d in series]
    min_p, max_p = min(closes), max(closes)
    span = max(max_p - min_p, max_p * 0.02, 1e-9)
    lo = max(0.0, min_p - span * 0.08)
    hi = max_p + span * 0.08
    rng = max(hi - lo, 1e-9)

    n = len(series)
    pts: list[tuple[float, float, dict[str, Any]]] = []
    for idx, d in enumerate(series):
        x = pl + (idx / (n - 1)) * pw
        y = pt + ph - ((float(d["close"]) - lo) / rng) * ph
        pts.append((x, y, d))

    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y, _ in pts)
    area = f"{pl:.1f},{pt + ph:.1f} {poly} {pts[-1][0]:.1f},{pt + ph:.1f}"

    grid_lines = []
    for frac in (0.0, 0.5, 1.0):
        y = pt + ph - frac * ph
        lbl = _fmt_short_usd(lo + rng * frac)
        grid_lines.append(
            f'<line x1="{pl}" y1="{y:.1f}" x2="{w - pr}" y2="{y:.1f}" stroke="#1F2937" stroke-width="1"/>'
            f'<text x="{pl - 8}" y="{y + 4:.1f}" text-anchor="end" fill="#9CA3AF" font-size="11">{html.escape(lbl)}</text>'
        )

    dots = []
    hits = []
    x_labels = []
    step = max(1, n // 6)
    col_w = pw / max(n - 1, 1)

    for idx, (x, y, d) in enumerate(pts):
        close_v = float(d["close"])
        high_v = float(d["high"])
        low_v = float(d["low"])
        prev_v = float(series[idx - 1]["close"]) if idx > 0 else close_v
        chg_pct = ((close_v - prev_v) / prev_v * 100.0) if (idx > 0 and prev_v > 0) else 0.0
        chg_str = f"{chg_pct:+.2f}%" if idx > 0 else "—"

        body_parts = [f"Close: {_fmt_short_usd(close_v)}", f"Day Change: {chg_str}"]
        if abs(high_v - low_v) > 1e-9:
            body_parts.append(f"High: {_fmt_short_usd(high_v)}")
            body_parts.append(f"Low: {_fmt_short_usd(low_v)}")
        body_str = "|".join(body_parts)

        dots.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.2" fill="#14F195" stroke="#0B1120" stroke-width="1"/>')
        hx = max(pl, x - col_w / 2.0)
        hw = min(w - pr, x + col_w / 2.0) - hx
        hits.append(
            f'<rect class="phit" x="{hx:.1f}" y="{pt}" width="{max(hw, 6.0):.1f}" height="{ph}" fill="transparent" '
            f'data-x="{x:.1f}" data-y="{y:.1f}" data-title="{html.escape(d["date"])}" data-body="{html.escape(body_str)}"/>'
        )
        if idx % step == 0 or idx == n - 1:
            x_labels.append(f'<text x="{x:.1f}" y="{h - 12}" text-anchor="middle" fill="#9CA3AF" font-size="11">{html.escape(d["date"][5:])}</text>')

    return (
        f'<div class="chart-box">'
        f'<div class="chart-head"><span>{html.escape(symbol)} Daily Close Price ({n}d)</span>'
        f'<span class="chart-sub">Interactive crosshair · Range: {_fmt_short_usd(min_p)} – {_fmt_short_usd(max_p)}</span></div>'
        f'<svg id="price-svg" class="dana-svg" viewBox="0 0 {w} {h}" width="100%" height="auto" xmlns="http://www.w3.org/2000/svg">'
        f'<defs><linearGradient id="priceArea" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0%" stop-color="#14F195" stop-opacity="0.28"/>'
        f'<stop offset="100%" stop-color="#14F195" stop-opacity="0.01"/></linearGradient></defs>'
        f"{''.join(grid_lines)}"
        f'<polygon points="{area}" fill="url(#priceArea)"/>'
        f'<polyline points="{poly}" fill="none" stroke="#14F195" stroke-width="2.6" stroke-linejoin="round"/>'
        f'<line id="price-xhair" x1="0" y1="{pt}" x2="0" y2="{pt + ph}" stroke="#38BDF8" stroke-width="1.2" stroke-dasharray="4 4" opacity="0"/>'
        f"{''.join(dots)}"
        f'<circle id="price-focus" cx="0" cy="0" r="6.5" fill="#14F195" fill-opacity="0.28" stroke="#14F195" stroke-width="2" opacity="0"/>'
        f"{''.join(hits)}"
        f"{''.join(x_labels)}"
        f"</svg></div>"
    )


def _render_pools_bar_svg(pools: list[dict[str, Any]]) -> str:
    valid = [p for p in pools if (p.get("reserve_usd") or 0) > 0]
    if not valid:
        return ""
    max_liq = max(float(p.get("reserve_usd") or 0.0) for p in valid)
    total_liq = sum(float(p.get("reserve_usd") or 0.0) for p in valid) or 1.0
    rows_html = []
    for p in valid:
        liq = float(p.get("reserve_usd") or 0.0)
        vol = float(p.get("volume_24h_usd") or 0.0)
        pct = max(4.0, (liq / max_liq) * 100.0)
        share_pct = (liq / total_liq) * 100.0
        turnover = (vol / liq) if liq > 0 else 0.0
        created = str(p.get("created_at") or "N/A")[:10]
        label = f"{p.get('name') or 'Pool'} ({p.get('dex') or 'dex'})"
        tip_body = f"Liquidity: {_fmt_pool_usd(liq)} ({share_pct:.1f}% of Top-5)|24h Volume: {_fmt_pool_usd(vol)}|Vol/Liq Turnover: {turnover:.2f}x|Created: {created}"

        rows_html.append(
            f'<div class="pbar-row" data-title="{html.escape(label)}" data-body="{html.escape(tip_body)}">'
            f'<div class="pbar-top"><span>{html.escape(label)}</span>'
            f'<span>Liq <strong>{_fmt_pool_usd(liq)}</strong> ({share_pct:.1f}%) · 24h Vol {_fmt_pool_usd(vol)}</span></div>'
            f'<div class="pbar-track"><div class="pbar-fill" style="width:{pct:.1f}%"></div></div>'
            f"</div>"
        )
    return (
        '<div class="chart-box">'
        '<div class="chart-head"><span>Top Solana Pools Liquidity Distribution</span><span class="chart-sub">Hover or tap a pool for turnover &amp; share</span></div>'
        f"{''.join(rows_html)}</div>"
    )


def _replace_cite_group(match: re.Match[str]) -> str:
    parts = [p.strip() for p in match.group(1).split(",") if p.strip()]
    return " ".join(f'<a class="cite" href="#cite-{p}">[{p}]</a>' for p in parts)


def _inline_md_to_html(text: str) -> str:
    cleaned = re.sub(r"\s*\[unknowns\]", "", text, flags=re.IGNORECASE)
    escaped = html.escape(cleaned)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
    escaped = re.sub(
        r"\[((?:F\d{2}\vert{}I\d{2}\vert{}N\d{2}\vert{}RISK)(?:\s*,\s*(?:F\d{2}\vert{}I\d{2}\vert{}N\d{2}\vert{}RISK))*)\]",
        _replace_cite_group,
        escaped,
    )
    return escaped


def _narrative_to_html(md_text: str) -> str:
    blocks: list[str] = []
    in_list = False
    for raw_line in md_text.splitlines():
        line = raw_line.strip()
        if not line:
            if in_list:
                blocks.append("</ul>")
                in_list = False
            continue
        if line.startswith("## "):
            if in_list:
                blocks.append("</ul>")
                in_list = False
            blocks.append(f"<h3>{html.escape(line[3:].strip())}</h3>")
        elif line.startswith("- ") or line.startswith("* "):
            if not in_list:
                blocks.append("<ul>")
                in_list = True
            blocks.append(f"<li>{_inline_md_to_html(line[2:].strip())}</li>")
        else:
            if in_list:
                blocks.append("</ul>")
                in_list = False
            blocks.append(f"<p>{_inline_md_to_html(line)}</p>")
    if in_list:
        blocks.append("</ul>")
    return "\n".join(blocks)


def _build_report_js(pin_meta: dict[str, Any], download_name: str) -> str:
    pin_json = json.dumps(pin_meta, ensure_ascii=False)
    dl_json = json.dumps(download_name, ensure_ascii=False)
    return f"""
<script>
(function() {{
  const PIN_META = {pin_json};
  const DL_NAME = {dl_json};
  const STORAGE_KEY = 'dana_pinned_snapshots_v1';

  // --- Pin / Save Snapshot to localStorage ---
  const pinBtn = document.getElementById('dana-pin-btn');
  function loadPins() {{
    try {{ return JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]'); }}
    catch (_) {{ return []; }}
  }}
  function savePins(arr) {{
    try {{ localStorage.setItem(STORAGE_KEY, JSON.stringify(arr)); }} catch (_) {{}}
  }}
  function syncPinBtn() {{
    if (!pinBtn) return;
    const pinned = loadPins().some(x => x.id === PIN_META.id);
    pinBtn.textContent = pinned ? '✅ Saved in My Archive' : '📌 Pin Version to My Archive';
    pinBtn.classList.toggle('pinned', pinned);
  }}
  if (pinBtn) {{
    syncPinBtn();
    pinBtn.addEventListener('click', () => {{
      let arr = loadPins();
      const idx = arr.findIndex(x => x.id === PIN_META.id);
      if (idx >= 0) {{
        arr.splice(idx, 1);
      }} else {{
        arr.unshift(PIN_META);
      }}
      savePins(arr);
      syncPinBtn();
    }});
  }}

  // --- Download standalone offline HTML snapshot ---
  const dlBtn = document.getElementById('dana-dl-btn');
  if (dlBtn) {{
    dlBtn.addEventListener('click', () => {{
      const blob = new Blob(['<!DOCTYPE html>\\n' + document.documentElement.outerHTML], {{ type: 'text/html;charset=utf-8' }});
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = DL_NAME;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }});
  }}

  // --- Interactive Chart Tooltips & Crosshair ---
  const tip = document.getElementById('dana-tip');
  if (!tip) return;

  function showTip(ev, title, bodyStr) {{
    const lines = (bodyStr || '').split('|').filter(Boolean);
    let out = '<div class="dt-title">' + title + '</div>';
    for (const ln of lines) {{
      const idx = ln.indexOf(':');
      if (idx > 0) {{
        out += '<div class="dt-row"><span>' + ln.slice(0, idx) + '</span><strong>' + ln.slice(idx + 1).trim() + '</strong></div>';
      }} else {{
        out += '<div class="dt-row"><span>' + ln + '</span></div>';
      }}
    }}
    tip.innerHTML = out;
    tip.style.opacity = '1';
    moveTip(ev);
  }}

  function moveTip(ev) {{
    const pad = 14;
    const tw = tip.offsetWidth || 210;
    const th = tip.offsetHeight || 80;
    let x = ev.clientX + pad;
    let y = ev.clientY - th - pad;
    if (x + tw > window.innerWidth - 10) x = ev.clientX - tw - pad;
    if (x < 10) x = 10;
    if (y < 10) y = ev.clientY + pad;
    tip.style.left = x + 'px';
    tip.style.top = y + 'px';
  }}

  function hideTip() {{ tip.style.opacity = '0'; }}

  let activeBar = null;
  document.querySelectorAll('.vhit').forEach(el => {{
    const bar = document.getElementById(el.dataset.bar);
    function activate(ev) {{
      if (activeBar && activeBar !== bar) activeBar.classList.remove('active');
      if (bar) {{ bar.classList.add('active'); activeBar = bar; }}
      showTip(ev, el.dataset.title, el.dataset.body);
    }}
    el.addEventListener('mouseenter', activate);
    el.addEventListener('mousemove', moveTip);
    el.addEventListener('click', activate);
    el.addEventListener('mouseleave', () => {{
      if (bar) bar.classList.remove('active');
      hideTip();
    }});
  }});

  const xhair = document.getElementById('price-xhair');
  const focusDot = document.getElementById('price-focus');
  document.querySelectorAll('.phit').forEach(el => {{
    function activate(ev) {{
      if (xhair) {{
        xhair.setAttribute('x1', el.dataset.x);
        xhair.setAttribute('x2', el.dataset.x);
        xhair.setAttribute('opacity', '1');
      }}
      if (focusDot) {{
        focusDot.setAttribute('cx', el.dataset.x);
        focusDot.setAttribute('cy', el.dataset.y);
        focusDot.setAttribute('opacity', '1');
      }}
      showTip(ev, el.dataset.title, el.dataset.body);
    }}
    el.addEventListener('mouseenter', activate);
    el.addEventListener('mousemove', moveTip);
    el.addEventListener('click', activate);
    el.addEventListener('mouseleave', () => {{
      if (xhair) xhair.setAttribute('opacity', '0');
      if (focusDot) focusDot.setAttribute('opacity', '0');
      hideTip();
    }});
  }});

  document.querySelectorAll('.pbar-row').forEach(row => {{
    row.addEventListener('mouseenter', ev => showTip(ev, row.dataset.title, row.dataset.body));
    row.addEventListener('mousemove', moveTip);
    row.addEventListener('click', ev => showTip(ev, row.dataset.title, row.dataset.body));
    row.addEventListener('mouseleave', hideTip);
  }});
}})();
</script>
"""


def render_html_report(
    ledger: dict[str, Any],
    write_result: dict[str, Any],
    back_href: str = "./index.html",
    archive_rel_path: str | None = None,
    is_archive_copy: bool = False,
) -> str:
    meta = ledger["meta"]
    rc = ledger["risk_card"]
    facts = ledger.get("facts", [])
    ver = write_result["verification"]
    provider = write_result["provider"]
    guard = rc.get("execution_guard", "CAUTION")
    swap_url = (ledger.get("solana_execution") or {}).get("swap_url") or ""
    ohlcv_series = ledger.get("ohlcv_series") or []
    top_pools = ledger.get("top_pools") or []

    narrative_md = write_result["narrative"] or _build_deterministic_narrative(ledger)
    narrative_html = _narrative_to_html(narrative_md)

    guard_colors = {
        "ALLOW": ("#10B981", "rgba(16,185,129,0.14)"),
        "CAUTION": ("#F59E0B", "rgba(245,158,11,0.14)"),
        "BLOCK": ("#EF4444", "rgba(239,68,68,0.16)"),
    }
    g_fg, g_bg = guard_colors.get(guard, ("#38BDF8", "rgba(56,189,248,0.14)"))

    if write_result["narrative"]:
        audit_text = f"VERIFIED: {ver['verified_numbers']}/{ver['checked_numbers']} numbers grounded"
        audit_color = "#10B981"
    else:
        audit_text = "DETERMINISTIC GROUNDED FALLBACK (100% code-verified)"
        audit_color = "#38BDF8"

    archive_banner = ""
    if is_archive_copy:
        archive_banner = (
            '<div class="archive-banner">'
            f'📦 <strong>Immutable Archived Snapshot</strong> — Captured at <code>{html.escape(meta["as_of_utc"])}</code>. '
            f'<a href="../index.html#archive">Open Archive &amp; Compare</a>'
            "</div>"
        )

    native_banner = ""
    if meta.get("is_native_sol_dual") and meta.get("native_sol_note"):
        native_banner = (
            '<div class="dual-banner">'
            f'<strong>Native SOL + WSOL Dual Coverage:</strong> {html.escape(meta["native_sol_note"])}'
            "</div>"
        )

    charts_parts = [
        _render_volume_bar_svg(ohlcv_series, meta["symbol"], is_global=bool(meta.get("is_native_sol_dual"))),
        _render_price_line_svg(ohlcv_series, meta["symbol"]),
        _render_pools_bar_svg(top_pools),
    ]
    charts_html = ""
    if any(charts_parts):
        charts_html = (
            '<div class="card">'
            "<h2>Market &amp; Liquidity Charts (Interactive · Code-Rendered from Verified API Data)</h2>"
            f"{''.join(charts_parts)}"
            "</div>"
        )

    arm_pills = []
    for arm_name, status in (meta.get("arms_status") or {}).items():
        cls = "arm-ok" if status == "ok" else "arm-warn"
        arm_pills.append(f'<span class="arm-pill {cls}">{html.escape(arm_name.upper())}: {html.escape(status)}</span>')
    arms_html = "\n".join(arm_pills)

    snap_rows = []
    for f in facts:
        stype = "Calculated" if f.get("computed") else "Direct API"
        snap_rows.append(
            f"<tr>"
            f'<td><a class="cite" href="#cite-{html.escape(f["id"])}">[{html.escape(f["id"])}]</a></td>'
            f"<td>{html.escape(f['arm'])}</td>"
            f"<td>{html.escape(f['label'])}</td>"
            f"<td><strong>{html.escape(str(f['display']))}</strong></td>"
            f'<td><span class="tag">{stype}</span></td>'
            f"</tr>"
        )

    risk_rows = []
    for r in rc.get("rules_evaluated", []):
        st_cls = "status-trig" if r["status"] == "TRIGGERED" else ("status-warn" if r["status"] == "WARN" else "status-pass")
        risk_rows.append(
            f"<tr>"
            f"<td><code>{html.escape(r['rule'])}</code></td>"
            f'<td><span class="badge {st_cls}">{html.escape(r["status"])}</span></td>'
            f"<td>{html.escape(str(r['actual']))}</td>"
            f"<td>{html.escape(str(r['threshold']))}</td>"
            f"<td>+{r['points_added']}</td>"
            f"</tr>"
        )

    pool_rows = []
    for p in top_pools:
        pool_rows.append(
            f"<tr>"
            f"<td>{html.escape(str(p.get('name') or 'N/A'))}</td>"
            f"<td>{html.escape(str(p.get('dex') or 'N/A'))}</td>"
            f"<td>{_fmt_pool_usd(p.get('reserve_usd'))}</td>"
            f"<td>{_fmt_pool_usd(p.get('volume_24h_usd'))}</td>"
            f"<td>{html.escape(str(p.get('created_at') or 'N/A')[:10])}</td>"
            f"</tr>"
        )

    trace_items = "\n".join(f"<li>{html.escape(s)}</li>" for s in write_result.get("trace", []))

    foot_items = []
    for f in facts:
        formula = f" | Formula: <code>{html.escape(f['formula'])}</code>" if f.get("formula") else ""
        foot_items.append(
            f'<li id="cite-{html.escape(f["id"])}"><strong>[{html.escape(f["id"])}]</strong> '
            f'{html.escape(f["label"])} = <strong>{html.escape(str(f["display"]))}</strong> '
            f'(raw: <code>{html.escape(str(f["raw_value"]))}</code>) — '
            f'<code>{html.escape(f["source"])}</code>{formula} (as of {html.escape(f["fetched_at"])})</li>'
        )
    ctx = ledger.get("context") or {}
    for idx, item in enumerate(ctx.get("insights") or [], start=1):
        cid = f"I{idx:02d}"
        foot_items.append(
            f'<li id="cite-{cid}"><strong>[{cid}]</strong> CoinGecko AI Insight: '
            f'{html.escape(str(item.get("title") or ""))} ({html.escape(str(item.get("posted_at") or ""))})</li>'
        )
    for idx, item in enumerate(ctx.get("news") or [], start=1):
        nid = f"N{idx:02d}"
        foot_items.append(
            f'<li id="cite-{nid}"><strong>[{nid}]</strong> News ({html.escape(str(item.get("source") or ""))}): '
            f'{html.escape(str(item.get("title") or ""))}</li>'
        )
    foot_items.append(
        f'<li id="cite-RISK"><strong>[RISK]</strong> Deterministic Risk Engine v{html.escape(str(rc.get("rules_version")))} '
        f'= <strong>{rc["score"]}/100 ({html.escape(rc["level"])})</strong>, Guard: <strong>{html.escape(guard)}</strong></li>'
    )

    guard_action_html = (
        f'<div class="guard-msg">Blocked: {html.escape(", ".join(rc.get("block_reasons") or ["High deterministic risk"]))}. Swap link suppressed.</div>'
        if guard == "BLOCK"
        else f'<a class="swap-btn" href="{html.escape(swap_url)}" target="_blank" rel="noopener">Open Verified Swap on Jupiter ↗</a>'
    )

    sym_clean = re.sub(r"[^a-z0-9]+", "_", (meta["symbol"] or "token").lower()).strip("_") or "token"
    stamp_clean = re.sub(r"[^0-9]", "", meta["as_of_utc"])[:12]
    pin_href = archive_rel_path or f"report_{sym_clean}.html"
    pin_meta = {
        "id": f"{sym_clean}_{stamp_clean}",
        "name": meta["name"],
        "symbol": meta["symbol"],
        "mint": meta["token_address"],
        "as_of_utc": meta["as_of_utc"],
        "risk_score": rc["score"],
        "risk_level": rc["level"],
        "guard": guard,
        "spot_price": _fact_display(ledger, "spot price"),
        "vol_24h": _fact_display(ledger, "24h dex volume"),
        "href": pin_href,
    }
    dl_name = f"dana_{sym_clean}_{stamp_clean}.html"
    mascot = get_mascot_html(84)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>SolGuard Minion Audit — {html.escape(meta['name'])} ({html.escape(meta['symbol'])})</title>
  <style>
    :root {{
      --bg: #0B1120; --panel: #111827; --border: #1F2937;
      --text: #E5E7EB; --muted: #9CA3AF; --accent: #14F195; --purple: #9945FF;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; font-family: Inter, system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      background: var(--bg); color: var(--text); line-height: 1.6;
    }}
    .wrap {{ max-width: 1020px; margin: 0 auto; padding: 22px 20px 60px; }}
    .top-bar {{
      display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px;
      margin-bottom: 16px;
    }}
    .back-link {{ color: #9CA3AF; text-decoration: none; font-size: 0.88rem; font-weight: 600; }}
    .back-link:hover {{ color: #14F195; }}
    .top-actions {{ display: flex; gap: 8px; flex-wrap: wrap; }}
    .action-btn {{
      background: #111827; color: #E5E7EB; border: 1px solid #334155; border-radius: 8px;
      padding: 6px 12px; font-size: 0.8rem; font-weight: 600; cursor: pointer;
      transition: border-color 0.15s ease, background 0.15s ease;
    }}
    .action-btn:hover {{ border-color: #14F195; color: #14F195; }}
    .action-btn.pinned {{ background: rgba(20,241,149,0.14); border-color: #14F195; color: #6EE7B7; }}
    .archive-banner {{
      background: rgba(56,189,248,0.12); border: 1px solid rgba(56,189,248,0.38);
      border-radius: 10px; padding: 10px 14px; margin-bottom: 14px; font-size: 0.86rem; color: #BAE6FD;
    }}
    .archive-banner a {{ color: #14F195; font-weight: 700; margin-left: 6px; }}
    .hero {{
      display: flex; gap: 18px; align-items: center; justify-content: space-between; flex-wrap: wrap;
      background: linear-gradient(135deg, rgba(20,241,149,0.08), rgba(153,69,255,0.10));
      border: 1px solid var(--border); border-radius: 16px; padding: 20px 24px; margin-bottom: 18px;
    }}
    .hero-left {{ display: flex; gap: 16px; align-items: center; }}
    .title {{ margin: 0; font-size: 1.55rem; letter-spacing: -0.02em; }}
    .subtitle {{ margin: 4px 0 0; color: var(--muted); font-size: 0.9rem; word-break: break-all; }}
    .guard-box {{
      border: 1px solid {g_fg}; background: {g_bg}; border-radius: 12px;
      padding: 12px 16px; min-width: 240px; text-align: right;
    }}
    .guard-label {{ font-size: 0.75rem; text-transform: uppercase; letter-spacing: 0.08em; color: var(--muted); }}
    .guard-val {{ font-size: 1.3rem; font-weight: 800; color: {g_fg}; margin: 2px 0; }}
    .swap-btn {{
      display: inline-block; margin-top: 8px; padding: 7px 12px; border-radius: 8px;
      background: #14F195; color: #052E16; font-weight: 700; text-decoration: none; font-size: 0.85rem;
    }}
    .guard-msg {{ font-size: 0.8rem; color: #FCA5A5; margin-top: 6px; }}
    .meta-bar {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 16px; }}
    .arm-pill {{ font-size: 0.75rem; font-weight: 600; padding: 4px 10px; border-radius: 999px; border: 1px solid var(--border); }}
    .arm-ok {{ background: rgba(16,185,129,0.12); color: #6EE7B7; border-color: rgba(16,185,129,0.35); }}
    .arm-warn {{ background: rgba(245,158,11,0.12); color: #FCD34D; border-color: rgba(245,158,11,0.35); }}
    .dual-banner {{
      background: rgba(153,69,255,0.12); border: 1px solid rgba(153,69,255,0.4);
      border-radius: 10px; padding: 12px 16px; margin-bottom: 16px; font-size: 0.88rem; color: #E9D5FF;
    }}
    .audit-banner {{
      display: flex; justify-content: space-between; flex-wrap: wrap; gap: 10px;
      background: var(--panel); border: 1px solid var(--border); border-left: 4px solid {audit_color};
      border-radius: 10px; padding: 12px 16px; margin-bottom: 20px; font-size: 0.88rem;
    }}
    .card {{ background: var(--panel); border: 1px solid var(--border); border-radius: 14px; padding: 20px 24px; margin-bottom: 20px; }}
    .chart-box {{
      background: #0D1526; border: 1px solid var(--border); border-radius: 12px;
      padding: 14px 16px; margin-bottom: 16px;
    }}
    .chart-box:last-child {{ margin-bottom: 0; }}
    .chart-head {{ display: flex; justify-content: space-between; flex-wrap: wrap; gap: 8px; font-weight: 700; font-size: 0.92rem; margin-bottom: 8px; }}
    .chart-sub {{ font-weight: 400; font-size: 0.78rem; color: var(--muted); }}
    .dana-svg {{ display: block; user-select: none; }}
    .vbar {{ transition: fill 0.12s ease, filter 0.12s ease; }}
    .vbar.active {{ fill: #14F195; filter: drop-shadow(0 0 6px rgba(20,241,149,0.55)); }}
    .vhit, .phit {{ cursor: crosshair; }}
    .pbar-row {{ margin-bottom: 8px; padding: 6px 8px; border-radius: 8px; cursor: pointer; transition: background 0.15s ease; }}
    .pbar-row:hover {{ background: rgba(56,189,248,0.09); }}
    .pbar-row:hover .pbar-fill {{ filter: brightness(1.2); }}
    .pbar-row:last-child {{ margin-bottom: 0; }}
    .pbar-top {{ display: flex; justify-content: space-between; gap: 10px; flex-wrap: wrap; font-size: 0.83rem; margin-bottom: 5px; color: #D1D5DB; }}
    .pbar-track {{ height: 9px; background: #1F2937; border-radius: 999px; overflow: hidden; }}
    .pbar-fill {{ height: 100%; background: linear-gradient(90deg, #2563EB, #14F195); border-radius: 999px; transition: filter 0.15s ease; }}
    .dana-tip {{
      position: fixed; z-index: 9999; pointer-events: none; opacity: 0;
      transition: opacity 0.1s ease; min-width: 195px;
      background: rgba(15, 23, 42, 0.96); backdrop-filter: blur(8px);
      border: 1px solid rgba(20, 241, 149, 0.45); border-radius: 10px;
      padding: 9px 12px; box-shadow: 0 10px 28px rgba(0, 0, 0, 0.55); font-size: 0.8rem;
    }}
    .dt-title {{ font-weight: 700; color: #14F195; margin-bottom: 5px; border-bottom: 1px solid #1F2937; padding-bottom: 4px; }}
    .dt-row {{ display: flex; justify-content: space-between; gap: 14px; color: #CBD5E1; line-height: 1.5; }}
    .dt-row strong {{ color: #F8FAFC; }}
    h2 {{ margin: 0 0 14px; font-size: 1.15rem; color: #F9FAFB; border-bottom: 1px solid var(--border); padding-bottom: 8px; }}
    h3 {{ margin: 18px 0 8px; font-size: 1.05rem; color: #38BDF8; }}
    h3:first-child {{ margin-top: 0; }}
    p {{ margin: 0 0 10px; }}
    ul {{ margin: 0 0 12px; padding-left: 20px; }}
    li {{ margin-bottom: 6px; }}
    code {{ background: #1F2937; padding: 2px 6px; border-radius: 5px; font-size: 0.85em; color: #93C5FD; }}
    .cite {{
      display: inline-block; padding: 0 5px; border-radius: 4px; font-family: ui-monospace, monospace;
      font-size: 0.82em; font-weight: 700; color: #14F195; background: rgba(20,241,149,0.12);
      text-decoration: none;
    }}
    .cite:hover {{ background: rgba(20,241,149,0.28); }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.9rem; }}
    th, td {{ text-align: left; padding: 9px 10px; border-bottom: 1px solid var(--border); }}
    th {{ color: var(--muted); font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.05em; }}
    .tag {{ font-size: 0.75rem; padding: 2px 8px; border-radius: 6px; background: #1F2937; color: #D1D5DB; }}
    .badge {{ font-size: 0.75rem; font-weight: 700; padding: 3px 8px; border-radius: 6px; }}
    .status-pass {{ background: rgba(16,185,129,0.16); color: #6EE7B7; }}
    .status-warn {{ background: rgba(245,158,11,0.18); color: #FCD34D; }}
    .status-trig {{ background: rgba(239,68,68,0.18); color: #FCA5A5; }}
    .footnotes {{ font-size: 0.84rem; color: #D1D5DB; }}
    .footnotes li:target {{ background: rgba(20,241,149,0.16); padding: 4px 8px; border-radius: 6px; }}
    footer {{ text-align: center; color: var(--muted); font-size: 0.82rem; margin-top: 28px; }}
    footer a {{ color: #14F195; }}
  </style>
</head>
<body>
  <div id="dana-tip" class="dana-tip"></div>
  <div class="wrap">
    <div class="top-bar">
      <div class="top-actions">
      </div>
    </div>

    {archive_banner}

    <div class="hero">
      <div class="hero-left">
        {mascot}
        <div>
          <h1 class="title">SolGuard Minion Audit: {html.escape(meta['name'])} ({html.escape(meta['symbol'])})</h1>
          <p class="subtitle">Solana Mint: <code>{html.escape(meta['token_address'])}</code> · As of <code>{html.escape(meta['as_of_utc'])}</code></p>
        </div>
      </div>
      <div class="guard-box">
        <div class="guard-label">Deterministic Risk &amp; Pre-Trade Guard</div>
        <div class="guard-val">{rc['score']}/100 ({html.escape(rc['level'])}) · {html.escape(guard)}</div>
        {guard_action_html}
      </div>
    </div>

    <div class="meta-bar">
      <span class="arm-pill arm-ok">ARMS ACTIVE: {html.escape(meta['arms_active'])}</span>
      {arms_html}
    </div>

    {native_banner}

    <div class="audit-banner">
      <div><strong>Grounding Audit:</strong> {html.escape(audit_text)}</div>
      <div><strong>Writer:</strong> <code>{html.escape(provider)}</code></div>
    </div>

    <div class="card">
      {narrative_html}
    </div>

    {charts_html}

    <div class="card">
      <h2>1. Verified Snapshot (Code-Rendered)</h2>
      <table>
        <thead><tr><th>ID</th><th>Arm</th><th>Metric</th><th>Value</th><th>Source Type</th></tr></thead>
        <tbody>{''.join(snap_rows)}</tbody>
      </table>
    </div>

    <div class="card">
      <h2>2. Rule-Based Risk Card — {rc['score']}/100 ({html.escape(rc['level'])})</h2>
      <table>
        <thead><tr><th>Rule</th><th>Status</th><th>Actual</th><th>Threshold</th><th>Points</th></tr></thead>
        <tbody>{''.join(risk_rows)}</tbody>
      </table>
    </div>

    <div class="card">
      <h2>3. Top Solana Liquidity Pools</h2>
      <table>
        <thead><tr><th>Pool</th><th>DEX</th><th>Liquidity (USD)</th><th>24h Volume</th><th>Created</th></tr></thead>
        <tbody>{''.join(pool_rows)}</tbody>
      </table>
    </div>

    <div class="card">
      <h2>4. Agent Execution &amp; Numeric Verifier Trace</h2>
      <ul>{trace_items}</ul>
    </div>

    <div class="card">
      <h2>Sources &amp; Audit Footnotes</h2>
      <ul class="footnotes">{''.join(foot_items)}</ul>
    </div>

    <footer>
      Data powered by <a href="https://www.coingecko.com/en/api" target="_blank" rel="noopener">CoinGecko API</a> ·
      On-chain checks via Solana Mainnet RPC · Live quotes via Jupiter · Generated by <strong>SolGuard Minion (OpenMinion 0.1)</strong>. Not financial advice; DYOR.
    </footer>
  </div>
  {_build_report_js(pin_meta, dl_name)}
</body>
</html>
"""
