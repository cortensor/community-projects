import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from mintwise import grounding, sources, tools
from mintwise.agent import template_brief
from mintwise.flags import AMBER, GREEN, RED, UNKNOWN, TokenReport, evaluate

FIX = Path(__file__).parent / "fixtures"
BONK = "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"
NOW = datetime(2026, 12, 11, tzinfo=timezone.utc)


def clean(**kw) -> TokenReport:
    base = dict(
        address=BONK, name="Test", symbol="TST", price_usd=1.0, liquidity_usd=500_000.0, holders=10_000, top10_pct=30.0,
        mint_authority="no", freeze_authority="no", honeypot="no", gt_score=70.0, oldest_pool_created_at="2026-01-01T00:00:00Z",
        buys_24h=100, sells_24h=100,
    )
    base.update(kw)
    return TokenReport(**base)


def test_parses_real_coingecko_response():
    r = sources.parse_report(BONK, (FIX / "bonk_info.json").read_text(), (FIX / "bonk_token.json").read_text())
    assert r.name == "Bonk"
    assert r.mint_authority == "no" and r.freeze_authority == "no"
    assert r.liquidity_usd and r.liquidity_usd > 100_000
    assert r.top10_pct is not None and r.oldest_pool_created_at


def test_clean_token_with_every_signal_reported():
    v = evaluate(clean(), NOW)
    assert v.level == GREEN and v.headline == "No red flags in this data" and v.not_reported == 0


def test_every_missing_signal_is_not_reported_and_headline_says_so():
    v = evaluate(clean(oldest_pool_created_at=None, buys_24h=None, sells_24h=None, gt_score=None, holders=None), NOW)
    titles = {f.title for f in v.flags if f.level == UNKNOWN}
    assert titles == {"Market age not reported", "Sell pressure not reported", "Trust score not reported", "Holder count not reported"}
    assert v.headline == "No red flags in the reported data; 4 signals not reported"


def test_red_and_amber_rules():
    assert evaluate(clean(mint_authority="yes"), NOW).level == RED
    assert evaluate(clean(liquidity_usd=5_000.0), NOW).level == RED
    assert evaluate(clean(top10_pct=64.0), NOW).level == AMBER
    assert evaluate(clean(buys_24h=10, sells_24h=90), NOW).level == AMBER
    assert evaluate(clean(oldest_pool_created_at="2026-12-10T20:00:00Z"), NOW).level == RED


def test_nothing_reported_is_not_judged():
    v = evaluate(TokenReport(address=BONK), NOW)
    assert v.level == UNKNOWN and v.headline == "Not enough data to judge"


def test_grounding_accepts_facts_and_rejects_invented_figures_and_advice():
    facts = "TOKEN JUP liquidity $12.5M top 10 holders own 64.7% of supply"
    assert grounding.check("JUP has $12.5M liquidity and 64.7% held by ten wallets", facts) == []
    assert grounding.check("JUP has 83.2% held by ten wallets", facts)
    assert grounding.check("It is safe to buy.", facts)
    assert grounding.check("You should buy it", facts)
    assert grounding.check("Two warnings, three checks passed", facts) == []
    assert grounding.check("The token is considered safe with no red flags.", facts)
    assert grounding.check("This one looks legit.", facts)
    assert grounding.check("Mintwise does not call any token safe, and Bonk shows no red flags in the reported data.", facts) == []


def test_parses_token_accounts():
    body = {"value": [
        {"account": {"data": {"parsed": {"info": {"mint": BONK, "tokenAmount": {"uiAmountString": "1500.5"}}}}}},
        {"account": {"data": {"parsed": {"info": {"mint": "JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN", "tokenAmount": {"uiAmountString": "0"}}}}}},
    ]}
    assert sources.parse_token_accounts(body) == {BONK: 1500.5}


def test_address_check():
    assert sources.is_address(BONK) and not sources.is_address("hello") and not sources.is_address("")


