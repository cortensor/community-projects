from andal import fuzz


def test_fuzz_has_no_violations_and_keeps_its_repair_rate():
    rows = fuzz.run_fuzz()
    t = fuzz.totals(rows)
    assert t["n"] == len(rows) > 80 and t["crashes"] == 0
    assert all(r["golden_usable"] for r in rows)  # the contract check accepts every golden response
    assert t["promoted"] == 0, [r for r in rows if r["expected"] == fuzz.MUST_REJECT and r["andal_usable"]]
    assert t["repair_rate"] >= 0.95, [r for r in rows if r["violation"]]  # measured 60/60 on 2026-12-18
    assert "None." in fuzz.render(rows).split("## Violations")[1]
    assert rows == fuzz.run_fuzz()  # deterministic


def test_a_crashing_repair_is_a_row_not_an_exception(monkeypatch):
    def boom(request, body):
        raise KeyError("x")
    monkeypatch.setattr(fuzz.R, "repair_response", boom)
    rows = fuzz.run_fuzz()
    assert rows and all(r["error"] == "KeyError: 'x'" and r["violation"].startswith("crash") for r in rows)
    assert "CRASH !!" in fuzz.render(rows)
