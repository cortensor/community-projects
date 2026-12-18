# OpenMinion building blocks tested

| Building block | Observation and evidence mode |
| --- | --- |
| Agent turns and decorated tools | The genuine Gemini team-permissions run completed two `describe_controls` calls and one `try_path` call. It used the returned identities and interaction to ground the plan. |
| Tool exposure, approval and cleanup | SDK controls checked temporary registration, duplicate ownership, denial and exception behavior. Browser checks confirmed that denied or stale paths produced zero keyboard effects. |
| Typed terminal output | A scripted provider turn completed a tool body before malformed final JSON failed validation. In a genuine schema contrast, a typed result still selected the wrong ID. |
| Sessions and deadlines | Offline controls observed a marker in an explicit same-thread continuation and its absence in a fresh session with a separate data root. Cancellation reaped an active browser worker. |
| Provider integration and diagnostics | The native Gemini path keeps signed parts in memory. The synthetic compatibility probe demonstrated where its marker was lost. HTTP receipts, completed tool effects and final verdicts are recorded separately. |

[Full OpenMinion 0.1.26 matrix](https://github.com/saurabhduhariya/FocusWitness/blob/7be53145cb9a566f2ea89e99f8f0a694653375a8/BUILDING_BLOCKS_TESTED.md) · [Key-free probe instructions](https://github.com/saurabhduhariya/FocusWitness/tree/7be53145cb9a566f2ea89e99f8f0a694653375a8/evidence/phase-13)
