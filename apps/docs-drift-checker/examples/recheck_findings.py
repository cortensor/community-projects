"""Re-check findings 1, 3, 10 on the installed OpenMinion version (3-4 model calls)."""
import time
import openminion
from openminion import Agent, tool

print("openminion", openminion.__version__ if hasattr(openminion, "__version__") else "?")

@tool()
def save_note(text: str) -> str:
    """Save a note. Needs approval."""
    return "saved"

# finding 1: 1-argument approval callback
try:
    with Agent(instructions="You are helpful.", tools=[save_note]) as a:
        r = a.run("Call save_note with text 'hi'.", approval_callback=lambda name: True, timeout_seconds=120)
        print("#1 reply:", repr(r.text)[:160])
except Exception as e:
    print("#1 raised:", type(e).__name__, str(e)[:160])

# findings 3 and 10: prefix, thread continuity
with Agent(instructions="You are helpful.", session_id=f"recheck-{time.time_ns()}") as a:
    r1 = a.run("Remember this code word: PELICAN-4817. Reply only OK.", timeout_seconds=120)
    print("#3 prefix:", repr(r1.text)[:40])
    r2 = a.run("What code word did I ask you to remember? Reply with it only.", timeout_seconds=120)
    print("#10 no thread_id:", repr(r2.text)[:80])
