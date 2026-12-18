# FocusWitness

FocusWitness turns a keyboard focus-restoration complaint into an independently verified Playwright regression test. It covers dismissal and focus return for one same-document modal in reviewed local static builds.

[Public source](https://github.com/saurabhduhariya/FocusWitness) · [Watch the 4:54 demo](https://youtu.be/L_Ph8JUyNQ0) · [Installation and reproduction](https://github.com/saurabhduhariya/FocusWitness/blob/7be53145cb9a566f2ea89e99f8f0a694653375a8/docs/JUDGE_SETUP.md)

## How it works

A person confirms the expected focus behavior. An OpenMinion 0.1.26 agent uses two scoped tools to observe controls on the candidate and try a bounded keyboard prefix. The host validates the proposal and replays the interaction in fresh sandboxed Chromium contexts. One generated pytest file must fail at the focus assertion on the candidate and pass on the reference before the application can produce a paired witness. Export requires separate approval.

In the genuine Gemini 3.5 Flash-Lite run, the agent used the **Finance** group to identify the intended **Manage access** button. Escape closed the dialog in both builds. Candidate focus landed on Engineering and reference focus returned to Finance. The identical test failed all three candidate trials and passed all three reference trials. [Runnable case](https://github.com/saurabhduhariya/FocusWitness/tree/7be53145cb9a566f2ea89e99f8f0a694653375a8/examples/team-permissions) · [Saved live receipt](https://github.com/saurabhduhariya/FocusWitness/blob/7be53145cb9a566f2ea89e99f8f0a694653375a8/evidence/phase-16/team-permissions.md)

## Run the key-free example

Follow the installation card to set up FocusWitness, sandboxed Chromium, and the detached pytest environment. Run these commands with the installed application on your PATH.

```bash
focuswitness inspect recorded-run
focuswitness verify recorded-run --fresh-browser
focuswitness check-export recorded-run --shuffle-rows
```

The packaged booking recording is synthetic. Fresh replay and the detached tests execute locally without a provider key.

[Building blocks tested](BUILDING_BLOCKS_TESTED.md) · [What we learned](WHAT_WE_LEARNED.md) · [Status and limitations](STATUS.md) · [Release](RELEASE.md) · [MIT license](LICENSE.md)
