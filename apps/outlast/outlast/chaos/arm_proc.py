"""Entry point for one process of one arm: python -m outlast.chaos.arm_proc --arm ... --role ..."""

from __future__ import annotations

from outlast.chaos.common import parser


def main() -> None:
    args = parser().parse_args()
    args.dir.mkdir(parents=True, exist_ok=True)
    if args.arm == "outlast":
        from outlast.chaos import outlast_arm as arm
    else:
        from outlast.chaos import baseline as arm
    (arm.run_worker if args.role == "worker" else arm.run_sender)(args)


if __name__ == "__main__":
    main()
