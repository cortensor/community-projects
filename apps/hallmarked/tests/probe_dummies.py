"""Dummy probes for tests/test_probes_base.py; imported by the probe subprocess through sys_path."""
import os
import subprocess
import sys
import time

from hallmarked.probes.base import ProbeContext, ProbeResult

FAKE_KEY = "sk-abcdefghijklmnopqrstuvwxyz0123"


def _ok(ctx: ProbeContext, name: str, **kw) -> ProbeResult:
    return ProbeResult(block="dummy", name=name, status=kw.pop("status", "worked"), reason=kw.pop("reason", ""),
                       provider=ctx.provider, model=ctx.model, duration_ms=None, details=kw.pop("details", {}))


class Succeeds:
    block, name, needs_live = "dummy", "succeeds", False

    def run(self, ctx):
        with ctx.log.call("dummy", "op", ctx.provider, ctx.model):
            pass
        return _ok(ctx, self.name, details={"home_exists": ctx.home.is_dir()})


class Raises:
    block, name, needs_live = "dummy", "raises", False

    def run(self, ctx):
        raise RuntimeError(f"boom\nsecond line with {FAKE_KEY}")


class Sleeps:
    block, name, needs_live = "dummy", "sleeps", False

    def run(self, ctx):
        # a grandchild in the same process group: only a group kill removes it
        grand = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        with open(os.environ["HALLMARKED_TEST_PIDFILE"], "w") as fh:
            fh.write(f"{os.getpid()} {grand.pid}")
        time.sleep(60)
        return _ok(ctx, self.name)


class PrintsKey:
    block, name, needs_live = "dummy", "prints_key", False

    def run(self, ctx):
        print(f"my key is {FAKE_KEY}")
        with ctx.log.call("dummy", "op", ctx.provider, ctx.model) as rec:
            rec["message"] = f"used {FAKE_KEY}"
        return _ok(ctx, self.name, details={"echoed": FAKE_KEY, "nested": [{"k": f"Bearer {FAKE_KEY}"}]})


class NeedsLive:
    block, name, needs_live = "dummy", "needs_live", True

    def run(self, ctx):
        return _ok(ctx, self.name)


class Garbage:
    block, name, needs_live = "dummy", "garbage", False

    def run(self, ctx):
        return {"status": "great", "reason": "x"}


class HardCrash:
    block, name, needs_live = "dummy", "hard_crash", False

    def run(self, ctx):
        sys.stderr.write(f"fatal with {FAKE_KEY}\nsecond line\n")
        sys.stderr.flush()
        os._exit(3)


DUMMIES = [f"probe_dummies:{n}" for n in ("Succeeds", "Raises", "Sleeps", "PrintsKey", "HardCrash")]


class PrintsEnvKey:
    block, name, needs_live = "dummy", "prints_env_key", False

    def run(self, ctx):
        return _ok(ctx, self.name, details={"v": os.environ.get("FAKE_PROVIDER_API_KEY")})
