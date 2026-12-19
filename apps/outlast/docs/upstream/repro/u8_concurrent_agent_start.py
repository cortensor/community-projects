# Agents that first run at the same moment in one process break each other: the storage
# migrations run at every agent's first run, with a snapshot each time and no lock.
#
#   python docs/upstream/repro/u8_concurrent_agent_start.py              # the failure
#   python docs/upstream/repro/u8_concurrent_agent_start.py --with-lock  # the same, with the proposed fix
#
# Offline: a local stand-in model, a temporary OPENMINION_HOME per trial. About a minute.
# --with-lock changes nothing on disk: each child process wraps MigrationRunner.migrate in
# one lock before its agents run, which is the fix proposed in the issue.
import collections
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.metadata import version
from pathlib import Path

TRIALS, THREADS, RUNS_EACH = 4, 2, 40
WITH_LOCK = "--with-lock" in sys.argv[1:]

CHILD = r"""
import collections, sys, threading
from openminion import Agent

threads, each = int(sys.argv[1]), int(sys.argv[2])
seen, lock = collections.Counter(), threading.Lock()

if sys.argv[3:] == ["lock"]:  # the proposed fix: one storage migration at a time in this process
    from openminion.modules.storage.migrations.runner import MigrationRunner
    one_at_a_time, migrate = threading.Lock(), MigrationRunner.migrate
    def locked(self, *args, **kwargs):
        with one_at_a_time:
            return migrate(self, *args, **kwargs)
    MigrationRunner.migrate = locked

def runs():
    for _ in range(each):
        try:
            with Agent(instructions="Be brief.") as agent:
                agent.run("say hi")
            outcome = "ok"
        except Exception as exc:
            outcome = f"{type(exc).__name__}: {str(exc).splitlines()[0][:110]}"
        with lock:
            seen[outcome] += 1

workers = [threading.Thread(target=runs) for _ in range(threads)]
for worker in workers: worker.start()
for worker in workers: worker.join()
for outcome, count in seen.most_common():
    print(f"{count}\t{outcome}", flush=True)
"""


class StubModel(BaseHTTPRequestHandler):  # offline OpenAI-compatible endpoint; always says "hello"
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.wfile.write(b'HTTP/1.0 200 OK\r\n\r\n{"choices": [{"message": {"content": "hello"}}]}')

    def log_message(self, *args):
        pass


def new_home(base_url: str) -> dict[str, str]:
    home = tempfile.mkdtemp(prefix="u8-")
    env = {**os.environ, "OPENMINION_HOME": home, "OPENAI_COMPATIBLE_API_KEY": "offline"}
    cli = [sys.executable, "-m", "openminion", "setup", "--provider", "custom-openai-compatible"]
    cli += ["--model", "stub", "--no-chat", "--base-url", base_url]
    subprocess.run(cli, env=env, capture_output=True, check=True)
    return env


def snapshots(env: dict[str, str]) -> list[Path]:
    return sorted(Path(env["OPENMINION_HOME"]).rglob("*.bak/*.sqlite"))


def agents(env: dict[str, str], threads: int, each: int) -> subprocess.CompletedProcess:
    command = [sys.executable, "-X", "faulthandler", "-c", CHILD, str(threads), str(each)]
    command += ["lock"] if WITH_LOCK else []
    return subprocess.run(command, env=env, capture_output=True, text=True)


stub = ThreadingHTTPServer(("127.0.0.1", 0), StubModel)
threading.Thread(target=stub.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{stub.server_port}/v1"
print(f"openminion {version('openminion')}, {THREADS} threads"
      + (", with the proposed lock around MigrationRunner.migrate" if WITH_LOCK else ""))

# 1. One agent after another: what each first run leaves on disk.
env = new_home(url)
before = snapshots(env)
agents(env, 1, 3)
new = [path for path in snapshots(env) if path not in before]
print(f"3 agents, one after another: {len(new)} new snapshot files, {sum(p.stat().st_size for p in new)} bytes")
for folder in sorted({path.parent for path in new}):
    print(f"  {folder.relative_to(env['OPENMINION_HOME'])}")

# 2. Agents first running at the same time, from two threads of one process.
failed = total = killed = broken = 0
for trial in range(1, TRIALS + 1):
    env = new_home(url)
    done = agents(env, THREADS, RUNS_EACH)
    outcomes = collections.Counter()
    for line in done.stdout.splitlines():
        count, _, outcome = line.partition("\t")
        outcomes[outcome] += int(count)
    total += THREADS * RUNS_EACH
    failed += THREADS * RUNS_EACH - outcomes["ok"]
    print(f"trial {trial}: exit code {done.returncode}, {outcomes['ok']} of {THREADS * RUNS_EACH} runs answered")
    for outcome, count in outcomes.most_common():
        if outcome != "ok":
            print(f"  {count} x {outcome}")
    if done.returncode < 0:
        killed += 1
        fatal = [n for n, line in enumerate(done.stderr.splitlines()) if "Fatal Python error" in line]
        for line in done.stderr.splitlines()[fatal[0]:fatal[0] + 14] if fatal else []:
            print(f"  | {line}")
    after = agents(env, 1, 1).stdout.strip().replace("\t", " x ")  # is the home still usable?
    broken += "1 x ok" not in after
    print(f"  one more agent in the same home afterwards: {after or 'no answer'}")
print(f"runs that failed: {failed} of {total}; processes killed by a signal: {killed} of {TRIALS}; "
      f"homes unusable afterwards: {broken} of {TRIALS}")
