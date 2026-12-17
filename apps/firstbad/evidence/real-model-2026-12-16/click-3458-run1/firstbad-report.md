# FirstBad report: click

Test: `firstbad_test.py`

| | |
| --- | --- |
| Still broken on latest | no (8.5.1) |
| Broke in | 8.4.0 |
| Fixed in | 8.4.1 |
| Affected | >=8.4.0,<8.4.1 |
| Advice | Upgrade to 8.4.1 or later. |

```
8.0.0                                                               8.5.1
?  ?  ?  ?  ?  .                    .           .     .  .  x  .  .     .
                                                            ^  ^
                                                            broke in 8.4.0
x bug   . ok   ? couldn't run   (blank) not tested
```

## Every release tested

| Release | Verdict | Reason | Seconds |
| --- | --- | --- | --- |
| 8.0.0 | cant_run | AttributeError: 'function' object has no attribute 'main' | 1.6 |
| 8.0.1 | cant_run | AttributeError: 'function' object has no attribute 'main' | 1.6 |
| 8.0.2 | cant_run | AttributeError: 'function' object has no attribute 'main' | 1.8 |
| 8.0.3 | cant_run | AttributeError: 'function' object has no attribute 'main' | 1.7 |
| 8.0.4 | cant_run | AttributeError: 'function' object has no attribute 'main' | 1.6 |
| 8.1.0 | ok | test passed | 1.5 |
| 8.1.7 | ok | test passed | 1.6 |
| 8.3.0 | ok | test passed | 1.6 |
| 8.3.2 | ok | test passed | 1.6 |
| 8.3.3 | ok | test passed | 0.2 |
| 8.4.0 | bug | AssertionError: get_parameter_source() returns None inside ParamType.convert (default case): got None | 0.2 |
| 8.4.1 | ok | test passed | 0.2 |
| 8.4.2 | ok | test passed | 1.7 |
| 8.5.1 | ok | test passed | 0.2 |

## Test FirstBad's agent wrote

Symptom: `get_parameter_source() returns None inside ParamType.convert`. Versions of the test: 1.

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
```

## Why it changed

> - `get_parameter_source()` is available during eager callbacks and type

This entry (continued on the next line as "conversion again") says `get_parameter_source()` works again during type conversion in 8.4.1, which matches the 8.4.0 bug where it returned None inside `ParamType.convert`.

