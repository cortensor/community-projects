# FirstBad report: openminion

Test: `openminion_251.py`

| | |
| --- | --- |
| Still broken on latest | no (0.1.27) |
| Broke in | 0.1.1 or earlier (no older release showed a result) |
| Fixed in | 0.1.5 |
| Affected | >=0.1.1,<0.1.5 |
| Advice | Upgrade to 0.1.5 or later. |

```
0.1.0                                                                       0.1.27
?  x        x  .     .                    .                                      .
   ^           ^
   since 0.1.1 fixed in 0.1.5
x bug   . ok   ? couldn't run   (blank) not tested
```

## Every release tested

| Release | Verdict | Reason | Seconds |
| --- | --- | --- | --- |
| 0.1.0 | cant_run | TypeError: Agent.__init__() got an unexpected keyword argument 'config_path' | 35.1 |
| 0.1.1 | bug | AssertionError: provider failure returned as a normal answer (run_state='completed', text='openminion: The configured model provider failed before it could return a decisi') | 64.1 |
| 0.1.4 | bug | AssertionError: provider failure returned as a normal answer (run_state='completed', text='openminion: The configured model provider failed before it could return a decisi') | 61.7 |
| 0.1.5 | ok | test passed | 59.5 |
| 0.1.7 | ok | test passed | 61.1 |
| 0.1.14 | ok | test passed | 61.6 |
| 0.1.27 | ok | test passed | 102.5 |

## Notes

- Older releases couldn't run the test: 0.1.0.
