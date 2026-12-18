import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from analyzer import analyze_shift_log

SAMPLE = str(Path(__file__).resolve().parents[1] / "examples" / "sample_shift_log.csv")

def test_sample_is_critical():
    r = analyze_shift_log(SAMPLE)
    assert r["status"] == "CRITICAL" and r["critical_count"] == 6 and r["warning_count"] == 1

def test_missing_reading_flagged():
    r = analyze_shift_log(SAMPLE)
    assert {"timestamp": "2026-12-18 13:00", "parameter": "feed_rate_kg_h"} in r["missing_readings"]

def test_missing_file_is_error_not_crash():
    assert "error" in analyze_shift_log("/nonexistent/log.csv")

def test_normal_log(tmp_path):
    p = tmp_path / "ok.csv"
    p.write_text("timestamp,inlet_temp_c,outlet_temp_c,chamber_press_kpa,feed_rate_kg_h,product_moisture_pct,operator_note\n"
                 "2026-12-18 06:00,180,84,-1.4,800,3.5,ok\n")
    assert analyze_shift_log(str(p))["status"] == "NORMAL"
