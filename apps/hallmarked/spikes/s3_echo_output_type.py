"""S3: does the echo provider exercise Agent + output_type offline, and how does recovery behave?"""
import json
import os
import sys
import tempfile

import subprocess

os.environ.setdefault("OPENMINION_HOME", tempfile.mkdtemp(prefix="om-s3-"))
# A fresh home has no config; the SDK raises ConfigManagerError instead of defaulting.
subprocess.run([os.path.join(os.path.dirname(sys.executable), "openminion"), "config", "init"],
               check=True, capture_output=True)

from openminion import Agent, AgentOutputValidationError  # noqa: E402

from hallmarked.models import Finding, Review  # noqa: E402

sys.path.insert(0, os.path.dirname(__file__))
from scrub import scrub  # noqa: E402

REVIEW = {"summary": "s", "no_issues_found": False, "findings": [{
    "file": "a.py", "line_start": 2, "line_end": 2, "quote": "value = compute_total()",
    "claim": "c", "severity": "major", "severity_reason": "r"}]}
VALID = json.dumps(REVIEW)
CASES = {
    "1 valid review JSON (control)": (Review, VALID),
    "2 JSON wrapped in prose": (Review, "Here is my review:\n" + VALID + "\nThanks."),
    "3 first object is not the review": (Review, '{"note": "draft"} then the real one: ' + VALID),
    "4 top-level list, output_type=Review": (Review, json.dumps(REVIEW["findings"])),
    "5 >12000 chars then valid review": (Review, ("x " * 6500) + VALID),
    "6 top-level list, output_type=list[Finding]": (list[Finding], json.dumps(REVIEW["findings"])),
}


def run_case(name, output_type, text):
    with Agent(output_type=output_type, instructions="Return the review JSON.") as agent:
        try:
            result = agent.run(text)
        except AgentOutputValidationError as exc:
            return {"case": name, "outcome": "raised AgentOutputValidationError",
                    "detail": scrub(str(exc))[:200], "raw_text_head": (exc.raw_text or "")[:80]}
        except Exception as exc:  # noqa: BLE001
            return {"case": name, "outcome": f"raised {type(exc).__name__}", "detail": scrub(str(exc))[:200]}
        out = result.output
        info = {"case": name, "outcome": f"returned {type(out).__name__}",
                "text_head": (result.text or "")[:80].replace("\n", " "),
                "text_len": len(result.text or "")}
        if isinstance(out, list):
            info["list_len"] = len(out)
            info["first_items"] = repr(out[:3])
        if isinstance(out, Review):
            info["findings"] = len(out.findings)
        stats = getattr(result, "stats", None)
        if stats is not None and name.startswith("1"):
            info["stats"] = scrub(repr(stats))[:400]
        return info


if __name__ == "__main__":
    print("OPENMINION_HOME", os.environ["OPENMINION_HOME"])
    for name, (otype, text) in CASES.items():
        print(json.dumps(run_case(name, otype, text)))