def test_check_token_tool_records_ledger_and_marks_failures_unchecked(monkeypatch):
    ledger = tools.reset_ledger()
    reports = {BONK: sources.parse_report(BONK, (FIX / "bonk_info.json").read_text(), (FIX / "bonk_token.json").read_text())}

    def fake(addr):
        if addr in reports:
            return reports[addr]
        raise sources.SourceError("no market data for that address (HTTP 404)")

    monkeypatch.setattr(sources, "token_report", fake)
    text = tools.check_token.__wrapped__(BONK + ",11111111111111111111111111111111") if hasattr(tools.check_token, "__wrapped__") else tools.check_token(BONK + ",11111111111111111111111111111111")
    assert "TOKEN Bonk" in text and "could not be checked" in text and "not as safe" in text
    assert len(ledger.entries) == 1 and len(ledger.notes) == 1


def test_scan_wallet_checks_top_priced_and_warns_about_unpriced(monkeypatch):
    ledger = tools.reset_ledger()
    rep = sources.parse_report(BONK, (FIX / "bonk_info.json").read_text(), (FIX / "bonk_token.json").read_text())
    spam = "SPAMspamSPAMspamSPAMspamSPAMspamSPAMspam11"
    monkeypatch.setattr(sources, "wallet_tokens", lambda o: {BONK: 1_000_000.0, spam: 5.0})
    monkeypatch.setattr(sources, "quotes", lambda m: {BONK: {"symbol": "Bonk", "price": 0.00001, "liquidity": 1e6}})
    monkeypatch.setattr(sources, "token_report", lambda a: rep)
    text = tools.scan_wallet.__wrapped__(BONK) if hasattr(tools.scan_wallet, "__wrapped__") else tools.scan_wallet(BONK)
    assert "1 token types have no market data" in text and "unsolicited airdrops" in text
    assert [e.symbol for e in ledger.entries] == ["Bonk"]


def test_template_brief_is_built_only_from_ledger():
    ledger = tools.reset_ledger()
    ledger.entries.append(tools.Entry(BONK, "JUP", "Jupiter", AMBER, "Be careful: some warning signs", 0.2, 1e7, ["[AMBER] Concentrated holders: Top 10 holders own 64.7% of supply."], 4))
    b = template_brief(ledger)
    assert b.look_first == "JUP" and "64.7%" in b.summary
    assert template_brief(tools.reset_ledger()).headline == "Nothing could be checked"


def test_watch_token_writes_only_valid_mints(tmp_path, monkeypatch):
    tools.reset_ledger()
    monkeypatch.setattr(tools, "WATCHLIST_PATH", tmp_path / "w.json")
    fn = getattr(tools.watch_token, "__wrapped__", tools.watch_token)
    assert "not a mint address" in fn("nope")
    assert "Added" in fn(BONK, "example")
    assert json.loads((tmp_path / "w.json").read_text())[BONK]["note"] == "example"


JUP = "JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN"


def test_snap_repairs_a_mangled_address_and_refuses_strangers():
    tools.reset_ledger()
    tools.allow([JUP, BONK])
    assert tools.snap(JUP) == JUP
    assert tools.snap(JUP.replace("JUPy", "Jupy")) == JUP  # a small model changed a letter's case
    assert tools.snap(JUP[:-1]) == JUP  # and dropped the last character
    assert tools.snap("So11111111111111111111111111111111111111112") is None
    tools.reset_ledger()
    assert tools.snap("anything") == "anything"  # no allowed list: library use passes through


def test_check_token_refuses_an_address_the_user_did_not_ask_about(monkeypatch):
    ledger = tools.reset_ledger()
    tools.allow([BONK])
    monkeypatch.setattr(sources, "token_report", lambda a: pytest.fail("must not be called"))
    text = tools.check_token("So11111111111111111111111111111111111111112")
    assert "refused" in text and ledger.entries == []


def test_grounding_requires_naming_warned_tokens_and_admitting_unchecked_ones():
    facts = "TOKEN JUP result AMBER"
    assert grounding.check("Bonk looks fine.", facts, ["JUP"])
    assert grounding.check("JUP has warnings.", facts, ["JUP"]) == []
    assert grounding.check("JUP has warnings.", facts, ["JUP"], unchecked=1)
    assert grounding.check("JUP has warnings; one address could not be checked.", facts, ["JUP"], unchecked=1) == []


