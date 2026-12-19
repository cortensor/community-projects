import subprocess, sys, time, os, signal, tempfile
from openminion.modules.a2a.transport import HTTPTransport
from openminion.modules.a2a.models import Envelope
from openminion.modules.a2a.runtime import A2ARuntime
from openminion.modules.a2a.storage.store import SQLiteStateStore
from openminion.modules.a2a.storage.memory import MemoryAuditStore
d=tempfile.mkdtemp(dir="."); port=[18801]
def start(name, stale=300, boom="ok"):
    port[0]+=1
    p=subprocess.Popen([sys.executable,"office.py",f"{d}/{name}.db",str(port[0]),str(stale),f"{d}/{name}.log",boom],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
    p.stdout.readline(); time.sleep(.5); return p,HTTPTransport(f"http://127.0.0.1:{port[0]}",token="t"*32)
def env(params,key="tg:1:1",frm="farm.field",type="job.start"):
    return Envelope.new(from_agent=frm,to_agent="farm.office",to_capability=None,type=type,method="ledger.ingest",params=params,idempotency_key=key,timeout_ms=5000)
def wait(t,tid,n=10):
    for _ in range(n*5):
        j=t.job_status(tid)
        if j.is_terminal(): return j
        time.sleep(.2)
    return j
eff=lambda n: open(f"{d}/{n}.log").read().strip().splitlines() if os.path.exists(f"{d}/{n}.log") else []
def tr(f):
    try: return f()
    except Exception as e: return f"{type(e).__name__}: {e}"

print("\n### 1. same key, DIFFERENT params: job_start vs call")
p,t=start("p1")
a=t.job_start(env({"sold":20})); wait(t,a); b=tr(lambda:t.job_start(env({"sold":999})))
print("job same task id:",a==b,"| result returned for sold=999:",wait(t,b).result_inline)
t.call(env({"sold":20},key="c",type="call")); print("sync call ->",tr(lambda:t.call(env({"sold":999},key="c",type="call")).params))
print("### 2. same key, DIFFERENT sender")
c=tr(lambda:t.job_start(env({"secret":"B"},frm="other.agent"))); print("other.agent gets farm.field's job:",c==a,wait(t,c).result_inline)
p.kill()

print("\n### 3. one transient provider failure, then provider recovers, retry same key")
p,t=start("p3",boom="boom"); a=t.job_start(env({"sold":20})); print("first:",wait(t,a).state,wait(t,a).error); p.kill();p.wait()
p,t=start("p3",boom="ok"); b=t.job_start(env({"sold":20})); j=wait(t,b); print("retry after recovery:",j.state,"same task:",a==b,"| effects:",eff("p3")); p.kill()

print("\n### 4. SIGKILL mid-job, restart, retry same key (stale=3s)")
p,t=start("p4",stale=3); a=t.job_start(env({"sold":20,"sleep":60})); time.sleep(1); p.send_signal(signal.SIGKILL);p.wait()
p,t=start("p4",stale=3); b=t.job_start(env({"sold":20,"sleep":60})); print("right after restart:",t.job_status(b).state, "same:",a==b); time.sleep(4); b=t.job_start(env({"sold":20,"sleep":60})); j=t.job_status(b); print("after stale:",j.state,j.error,"| effects:",eff("p4")); p.kill()

print("\n### 5. queued (never started) jobs after SIGKILL: 8 workers, 12 jobs")
p,t=start("p5",stale=3); ids=[t.job_start(env({"n":i,"sleep":60},key=f"k{i}")) for i in range(12)]; time.sleep(1); p.send_signal(signal.SIGKILL);p.wait()
p,t=start("p5",stale=3); time.sleep(4); print("states after restart:",[t.job_status(i).state for i in ids]); print("handlers started:",len(eff("p5")),"of 12"); p.kill()

print("\n### 6. healthy long job + a SECOND runtime opens same store (what a2actl jobs does), stale=3s")
p,t=start("p6",stale=3); a=t.job_start(env({"sold":20,"sleep":8})); time.sleep(5); print("before:",t.job_status(a).state)
rt=A2ARuntime(state_store=SQLiteStateStore(f"{d}/p6.db"),audit_store=MemoryAuditStore(),recovery_stale_heartbeat_sec=3); rt.close()
j=t.job_status(a); print("after 2nd runtime opened store:",j.state,j.error); time.sleep(5); j=t.job_status(a); print("after handler finished:",j.state,"result:",j.result_inline,"| effects:",eff("p6")); p.kill()
