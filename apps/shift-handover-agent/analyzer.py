"""Deterministic shift-log analysis. No model involved: numbers come from here,
the model only synthesizes the handover brief from this verified output."""
from __future__ import annotations
import csv, json, statistics
from pathlib import Path

# Safe operating envelopes for a rotary/spray dryer line (example plant config).
LIMITS = {
    "inlet_temp_c":    {"min": 150.0, "max": 210.0, "unit": "C"},
    "outlet_temp_c":   {"min": 70.0,  "max": 95.0,  "unit": "C"},
    "chamber_press_kpa": {"min": -2.5, "max": -0.3, "unit": "kPa"},
    "feed_rate_kg_h":  {"min": 400.0, "max": 1200.0, "unit": "kg/h"},
    "product_moisture_pct": {"min": 2.0, "max": 5.0, "unit": "%"},
}
CRITICAL_MARGIN = 0.10  # >10% beyond a limit = critical, else warning

def _severity(param: str, value: float) -> str | None:
    lim = LIMITS[param]
    span = lim["max"] - lim["min"]
    if value < lim["min"]:
        return "critical" if (lim["min"] - value) > CRITICAL_MARGIN * span else "warning"
    if value > lim["max"]:
        return "critical" if (value - lim["max"]) > CRITICAL_MARGIN * span else "warning"
    return None

def analyze_shift_log(path: str) -> dict:
    p = Path(path)
    if not p.is_file():
        return {"error": f"log file not found: {path}"}
    rows, excursions, missing = [], [], []
    with p.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None or "timestamp" not in reader.fieldnames:
            return {"error": "CSV must have a header row including 'timestamp'"}
        for i, row in enumerate(reader, start=2):
            ts = (row.get("timestamp") or "").strip() or f"row{i}"
            parsed = {"timestamp": ts, "operator_note": (row.get("operator_note") or "").strip()}
            for param in LIMITS:
                raw = (row.get(param) or "").strip()
                if raw == "":
                    missing.append({"timestamp": ts, "parameter": param})
                    parsed[param] = None
                    continue
                try:
                    value = float(raw)
                except ValueError:
                    missing.append({"timestamp": ts, "parameter": param, "raw": raw})
                    parsed[param] = None
                    continue
                parsed[param] = value
                sev = _severity(param, value)
                if sev:
                    excursions.append({
                        "timestamp": ts, "parameter": param, "value": value,
                        "unit": LIMITS[param]["unit"],
                        "limit": [LIMITS[param]["min"], LIMITS[param]["max"]],
                        "severity": sev,
                    })
            rows.append(parsed)
    if not rows:
        return {"error": "no data rows in log"}
    summary = {}
    for param in LIMITS:
        vals = [r[param] for r in rows if r[param] is not None]
        if vals:
            summary[param] = {
                "count": len(vals), "min": min(vals), "max": max(vals),
                "mean": round(statistics.fmean(vals), 2), "unit": LIMITS[param]["unit"],
                "limit": [LIMITS[param]["min"], LIMITS[param]["max"]],
            }
    notes = [{"timestamp": r["timestamp"], "note": r["operator_note"]}
             for r in rows if r["operator_note"]]
    crit = [e for e in excursions if e["severity"] == "critical"]
    status = "CRITICAL" if crit else ("WARNING" if excursions or missing else "NORMAL")
    return {
        "file": p.name, "rows": len(rows),
        "period": [rows[0]["timestamp"], rows[-1]["timestamp"]],
        "status": status,
        "critical_count": len(crit), "warning_count": len(excursions) - len(crit),
        "missing_readings": missing, "excursions": excursions,
        "parameter_summary": summary, "operator_notes": notes,
    }

if __name__ == "__main__":
    import sys
    print(json.dumps(analyze_shift_log(sys.argv[1]), indent=2))
