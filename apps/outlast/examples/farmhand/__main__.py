"""Farmhand: staff reports in English or Pidgin become a ledger the owner can trust.

    python -m examples.farmhand demo                        the whole thing offline, about a minute
    python -m examples.farmhand accuracy --provider groq    how well a real model reads the 30 fixtures
    python -m examples.farmhand office --dir <folder>       the office service on its own
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import tempfile
import threading
import time
from pathlib import Path


def _office(args: argparse.Namespace) -> int:
    from examples.farmhand import ledger
    from examples.farmhand.office import register
    from outlast.a2a_adapter import A2AWorkerEndpoint
    from outlast.backoff import Backoff
    from outlast.clock import Clock
    from outlast.service import JobService
    from outlast.store import JobStore
    from outlast.worker import Worker
    from outlast.workflow import Registry

    token = os.environ.get("OUTLAST_A2A_TOKEN", "")
    if not token.strip():
        print("set OUTLAST_A2A_TOKEN: the office refuses to serve A2A without a token", file=sys.stderr)
        return 2
    if args.provider:
        # A live provider: its own OpenMinion home under --dir, the key read from the environment.
        from examples.long_brief.profiles import PROFILES, MissingKey, build_home

        profile = PROFILES[args.provider]
        try:
            os.environ.update(build_home(profile, args.dir / "home", base_url=profile.upstream))
        except MissingKey as exc:
            print(exc, file=sys.stderr)
            return 2
    clock = Clock()
    store = JobStore(args.dir / "office.db", clock=clock)
    ledger.set_up(store.connection())
    registry = Registry()
    register(
        registry, db_path=store.path, timeout=args.turn_timeout, clock=clock, single_read=args.single_read
    )
    worker = Worker(
        store, registry, pool_size=args.pool, backoff=Backoff(args.retry_base, args.retry_cap),
        poll_interval=0.05, grace_seconds=5.0,
    )
    endpoint = A2AWorkerEndpoint(
        JobService(store, worker), agent_id="office", a2a_db=args.dir / "a2a.db", token=token, port=args.port
    )
    asked = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: asked.set())
    worker.start()
    endpoint.start()
    print(f"port {endpoint.port}", flush=True)
    while not asked.wait(0.2):
        pass
    endpoint.stop()
    worker.stop()
    return 0


def _demo(args: argparse.Namespace) -> int:
    from examples.farmhand import demo

    out = args.out or Path("runs") / "farmhand-demo" / time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    try:
        return demo.run(out, fail_rate=args.fail, seed=args.seed).code
    except TimeoutError as gave_up:  # the message says what each part was doing
        print(f"\nFAIL: {gave_up}", file=sys.stderr)
        return 1


def measure_live(profile, out: Path, *, limit: int | None = None, upstream: str | None = None, quota=None,
                 tries: int = 4) -> dict:
    """The accuracy measurement against a real provider.

    Requests pass through the counting relay (out/relay.jsonl), and when the provider has
    a request allowance (`quota`) every try first waits for room in it. `upstream` sends
    the requests to that base URL in place of the profile's. Every row is saved in
    out/rows.jsonl as it is measured: the same command with the same folder goes on from
    where a stopped run was, and reads again the messages that got no answer. A message is
    tried up to `tries` times in one run.
    """
    from examples.farmhand.accuracy import measure
    from examples.long_brief.brief import TURN_REQUESTS
    from examples.long_brief.profiles import build_home
    from outlast.testing.relay import Relay

    out.mkdir(parents=True, exist_ok=True)
    with Relay(upstream or profile.upstream, log_path=out / "relay.jsonl", quota=quota) as relay:
        env = build_home(profile, out / "home", base_url=relay.url)
        before = {name: os.environ.get(name) for name in env}
        os.environ.update(env)
        try:
            return measure(profile, limit=limit, tries=tries, rows_path=out / "rows.jsonl",
                           before_turn=(lambda: quota.wait(TURN_REQUESTS)) if quota is not None else None)
        finally:
            for name, value in before.items():
                os.environ.pop(name, None) if value is None else os.environ.__setitem__(name, value)


def _accuracy(args: argparse.Namespace) -> int:
    from examples.farmhand.accuracy import measure, render
    from examples.long_brief.profiles import PROFILES, MissingKey, allowance_for, build_home
    from outlast.testing.stub_model import StubModel

    profile = PROFILES[args.provider]
    out = args.out or Path(tempfile.mkdtemp(prefix="farmhand-accuracy-"))
    try:
        if profile.offline:
            from examples.farmhand.reading import load_fixtures
            from examples.farmhand.standin import reader

            with StubModel(script=reader(load_fixtures())) as stub:
                os.environ.update(build_home(profile, out / "home", base_url=stub.url))
                report = measure(profile, limit=args.limit, tries=args.tries)
        else:
            report = measure_live(profile, out, limit=args.limit, tries=args.tries,
                                  quota=allowance_for(profile, args.quota_dir))
    except MissingKey as exc:
        print(exc, file=sys.stderr)
        return 2
    (out / "accuracy.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(render(report))
    print(f"\nFull record: {out / 'accuracy.json'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m examples.farmhand", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)

    demo = commands.add_parser("demo", help="the whole application offline, with a kill in the middle")
    demo.add_argument("--out", type=Path, help="run folder (default runs/farmhand-demo/<time>)")
    demo.add_argument("--fail", type=float, default=0.5, help="share of model requests that fail (default 0.5)")
    demo.add_argument("--seed", type=int, default=7)
    demo.set_defaults(run=_demo)

    office = commands.add_parser("office", help="the office service: job store, worker, A2A endpoint, ledger")
    office.add_argument("--dir", type=Path, required=True, help="folder for office.db and a2a.db")
    office.add_argument("--port", type=int, default=18790, help="A2A port on 127.0.0.1 (0 picks one)")
    office.add_argument("--provider", choices=("groq", "portal", "portal-gemma4"), default=None,
                        help="build an OpenMinion home for this live provider under --dir "
                             "(default: use the OPENMINION_HOME already in the environment)")
    office.add_argument("--pool", type=int, default=2, help="reports worked on at once")
    office.add_argument("--turn-timeout", type=float, default=900.0, help="longest one model turn may take, seconds")
    office.add_argument("--retry-base", type=float, default=5.0, help="first wait after a failed turn, seconds")
    office.add_argument("--retry-cap", type=float, default=300.0, help="longest wait between tries, seconds")
    office.add_argument("--single-read", choices=("commit", "ask_owner"), default="commit",
                        help="a report with one reading only: record it marked, or ask the owner")
    office.set_defaults(run=_office)

    accuracy = commands.add_parser("accuracy", help="read the 30 fixture messages with a provider's model")
    accuracy.add_argument("--provider", required=True, choices=("stub", "stub-portal", "groq", "portal", "portal-gemma4"))
    accuracy.add_argument("--limit", type=int, default=None, help="only the first N messages")
    accuracy.add_argument("--tries", type=int, default=4,
                          help="how often one message is tried in this run before it counts as no answer (default 4)")
    accuracy.add_argument("--out", type=Path, help="folder for the OpenMinion home and accuracy.json")
    accuracy.add_argument("--quota-dir", type=Path, default=Path("runs") / "quota",
                          help="where the record of the provider's request allowance is kept (default runs/quota)")
    accuracy.set_defaults(run=_accuracy)

    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
