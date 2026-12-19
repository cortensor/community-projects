# The demo, run again and again

`make demo` is a race on purpose: two services, a stand-in model that fails half its requests, and a SIGKILL in the middle. One green run says little, so the demo was run many times in parallel lanes on one machine (macOS 26.2, arm64, Python 3.12.16, openminion 0.1.27). Each lane ran `python -m examples.farmhand demo` again and again and stopped at its first failure. Offline, stand-in model.

| Version of Outlast | Runs | Passed | Failed | Record |
| --- | ---: | ---: | ---: | --- |
| Before the start lock: two agents could build their runtimes at the same moment | 87 | 82 | 5 | [before-start-lock.txt](demo-repeats/before-start-lock.txt) |
| With the start lock, first version (it called a private method of `Agent`) | 100 | 100 | 0 | [with-start-lock.txt](demo-repeats/with-start-lock.txt) |
| With the start lock as it is now: one runtime at a time through the public `APIRuntime` | 30 | 30 | 0 | [public-runtime-route.txt](demo-repeats/public-runtime-route.txt) |

## The five failures before the start lock

In all five the office process was dead when the demo gave up waiting ([before-start-lock-failures.txt](demo-repeats/before-start-lock-failures.txt)). The first three runs were made before the demo printed how the office ended; the last two say `ended by signal 10`, which is SIGBUS on macOS. macOS wrote a crash report for each of the five: SIGBUS with the crashed thread inside SQLite's WAL index code, `walIndexAppend` in four and `walIndexReadHdr` in one ([crash-reports.txt](demo-repeats/crash-reports.txt)). This is finding 3 of [WHAT_WE_LEARNED.md](../../WHAT_WE_LEARNED.md) and the draft report [U8](../upstream/U8-concurrent-agent-start.md).

## What these runs do not show

- They are runs on one machine on one day. A race that did not show in 100 runs can still exist.
- The stand-in model always answers well; only its requests fail.
- On Linux the demo runs once per push in CI, not in a loop.
- While the third row was first being measured, two of 24 runs failed because a source file was being edited under them (`NameError` in the office's log). Those 24 runs were thrown away and the row above was measured again on the finished code.
