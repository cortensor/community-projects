"""Command line of the measurement.

    python -m examples.long_brief --provider stub-portal --runs 20 --fail replay
    python -m examples.long_brief --provider portal --preflight
    python -m examples.long_brief --provider portal --runs 20 --out runs/long_brief/portal

Exit code 0 when the run (or the preflight) went through, 2 when it could not start: a
missing key, a model the provider does not offer, options that do not go together, or a
folder that was started with other settings. A run that was interrupted continues when the
same command is given its folder with --out; without --out every run gets a new folder.

A live provider with a request allowance (the Portal) is paced to it: the record of what
was sent is kept in runs/quota/, shared by every run from this folder. Exit code 3 when
the allowance has no room for hours; the same command continues the run later.
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx

from examples.long_brief.profiles import PROFILES, MissingKey, allowance_for
from examples.long_brief.run import MODES, BadSettings, SettingsChanged, preflight, render, run
from outlast.testing.quota import QuotaSpent
from outlast.workflow import MODEL_ATTEMPTS


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m examples.long_brief", description=__doc__.splitlines()[0])
    parser.add_argument("--provider", required=True, choices=sorted(PROFILES))
    parser.add_argument("--runs", type=int, default=20, help="how many briefs (default 20)")
    parser.add_argument("--out", type=Path, help="run folder (default runs/long_brief/<time>-<provider>)")
    parser.add_argument("--modes", default=None,
                        help=f"comma-separated, from {','.join(MODES)} (default: all offline; one_shot,durable live)")
    parser.add_argument("--fail", default="none", help="built-in stub: none, replay or flat:<share> (default none)")
    parser.add_argument("--reply", default="plain", help="built-in stub: plain or respond (default plain)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--budget", type=int, default=MODEL_ATTEMPTS,
                        help=f"attempts one turn of the job may use (default {MODEL_ATTEMPTS})")
    parser.add_argument("--clock-speed", type=float, default=None,
                        help="offline: how much faster the waits between tries pass (default 600)")
    parser.add_argument("--no-lean", action="store_true", help="leave OpenMinion's settings as its setup wrote them")
    parser.add_argument("--upstream", default=None, help="send requests to this base URL instead of the profile's")
    parser.add_argument("--preflight", action="store_true",
                        help="only ask the provider whether it offers the profile's model")
    parser.add_argument("--quota-dir", type=Path, default=Path("runs") / "quota",
                        help="where the record of the provider's request allowance is kept (default runs/quota)")
    args = parser.parse_args(argv)
    profile = PROFILES[args.provider]

    try:
        if args.preflight:
            offered_it, offered = preflight(profile, upstream=args.upstream)
            if not offered_it:
                print(f"preflight: the provider does not offer {profile.model}. It offers: "
                      f"{', '.join(offered) or 'nothing'}", file=sys.stderr)
                return 2
            print(f"preflight: {profile.model} is offered" if offered else "preflight: no provider to ask (built-in stub)")
            return 0
        out = args.out or Path("runs") / "long_brief" / f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{profile.name}"
        modes = tuple(part.strip() for part in args.modes.split(",")) if args.modes is not None else None
        quota = allowance_for(profile, args.quota_dir) if args.upstream is None else None
        report = run(profile, runs=args.runs, out=out, modes=modes, upstream=args.upstream, lean=not args.no_lean,
                     fail=args.fail, seed=args.seed, reply=args.reply, budget=args.budget,
                     clock_speed=args.clock_speed, quota=quota)
    except (MissingKey, BadSettings, SettingsChanged) as exc:
        print(f"long_brief: {exc}", file=sys.stderr)
        return 2
    except httpx.HTTPError as exc:
        print(f"long_brief: the provider could not be asked ({type(exc).__name__})", file=sys.stderr)
        return 2
    except QuotaSpent as exc:
        print(f"long_brief: {exc}. Run the same command again then to continue.", file=sys.stderr)
        return 3
    except KeyboardInterrupt:
        # Without --out the folder is named after the time: the same command would start anew.
        how = "Run the same command again to continue." if args.out else f"To continue this run, add: --out {out}"
        print(f"long_brief: stopped. {how}", file=sys.stderr)
        return 130
    print(render(report))
    print(f"run folder: {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
