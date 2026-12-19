"""#784 freshness: a verb-plus-tool-noun message skips classification and proceeds with the neutral contract.

Accepted fix: PR #787 "restrict freshness bypass to explicit tool requests" (merged 2026-11-18). Its final
revision removed the verb branch entirely, aimed at dotted verb prose ("use file.read documentation ...").
What is tested: the real direct-tool matcher. Bug: it returns a tool name for ordinary prose, plain
("run time estimates for the crawl", "call time on this project") or dotted ("use file.read
documentation to explain its latest behavior", "call task.pause semantics into question using
current docs"). Fixed: all four return None while the explicit "tool time now" still returns "time".
Source: issue text (measured table) + PR #787 discussion.
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

from openminion.modules.brain.bootstrap.freshness_classify import _direct_tool_request_name as match

if match("tool time now") != "time":
    print(f"control failed: 'tool time now' -> {match('tool time now')!r}")
    sys.exit(3)
false_pos = {m: match(m) for m in (
    "run time estimates for the crawl",
    "call time on this project",
    "use file.read documentation to explain its latest behavior",
    "call task.pause semantics into question using current docs",
)}
hits = {m: v for m, v in false_pos.items() if v is not None}
if hits:
    print(f"BUG: prose skips classification: {hits}")
    sys.exit(1)
print(f"FIXED: all 4 prose messages -> None; 'tool time now' -> 'time'")
sys.exit(0)