def test_ledger_keeps_one_entry_per_mint():
    ledger = tools.reset_ledger()
    e = tools.Entry(JUP, "JUP", "Jupiter", AMBER, "h", 0.2, 1e6, [], 4)
    tools.record(e)
    tools.record(tools.Entry(JUP, "JUP", "Jupiter", AMBER, "h2", 0.3, 1e6, [], 4))
    assert len(ledger.entries) == 1 and ledger.entries[0].headline == "h2"


USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"


def _usdc():
    return [(FIX / f"usdc_{n}.json").read_text() for n in ("info", "token", "pools")]


def test_usdc_fixture_has_no_false_age_or_sell_warnings():
    info, token, pools = _usdc()
    # Without the volume-sorted pool list, the 3 "top" pools are new pools with few traders.
    old_way = sources.parse_report(USDC, info, token)
    assert old_way.oldest_pool_created_at.startswith("2026-12-09")
    r = sources.parse_report(USDC, info, token, pools)
    assert r.oldest_pool_created_at < "2026-01-01"  # a real, older pool
    titles = [f.title for f in evaluate(r, NOW).flags]
    assert "Young market" not in titles and "Brand-new market" not in titles and "Heavy selling today" not in titles


def test_pools_are_ordered_by_relationships_and_trades_come_from_the_busiest_pool():
    token = json.loads((FIX / "bonk_token.json").read_text())
    ids = [x["id"] for x in token["data"]["relationships"]["top_pools"]["data"]]
    token["included"] = list(reversed(token["included"]))  # included arrives in another order
    pools = sources._ordered_top_pools(token)
    original = {p["id"]: p["attributes"]["pool_created_at"] for p in json.loads((FIX / "bonk_token.json").read_text())["included"]}
    assert [p["pool_created_at"] for p in pools] == [original[i] for i in ids]
    # busiest pool: give the pools different volumes and trade counts
    ranked = {"data": [
        {"attributes": {"name": "small", "pool_created_at": "2026-12-10T00:00:00Z", "volume_usd": {"h24": "10"}, "transactions": {"h24": {"buys": 1, "sells": 9, "unique_traders": 3}}}},
        {"attributes": {"name": "big", "pool_created_at": "2025-01-01T00:00:00Z", "volume_usd": {"h24": "9000"}, "transactions": {"h24": {"buys": 300, "sells": 100, "unique_traders": 250}}}},
    ]}
    r = sources.parse_report(BONK, (FIX / "bonk_info.json").read_text(), json.dumps(token), json.dumps(ranked))
    assert (r.buys_24h, r.sells_24h) == (300, 100)
    assert r.oldest_pool_created_at == "2025-01-01T00:00:00Z"


def test_sell_pressure_not_reported_when_too_few_traders():
    ranked = {"data": [{"attributes": {"pool_created_at": "2025-01-01T00:00:00Z", "volume_usd": {"h24": "9000"}, "transactions": {"h24": {"buys": 3, "sells": 40, "unique_traders": 8}}}}]}
    r = sources.parse_report(BONK, (FIX / "bonk_info.json").read_text(), (FIX / "bonk_token.json").read_text(), json.dumps(ranked))
    assert r.buys_24h is None and r.sells_24h is None
    assert any(f.title == "Sell pressure not reported" for f in evaluate(r, NOW).flags)


def test_bad_pool_list_falls_back_to_top_pools():
    r = sources.parse_report(BONK, (FIX / "bonk_info.json").read_text(), (FIX / "bonk_token.json").read_text(), "not json")
    assert r.oldest_pool_created_at


def test_established_mints_skip_age_and_sell_flags_only():
    v = evaluate(clean(address=USDC, oldest_pool_created_at="2026-12-10T00:00:00Z", buys_24h=10, sells_24h=90, mint_authority="yes"), NOW)
    titles = [f.title for f in v.flags]
    assert "Brand-new market" not in titles and "Heavy selling today" not in titles
    assert "Supply can still grow" in titles and v.level == RED


