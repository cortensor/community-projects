import os,subprocess,sys,time
from openminion.modules.a2a.transport import HTTPTransport
from openminion.modules.a2a.models import Envelope
import shutil
shutil.rmtree("cli",ignore_errors=True); os.makedirs("cli"); d=os.path.abspath("cli")
open("cli/cfg.yaml","w").write(f"""version: 1
storage:
  state: {{backend: sqlite, path: {d}/state.db}}
  audit: {{backend: sqlite_rotated, root: {d}/audit}}
artifacts: {{root: {d}/art}}
recovery: {{stale_heartbeat_sec: 3}}
""")
p=subprocess.Popen([sys.executable,"office.py","cli/state.db","18850","3","cli/eff.log","ok"],stdout=subprocess.PIPE,text=True); p.stdout.readline(); time.sleep(.5)
t=HTTPTransport("http://127.0.0.1:18850",token="t"*32)
tid=t.job_start(Envelope.new(from_agent="a",to_agent="farm.office",to_capability=None,type="job.start",method="ledger.ingest",params={"sold":20,"sleep":9},idempotency_key="k",timeout_ms=5000))
time.sleep(5); print("before CLI:",t.job_status(tid).state)
r=subprocess.run([os.path.join(os.path.dirname(sys.executable),'a2actl'),"--config","cli/cfg.yaml","agents","list"],capture_output=True,text=True); print("read-only `a2actl agents list` rc",r.returncode,(r.stdout+r.stderr).strip()[:160].replace("\n"," "))
print("after CLI:",t.job_status(tid).state,t.job_status(tid).error); time.sleep(6); j=t.job_status(tid); print("after handler done:",j.state,j.result_inline, open("cli/eff.log").read().split("\n")[:-1]); p.kill()
