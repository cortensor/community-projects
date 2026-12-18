# What We Learned

1. Config discovery surprised us. `openminion config init` writes
   `~/.openminion/agents.json`, but `openminion run` then looks for
   `<cwd>/.openminion/agents.json` and exits 2 from a project folder.
   An agent embedding OpenMinion as a subprocess hits this immediately.
   Passing `--config` explicitly fixes it; a home-directory fallback or
   a clearer error would fix it for everyone. Details and reproduction
   are in BUILDING_BLOCKS_TESTED.md.

2. The echo provider is a genuinely useful offline path. It let us test
   config init, one-shot execution, subprocess integration and failure
   handling end to end with no key and no cost, before any model is
   involved. More SDKs should ship one.

3. Keeping the decision deterministic and the model advisory made the
   agent easy to test: 9 unit tests cover classification, severity,
   duplicate fingerprints and the adapter contract, and the demo verdict
   is identical with or without OpenMinion available.

4. Failure isolation matters at the subprocess boundary. When the
   OpenMinion turn failed (finding 1), the right behavior was to report
   it and still deliver the triage report, not to fail the whole run.
   We would like a documented exit-code table for `openminion run` so
   embedders can distinguish config errors from provider errors without
   parsing stderr.

5. What we would test next with Portal access: a real model explanation
   of the triage rows, session resume across two triage runs, and the
   memory block for remembering previously seen duplicate fingerprints
   between runs instead of within one list.
