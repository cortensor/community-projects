# pallets/click#3458: get_parameter_source() returned None inside ParamType.convert.
# Exits 0 when correct, raises AssertionError when the bug shows.

import click

seen = {}


class Source(click.ParamType):
    name = "source"

    def convert(self, value, param, ctx):
        seen[param.name] = ctx.get_parameter_source(param.name)
        return value


@click.command()
@click.option("--opt", type=Source())
def main(opt):
    pass


main.main(args=["--opt", "cli"], standalone_mode=False)
assert seen["opt"] == click.core.ParameterSource.COMMANDLINE, (
    f"get_parameter_source() is None inside convert: got {seen['opt']!r}"
)
