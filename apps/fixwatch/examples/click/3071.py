"""pallets/click#3071: default=True on a feature flag is lost when another flag is declared before it."""
import sys

import click


@click.command()
@click.option("--red", "color", flag_value="red")
@click.option("--green", "color", flag_value="green", default=True)
@click.option("--blue", "color", flag_value="blue")
def main(color):
    return color


got = main.main([], standalone_mode=False)
if got is None:
    print("BUG: --green is the default, but the command got None")
    sys.exit(1)
if got != "green":
    sys.exit(f"unexpected value: {got!r}")
print("FIXED: the command got 'green'")
