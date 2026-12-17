import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from signsafe import score_request, brief

def load(n): return json.loads((Path(__file__).parent.parent/"examples"/n).read_text())
def test_risky_stops():
    r = score_request(load("risky-approve.json")); assert r["score"] >= 50 and "STOP" in r["verdict"]
def test_safe_low():
    r = score_request(load("safe-login.json")); assert r["score"] < 25
def test_hidden_permit():
    r = score_request({"action":"sign_message","message":"Permit transfer","chain":"Base mainnet"})
    assert r["score"] >= 25
def test_brief_mentions_seed():
    assert "seed phrase" in brief(load("safe-login.json"))
