"""Allow ``python -m pr_saring ...`` to run the CLI."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
