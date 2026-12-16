import click

seen = {}


class Source(click.ParamType):
    name = "source"

    def convert(self, value, param, ctx):
        seen[param.name] = ctx.get_parameter_source(param.name)
        return value


@click.command
@click.option('--default', type=Source(), default='/tmp/file')
@click.option('--nodefault', type=Source())
def main(default, nodefault):
    pass


# No arguments: the option with a default should report DEFAULT.
seen.clear()
main.main(args=[], standalone_mode=False)
assert seen.get("default") == click.core.ParameterSource.DEFAULT, (
    "get_parameter_source() returns None inside ParamType.convert "
    "(default case): got %r" % (seen.get("default"),)
)

# Values on the command line should report COMMANDLINE.
seen.clear()
main.main(args=["--default", "cli", "--nodefault", "cli"], standalone_mode=False)
for name in ("default", "nodefault"):
    assert seen.get(name) == click.core.ParameterSource.COMMANDLINE, (
        "get_parameter_source() returns None inside ParamType.convert "
        "(command line case, %s): got %r" % (name, seen.get(name))
    )
