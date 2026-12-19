import json, pytest
from termin_guard.core import Milestone, evaluate_claim, evaluate_json
S=[Milestone("foundation",20,["site photo","concrete test"]),
   Milestone("structure",35,["site photo","rebar checklist"]),
   Milestone("finishing",45,["site photo","handover note"])]
def test_full_evidence_pays_earned():
    v=evaluate_claim(S,"structure",80,["site photo","rebar checklist"])
    assert (v.decision,v.earned_pct_of_contract,v.payable_pct_of_contract)==("PAY",28.0,28.0)
def test_missing_evidence_holds_half():
    v=evaluate_claim(S,"structure",80,["site photo"])
    assert v.decision=="PARTIAL" and v.payable_pct_of_contract==14.0
    assert v.missing_evidence==["rebar checklist"]
def test_overclaim_capped():
    v=evaluate_claim(S,"foundation",150,["site photo","concrete test"])
    assert v.claimed_pct_of_milestone==100 and v.payable_pct_of_contract==20.0
def test_bad_schedule_rejected():
    with pytest.raises(ValueError): evaluate_claim([Milestone("x",50,[])],"x",10,[])
def test_unknown_milestone_rejected():
    with pytest.raises(ValueError): evaluate_claim(S,"roof",10,[])
def test_json_roundtrip():
    out=json.loads(evaluate_json(open("examples/claim.json").read()))
    assert out["decision"]=="PARTIAL" and out["payable_pct_of_contract"]==14.0
