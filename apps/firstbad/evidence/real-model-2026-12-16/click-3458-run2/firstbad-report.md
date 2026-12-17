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
| 8.0.0 | cant_run | AttributeError: 'function' object has no attribute 'main' | 0.2 |
| 8.0.1 | cant_run | AttributeError: 'function' object has no attribute 'main' | 0.2 |
| 8.0.2 | cant_run | AttributeError: 'function' object has no attribute 'main' | 0.2 |
| 8.0.3 | cant_run | AttributeError: 'function' object has no attribute 'main' | 0.2 |
| 8.0.4 | cant_run | AttributeError: 'function' object has no attribute 'main' | 0.2 |
| 8.1.0 | ok | test passed | 0.2 |
| 8.1.7 | ok | test passed | 0.2 |
| 8.3.0 | ok | test passed | 0.2 |
| 8.3.2 | ok | test passed | 0.2 |
| 8.3.3 | ok | test passed | 0.2 |
| 8.4.0 | bug | AssertionError: get_parameter_source() returns None inside convert(): default=None cli_default=None cli_nodefault=None | 0.2 |
| 8.4.1 | ok | test passed | 0.2 |
| 8.4.2 | ok | test passed | 0.2 |
| 8.5.1 | ok | test passed | 0.2 |

## Test FirstBad's agent wrote

Symptom: `get_parameter_source() returns None inside convert()`. Versions of the test: 1.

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

