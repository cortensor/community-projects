"""QA Sentinel: an OpenMinion-ready issue triage agent for Cortensor Hackathon #5.

Deterministic core (classify, score severity, fingerprint duplicates, render a
release-blocking report) plus an OpenMinion 0.1 adapter. The adapter shells out
to the documented CLI surface (`openminion run "<prompt>"`) so the same agent
can be driven by a real model through OpenMinion, while every decision that
gates a release stays reproducible and unit-tested without any API key.
"""
from __future__ import annotations
import argparse, hashlib, json, os, re, subprocess, sys
from dataclasses import dataclass, field

BUG_WORDS={"crash","error","fails","fail","broken","regression","exception","timeout","leak","corrupt","panic"}
SEC_WORDS={"security","auth","token","password","injection","xss","csrf","permission","secret","leak"}
FEAT_WORDS={"feature","request","add","support","enhancement","wish"}
Q_WORDS={"how","why","question","help","docs","documentation"}

@dataclass
class Issue:
    title:str; body:str=""; labels:list=field(default_factory=list); author:str=""

def _words(text): return set(re.findall(r"[a-z0-9]+",text.lower()))

def classify(issue:Issue)->str:
    w=_words(issue.title+" "+issue.body+" "+" ".join(issue.labels))
    if w & SEC_WORDS: return "security"
    if w & BUG_WORDS: return "bug"
    if w & FEAT_WORDS: return "feature"
    if w & Q_WORDS or issue.title.strip().endswith("?"): return "question"
    return "task"

def severity(issue:Issue)->int:
    """0 (cosmetic) .. 100 (release blocker). Transparent, additive scoring."""
    w=_words(issue.title+" "+issue.body); score=10
    if classify(issue)=="security": score+=50
    if w & {"crash","panic","corrupt","data"}: score+=25
    if w & {"regression","broken","fails","fail"}: score+=15
    if w & {"timeout","leak","exception"}: score+=10
    if "blocker" in [l.lower() for l in issue.labels]: score+=40
    if classify(issue) in ("feature","question"): score=min(score,35)
    return min(score,100)

def fingerprint(issue:Issue)->str:
    """Duplicate fingerprint: normalized title tokens, order independent."""
    toks=sorted(_words(issue.title)-{"the","a","an","in","on","when","with","to"})
    return hashlib.sha256(" ".join(toks).encode()).hexdigest()[:12]

def triage(issues):
    seen={}; rows=[]
    for i in issues:
        fp=fingerprint(i); dup=seen.get(fp); seen.setdefault(fp,i.title)
        rows.append({"title":i.title,"kind":classify(i),"severity":severity(i),
                     "fingerprint":fp,"duplicate_of":dup,
                     "release_blocker":severity(i)>=70})
    rows.sort(key=lambda r:-r["severity"])
    return rows

def report(rows)->str:
    blockers=[r for r in rows if r["release_blocker"]]
    lines=["# QA Sentinel triage report","",
           f"Issues: {len(rows)}  Release blockers: {len(blockers)}","",
           "| Severity | Kind | Title | Duplicate of |","|---:|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['severity']} | {r['kind']} | {r['title']} | {r['duplicate_of'] or '-'} |")
    lines+=["","Verdict: "+("DO NOT SHIP until blockers are resolved." if blockers else "No release blockers found.")]
    return "\n".join(lines)

class OpenMinionRunner:
    """Adapter over the OpenMinion 0.1 CLI. `run_fn` is injectable for tests."""
    def __init__(self, run_fn=None, timeout=120, config=None):
        self.timeout=timeout
        # OpenMinion 0.1.27 resolves its config relative to the working
        # directory (<cwd>/.openminion/agents.json) and exits 2 from any
        # other folder, even when ~/.openminion/agents.json exists.
        # Passing --config explicitly makes the adapter cwd-independent.
        self.config=config or os.environ.get("OPENMINION_CONFIG") or os.path.expanduser("~/.openminion/agents.json")
        def _run(prompt):
            cmd=["openminion"]
            if self.config and os.path.exists(self.config):
                cmd+=["--config",self.config]
            cmd+=["run",prompt]
            return subprocess.run(cmd,capture_output=True,text=True,timeout=self.timeout,check=True).stdout
        self.run_fn=run_fn or _run
    def explain(self, rows)->str:
        prompt=("You are QA Sentinel. Explain this triage result in 5 bullet points, "
                "naming the release blockers first. Data: "+json.dumps(rows))
        return self.run_fn(prompt).strip()

DEMO=[Issue("Crash on startup after update","panic and data corrupt on launch",["blocker"]),
      Issue("Token leak in session log","auth token printed to log"),
      Issue("Add dark mode","feature request"),
      Issue("Crash on startup after update","same panic again"),
      Issue("How do I export reports?","question about docs")]

def main(argv=None):
    p=argparse.ArgumentParser(description="QA Sentinel triage agent")
    p.add_argument("--file",help="JSON list of {title,body,labels}")
    p.add_argument("--openminion",action="store_true",help="also ask OpenMinion to explain the report")
    a=p.parse_args(argv)
    issues=DEMO
    if a.file:
        issues=[Issue(**{k:v for k,v in d.items() if k in Issue.__dataclass_fields__})
                for d in json.loads(open(a.file).read())]
    rows=triage(issues); print(report(rows))
    if a.openminion:
        try: print("\n## OpenMinion explanation\n"+OpenMinionRunner().explain(rows))
        except Exception as e: print(f"\nOpenMinion unavailable ({e}); deterministic report above still stands.",file=sys.stderr)
    return 0
if __name__=="__main__": raise SystemExit(main())
