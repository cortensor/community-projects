import time, sys
from openminion import Agent
t=time.time()
with Agent(instructions="Answer in one short sentence.", session_id="probe-hello") as a:
    print("agent open", round(time.time()-t,1), flush=True)
    r = a.run("Say hello and name the model you are.")
    print("TEXT:", r.text)
    print("META:", {k: r.metadata.get(k) for k in list(r.metadata)[:15]} if r.metadata else None)
print("total", round(time.time()-t,1))
