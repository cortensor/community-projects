"""End-to-end check of firstbad report with a scripted model and real PyPI releases.

No key needed: a local fake model plays the agent (it writes the bundled
openminion#251 test) and the release-notes reader. Installs and runs are real.
Usage: python scripts/e2e_fake_model.py OUT_DIR
"""

import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))
from importlib import resources

from support.fakemodel import FakeModel, call, text, tool_names

code = (resources.files("firstbad") / "demos" / "openminion_251.py").read_text()
QUOTE = (
    "surface typed provider failures after retry exhaustion instead of reporting "
    "successful completion."
)
state = {"i": 0}


def script(body):
    names = tool_names(body)
    sysmsg = " ".join(str(m.get("content")) for m in body["messages"] if m.get("role") == "system")
    if "write_test" in names:
        steps = [
            call("write_test", {"code": code, "symptom": "returned as a normal answer"}, "c1"),
            call("run_test", {"version": "0.1.4"}, "c2"),
            text("Reproduced on 0.1.4."),
        ]
        i = state["i"]
        state["i"] += 1
        return steps[i] if i < len(steps) else text("done")
    if "release notes" in sysmsg.lower() or "RELEASE NOTES" in json.dumps(body["messages"]):
        return text(
            json.dumps(
                {
                    "quote": QUOTE,
                    "why": "This release stopped reporting provider failures as successes.",
                }
            )
        )
    return text(json.dumps({"ok": True}))


work = Path(sys.argv[1])
home = work / "om-home"
env = dict(
    os.environ,
    OPENMINION_HOME=str(home),
    OPENMINION_DATA_ROOT=str(home / ".om"),
    OPENAI_API_KEY="dummy",
    NO_PROXY="127.0.0.1,localhost",
    no_proxy="127.0.0.1,localhost",
)
subprocess.run(
    [sys.executable, "-m", "openminion", "config", "init", "--provider", "openai"],
    check=True,
    capture_output=True,
    env=env,
)
cfgp = home / ".openminion" / "agents.json"
with FakeModel(script) as fm:
    cfg = json.loads(cfgp.read_text())
    cfg["providers"]["openai"].update(base_url=fm.base_url, model="fake")
    cfgp.write_text(json.dumps(cfg))
    report = (
        "Provider connection failure is returned as a successful answer "
        "(run_state=completed, no exception). Seen on openminion 0.1.4."
    )
    rc = subprocess.run(
        [
            sys.executable,
            "-m",
            "firstbad",
            "report",
            report,
            "--package",
            "openminion",
            "--from",
            "0.1.0",
            "--config",
            str(cfgp),
            "--agent-id",
            "openminion",
            "--yes",
            "--plain",
            "--out",
            str(work / "out"),
        ],
        env=env,
    ).returncode
    print("EXIT", rc, "model requests:", len(fm.requests))