def test_odd_dates_and_holder_values_do_not_crash():
    v = evaluate(clean(oldest_pool_created_at="2026-01-01T00:00:00"), NOW)  # no timezone
    assert any(f.title == "Established market" for f in v.flags)
    v = evaluate(clean(oldest_pool_created_at="not a date", holders="many", buys_24h="x"), NOW)
    titles = [f.title for f in v.flags]
    assert "Market age not reported" in titles and "Holder count not reported" in titles and "Sell pressure not reported" in titles
    v = evaluate(clean(holders="120"), NOW)
    assert any(f.title == "Very few holders" for f in v.flags)


def test_check_token_survives_unreadable_source_data(monkeypatch):
    ledger = tools.reset_ledger()

    def boom(addr):
        raise json.JSONDecodeError("bad", "x", 0)

    monkeypatch.setattr(sources, "token_report", boom)
    text = tools.check_token(BONK)
    assert "could not be checked" in text and "unreadable" in text and ledger.entries == []


def test_follow_up_returns_a_message_when_the_model_fails(monkeypatch):
    from mintwise import agent as ag

    class Boom:
        def __init__(self, err):
            self.err = err

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def run(self, *a, **k):
            raise self.err

    mw = ag.Mintwise.__new__(ag.Mintwise)
    tools.reset_ledger()
    for err in (ag.ProviderError("TIMEOUT waiting"), ag.TurnTimeoutError("turn timed out")):
        monkeypatch.setattr(mw, "_agent", lambda *a, e=err, **k: Boom(e))
        assert "did not answer in time" in mw.follow_up("s", "hello")


def test_cli_ask_without_a_saved_brief_is_friendly(tmp_path, capsys):
    from mintwise import cli

    assert cli.main(["--out", str(tmp_path), "ask", "why?"]) == 1
    assert "no saved brief" in capsys.readouterr().out
    (tmp_path / "last_session").write_text("s")
    assert cli.main(["--out", str(tmp_path), "ask", "why?"]) == 1


def test_cli_caps_tokens_and_validates_watch_before_any_model(tmp_path, capsys):
    from mintwise import cli

    six = [BONK] * 6
    assert cli.main(["--out", str(tmp_path), "token", *six]) == 1
    assert "at most 5" in capsys.readouterr().out
    assert cli.main(["--out", str(tmp_path), "watch", "not-a-mint"]) == 1
    assert "not a Solana token address" in capsys.readouterr().out


def test_approval_treats_closed_stdin_as_no(monkeypatch):
    from mintwise import cli

    def eof(*a):
        raise EOFError

    monkeypatch.setattr("builtins.input", eof)
    assert cli._approve("watch_token", {}) is False


def test_grounding_rejects_not_unsafe_wording():
    assert grounding.check("Neither token is flagged as unsafe, but JUP has warnings.", "TOKEN JUP")
    assert grounding.check("Mintwise does not call any token safe, and Bonk shows no red flags in the reported data.", "TOKEN JUP") == []


def test_input_checks_need_no_openminion_config(tmp_path, monkeypatch, capsys):
    """A fresh clone has no OpenMinion config yet: wrong requests must still get a friendly answer."""
    from mintwise import cli

    for name in ("OPENMINION_CONFIG", "OPENMINION_HOME"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert cli.main(["--out", str(tmp_path / "var"), "ask", "why?"]) == 1
    assert cli.main(["--out", str(tmp_path / "var"), "watch", "nope"]) == 1
    assert cli.main(["--out", str(tmp_path / "var"), "token", *["x"] * 6]) == 1
    out = capsys.readouterr().out
    assert "no saved brief" in out and "not a Solana token address" in out and "at most 5" in out


def test_long_provider_error_is_cut_at_a_word_boundary():
    from mintwise.agent import short_error

    msg = "PROVIDER_ERROR: The configured model provider failed before it could return a decision (ollama request failed: [Errno 111] Connection refused). Please retry."
    out = short_error(msg, 120)
    assert out.endswith(" ...") and len(out) <= 124
    assert msg.startswith(out[:-4]) and (msg[len(out) - 4] == " ")
    assert short_error("short message") == "short message"
