I checked this against 14 of 25 releases of `click` with [FirstBad](https://github.com/Investorquab/firstbad).

- **Still broken on latest:** no (8.5.1)
- **Broke in:** 8.4.0
- **Fixed in:** 8.4.1
- **Affected:** >=8.4.0,<8.4.1
- **Advice:** Upgrade to 8.4.1 or later.

Releases where the test couldn't run (not counted): 8.0.0, 8.0.1, 8.0.2, 8.0.3, 8.0.4

<details><summary>Test used</summary>

```python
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

PS = click.core.ParameterSource

main.main(args=[], standalone_mode=False)
default_src = seen.get('default')
main.main(args=['--default', 'cli', '--nodefault', 'cli'], standalone_mode=False)
cli_default_src = seen.get('default')
cli_nodefault_src = seen.get('nodefault')

if default_src is None or cli_default_src is None or cli_nodefault_src is None:
    raise AssertionError("get_parameter_source() returns None inside convert(): default=%r cli_default=%r cli_nodefault=%r" % (default_src, cli_default_src, cli_nodefault_src))

assert default_src == PS.DEFAULT, "unexpected source for default: %r" % (default_src,)
assert cli_default_src == PS.COMMANDLINE, "unexpected source for --default: %r" % (cli_default_src,)
assert cli_nodefault_src == PS.COMMANDLINE, "unexpected source for --nodefault: %r" % (cli_nodefault_src,)
```

</details>
