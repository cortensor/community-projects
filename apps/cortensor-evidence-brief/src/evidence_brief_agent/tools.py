"""Read-only, idempotent OpenMinion @tool definitions for live primary-source evidence mining."""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from openminion import tool

USER_AGENT = "cortensor-evidence-brief/0.1 (openminion-sdk)"


@tool(min_scope="READ_ONLY", idempotent=True)
def fetch_github_milestone(owner: str, repo: str, milestone_number: int) -> str:
    """Fetch live GitHub milestone completion stats and open issue labels."""
    headers = {"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"}
    base = f"https://api.github.com/repos/{owner}/{repo}"
    with httpx.Client(timeout=15.0, headers=headers) as client:
        ms = client.get(f"{base}/milestones/{milestone_number}")
        ms.raise_for_status()
        m = ms.json()
        issues_resp = client.get(
            f"{base}/issues",
            params={"milestone": milestone_number, "state": "open", "per_page": 20},
        )
        issues_resp.raise_for_status()
        open_issues = issues_resp.json()

    open_count = int(m.get("open_issues", 0))
    closed_count = int(m.get("closed_issues", 0))
    total = open_count + closed_count
    completion_pct = round((closed_count / total) * 100, 1) if total else 0.0
    blockers = [
        i["number"]
        for i in open_issues
        if any("blocker" in lbl.get("name", "").lower() for lbl in i.get("labels", []))
    ]
    payload: dict[str, Any] = {
        "as_of_utc": datetime.now(timezone.utc).isoformat(),
        "source_url": m.get("html_url"),
        "title": m.get("title"),
        "state": m.get("state"),
        "open_issues": open_count,
        "closed_issues": closed_count,
        "completion_pct": completion_pct,
        "release_blocker_numbers": blockers,
        "updated_at": m.get("updated_at"),
    }
    return json.dumps(payload, ensure_ascii=False)


@tool(min_scope="READ_ONLY", idempotent=True)
def fetch_ibge_sidra_ipca15(periods: str = "202609|202610|202611") -> str:
    """Query Brazil IBGE SIDRA Table 7062 for official IPCA-15 monthly, YTD, and 12m series."""
    url = (
        f"https://servicodados.ibge.gov.br/api/v3/agregados/7062/"
        f"periodos/{periods}/variaveis/355|356|1120?localidades=N1[all]"
    )
    with httpx.Client(timeout=15.0, headers={"User-Agent": USER_AGENT}) as client:
        resp = client.get(url)
        resp.raise_for_status()
        raw = resp.json()

    parsed: dict[str, dict[str, str]] = {}
    for entry in raw:
        var_name = entry.get("variavel", entry.get("id", "unknown"))
        serie = entry["resultados"][0]["series"][0]["serie"]
        parsed[var_name] = serie

    return json.dumps(
        {
            "as_of_utc": datetime.now(timezone.utc).isoformat(),
            "source_url": url,
            "series": parsed,
        },
        ensure_ascii=False,
    )


@tool(min_scope="READ_ONLY", idempotent=True)
def fetch_rhine_hydrograph() -> str:
    """Fetch 48-hour water-level recession across upstream Rhine gauges and Main tributary."""
    stations = [
        ("MAXAU", "b6c6d5c8-e2d5-4469-8dd8-fa972ef7eaea", "24-30h"),
        ("SPEYER", "2cb8ae5b-c5c9-4fa8-bac0-bb724f2754f4", "18-20h"),
        ("WORMS", "844a620f-f3b8-4b6b-8e3c-783ae2aa232a", "12-15h"),
        ("RAUNHEIM_MAIN", "db1684c1-7ffc-4e8a-b8cf-8240a0d03519", "5-8h"),
        ("MAINZ", "a37a9aa3-45e9-4d90-9df6-109f3a28a5af", "4-6h"),
        ("KAUB", "1d26e504-7f9e-480a-b52c-5932be6549ab", "0h"),
    ]
    rows = []
    with httpx.Client(timeout=15.0, headers={"User-Agent": USER_AGENT}) as client:
        for name, uuid, lag in stations:
            u = f"https://pegelonline.wsv.de/webservices/rest-api/v2/stations/{uuid}/W/measurements.json?start=P2D"
            r = client.get(u)
            if r.status_code != 200:
                continue
            pts = r.json()
            if not pts:
                continue
            now_pt = pts[-1]
            h24_pt = pts[max(0, len(pts) - 97)]
            h48_pt = pts[0]
            rows.append(
                {
                    "station": name,
                    "lead_time_to_kaub": lag,
                    "timestamp": now_pt["timestamp"],
                    "level_cm": now_pt["value"],
                    "delta_24h_cm": round(now_pt["value"] - h24_pt["value"], 1),
                    "delta_48h_cm": round(now_pt["value"] - h48_pt["value"], 1),
                }
            )
    return json.dumps(
        {
            "as_of_utc": datetime.now(timezone.utc).isoformat(),
            "source_url": "https://pegelonline.wsv.de/webservices/rest-api/v2/stations/1d26e504-7f9e-480a-b52c-5932be6549ab/W/measurements.json?start=P2D",
            "gauges": rows,
        },
        ensure_ascii=False,
    )


@tool(min_scope="READ_ONLY", idempotent=True)
def compute_yoy_threshold(
    prev_month_yoy_pct: float,
    prior_year_same_month_mom_pct: float,
    target_yoy_pct: float,
) -> str:
    """Compute exact MoM change (and 1-decimal rounding lower bound) needed to reach a YoY target."""
    point_mom = (
        ((1 + target_yoy_pct / 100.0) * (1 + prior_year_same_month_mom_pct / 100.0))
        / (1 + prev_month_yoy_pct / 100.0)
        - 1.0
    ) * 100.0
    lower_bound_mom = (
        (
            (1 + (target_yoy_pct - 0.05) / 100.0)
            * (1 + (prior_year_same_month_mom_pct - 0.05) / 100.0)
        )
        / (1 + (prev_month_yoy_pct + 0.05) / 100.0)
        - 1.0
    ) * 100.0
    return json.dumps(
        {
            "prev_month_yoy_pct": prev_month_yoy_pct,
            "prior_year_same_month_mom_pct": prior_year_same_month_mom_pct,
            "target_yoy_pct": target_yoy_pct,
            "required_mom_point_pct": round(point_mom, 4),
            "required_mom_rounding_floor_pct": round(lower_bound_mom, 4),
        },
        ensure_ascii=False,
    )


def export_brief_csv(rows: list[dict[str, Any]], output_path: Path) -> Path:
    """Write structured evidence metrics to an inspectable CSV artifact."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        output_path.write_text("", encoding="utf-8")
        return output_path
    fieldnames = list(rows[0].keys())
    with output_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    return output_path
