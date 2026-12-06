"""Run selected model-scope probes against the local fake provider (offline)."""
import json, os, sys, tempfile
from pathlib import Path
repo = Path(sys.argv[1]); sys.path.insert(0, str(repo))
from minionprobe.core import REGISTRY, ProbeContext, execute
from minionprobe.env import PROVIDERS, isolation_env
from minionprobe.fakeprovider import FakeProvider, FakeScript
from minionprobe.recorder import RECORDER
from minionprobe.runner import _prepare_local_home, _runtime_factory
import minionprobe.probes  # noqa: F401  register
RECORDER.install()
fake = FakeProvider(FakeScript()).start()
base = Path(tempfile.mkdtemp(prefix="mp-fake-"))
home = _prepare_local_home(base, fake)
os.environ.update(isolation_env(home))
ctx = ProbeContext(provider=PROVIDERS["local"], home=home, run_id="fakemodel", out_dir=base,
                   runtime_factory=_runtime_factory(home), log=lambda _m: None, extras={"fake": fake})
out = {}
for pid in sys.argv[2:]:
    r = execute(REGISTRY[pid], ctx)
    out[pid] = {"status": r.status, "checks": [(c.name, c.ok, c.detail[:160]) for c in r.checks]}
ctx.close(); fake.stop()
print(json.dumps(out, indent=1))
