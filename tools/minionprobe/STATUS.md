# Status

Active · v0.1.0 · [@erick785](https://github.com/erick785/minionprobe)

- Tested on macOS arm64 with Python 3.13.5 and OpenMinion 0.1.27. Local HTTP mock passed 7/7 scenarios. [DeepSeek Flash passed 4/4 live cases](BUILDING_BLOCKS_TESTED.md#deepseek-verification).
- Limits include pending WAL snapshots, session history limited to a single runtime and model-dependent structured output. A static fallback is labeled and fails the demo.
- Next steps include provider-specific reliability measurements and tracking [PR #1190](https://github.com/openminion/openminion/pull/1190) and [PR #1191](https://github.com/openminion/openminion/pull/1191).
