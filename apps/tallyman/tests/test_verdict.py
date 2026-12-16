from tallyman.models import Check, IssueCase, ProbeRun
from tallyman.verdict import decide

CASE = IssueCase(number=1, title="t", url="u", acceptance_note="n", r_prev="0.1.25", r_fix="0.1.26")


def run(version, *checks):
    return ProbeRun(version=version, platform="p", checks=[Check.model_validate(c) for c in checks])


def chk(i, ok, bug=True, scope="here"):
    return {"id": i, "pass": ok, "bug_specific": bug, "scope": scope, "claim": f"claim {i}"}


def test_accepted_when_bug_check_flips():
    v = decide(CASE, run("0.1.25", chk("c1", False), chk("c2", True, bug=False)),
               run("0.1.26", chk("c1", True), chk("c2", True, bug=False)))
    assert v.verdict == "ACCEPTED" and "c1 fails on 0.1.25" in v.reasons[0]


def test_rejected_when_a_check_regresses_on_fix():
    v = decide(CASE, run("0.1.25", chk("c1", False), chk("c2", True, bug=False)),
               run("0.1.26", chk("c1", True), chk("c2", False, bug=False)))
    assert v.verdict == "REJECTED" and v.reasons[0].startswith("c2 fails on published 0.1.26")


def test_rejected_when_the_defect_is_still_there():
    v = decide(CASE, run("0.1.25", chk("c1", False)), run("0.1.26", chk("c1", False)))
    assert v.verdict == "REJECTED"


def test_non_defect_check_failing_on_both_releases_is_not_evidence_against_the_fix():
    # e.g. a probe that looks for a file under the wrong name: fails before and after the fix
    v = decide(CASE, run("0.1.25", chk("c1", False), chk("c9", False, bug=False)),
               run("0.1.26", chk("c1", True), chk("c9", False, bug=False)))
    assert v.verdict == "ACCEPTED" and v.reasons[-1].startswith("unconfirmed: c9")


def test_vacuous_when_prev_also_passes():
    v = decide(CASE, run("0.1.25", chk("c1", True)), run("0.1.26", chk("c1", True)))
    assert v.verdict == "VACUOUS"


def test_prev_crash_counts_as_failing_there():
    # e.g. Agent.run(resume=True) raising TypeError on the release that lacks the parameter
    v = decide(CASE, run("0.1.25", {"id": "crash", "pass": False, "observed": "TypeError: unexpected keyword 'resume'"}),
               run("0.1.26", chk("c1", True)))
    assert v.verdict == "ACCEPTED"


def test_not_shipped():
    case = CASE.model_copy(update={"r_fix": None, "not_shipped_reason": "merged but in no published release: #9"})
    assert decide(case, None, None).verdict == "NOT_SHIPPED"


def test_probe_error_when_fix_run_has_no_checks():
    v = decide(CASE, run("0.1.25", chk("c1", False)), run("0.1.26", {"id": "crash", "pass": False, "observed": "SyntaxError"}))
    assert v.verdict == "PROBE_ERROR" and "SyntaxError" in v.reasons[0]


def test_env_missing_only_is_not_verifiable_here():
    v = decide(CASE, run("0.1.25", chk("c1", False, scope="env-missing")), run("0.1.26", chk("c1", False, scope="env-missing")))
    assert v.verdict == "NOT_VERIFIABLE_HERE"


def test_partial_acceptance_lists_env_missing_items():
    v = decide(CASE, run("0.1.25", chk("c1", False)),
               run("0.1.26", chk("c1", True), chk("c9", False, scope="env-missing")))
    assert v.verdict == "ACCEPTED" and v.reasons[-1].startswith("partial: c9")


def test_timeout_on_fix_is_not_accepted():
    v = decide(CASE, run("0.1.25", chk("c1", False)),
               run("0.1.26", chk("c1", True), {"id": "timeout", "pass": False, "observed": "killed after 600s"}))
    assert v.verdict == "PROBE_ERROR" and "timed out" in v.reasons[0]


def test_regressions_between_flags_checks_that_stop_passing():
    from tallyman.watch import regressions_between
    fix = run("0.1.25", chk("c1", True), chk("c2", True), chk("c3", False, scope="env-missing"))
    later = run("0.1.27", chk("c1", True), chk("c2", False), chk("c3", False, scope="env-missing"))
    assert [r.split(":")[0] for r in regressions_between(fix, later)] == ["c2"]
    assert regressions_between(fix, run("0.1.27", chk("c1", True), chk("c2", True))) == []



def test_identical_crash_on_both_releases_is_not_a_rejection():
    crash = lambda v: {"id": "d1", "pass": False, "bug_specific": True,
                       "observed": f"ERR ConfigManagerError: config file not found: C:/T/tallyman-probe-{v}/agents.json"}
    v = decide(CASE, run("0.1.25", crash("aa11"), chk("c2", False)), run("0.1.26", crash("bb22"), chk("c2", True)))
    assert v.verdict == "ACCEPTED" and "unconfirmed: d1" in v.reasons[-1]
    only_crash = decide(CASE, run("0.1.25", crash("aa11")), run("0.1.26", crash("bb22")))
    assert only_crash.verdict == "VACUOUS"



def test_missing_file_in_the_probes_own_sandbox_is_a_probe_error():
    setup = {"id": "d1", "pass": False, "bug_specific": True,
             "observed": "ERR ConfigManagerError: config file not found: C:/Temp/tallyman-probe-x1/.openminion/agents.json"}
    v = decide(CASE, run("0.1.25", {"id": "d1", "pass": False, "bug_specific": True, "observed": "ModuleNotFoundError"}),
               run("0.1.26", setup))
    assert v.verdict == "VACUOUS"


def obs(i, ok, observed, bug=True):
    return {**chk(i, ok, bug=bug), "observed": observed}


def test_a_check_that_only_identifies_the_release_does_not_accept_the_fix():
    v = decide(CASE, run("0.1.25", obs("c1", False, "installed openminion==0.1.25; fix first in 0.1.26")),
               run("0.1.26", obs("c1", True, "installed openminion==0.1.26; fix first in 0.1.26")))
    assert v.verdict == "VACUOUS"
    assert any("only identify the release" in r for r in v.reasons)


def test_a_digest_pinned_to_the_release_does_not_accept_the_fix():
    v = decide(CASE, run("0.1.25", obs("c1", False, "v0.1.25 store.py sha256=02148187592b44d1")),
               run("0.1.26", obs("c1", True, "v0.1.26 store.py sha256=83f78bf3f448ed53")))
    assert v.verdict == "VACUOUS"


def test_behaviour_that_differs_besides_the_version_still_accepts():
    v = decide(CASE, run("0.1.25", obs("c1", False, "openminion 0.1.25 leaked_dirs=1")),
               run("0.1.26", obs("c1", True, "openminion 0.1.26 leaked_dirs=0")))
    assert v.verdict == "ACCEPTED"


def test_regress_ignores_version_pins_and_non_defect_checks():
    from tallyman.watch import regressions_between
    fix = run("0.1.26", obs("c1", True, "installed=0.1.26 guard=True"), obs("c2", True, "sha prefix ok", bug=False),
              obs("c3", True, "leaked_dirs=0"))
    later = run("0.1.27", obs("c1", False, "installed=0.1.27 guard=True"), obs("c2", False, "unexpected", bug=False),
                obs("c3", False, "leaked_dirs=1"))
    found = regressions_between(fix, later)
    assert len(found) == 1 and found[0].startswith("c3")
