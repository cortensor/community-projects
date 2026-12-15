[Watch the 72 second demo](https://youtu.be/YqLb3ph9F7A) · [Standalone repository](https://github.com/whatever0148-cmd/FirstHandoff)

# Find the First Bad Handoff

A conversion can be correct even when the answer is wrong. This local tool shows the first step that changed a quantity and separates later mistakes from errors passed along.

## Try it

1. Open `index.html` in a modern browser. No server or installation is needed.
2. In Fabric order, inspect step 2. Someone copied 240 cm as 240 mm. The correct length is 2400 mm.
3. Choose **Follow the error to step 3**. The next conversion correctly turns 240 mm into 24 cm. The original order was 240 cm.
4. Choose **Export replay**. Open **Import JSON**, select the saved file and choose **Check trace**. The page calculates every verdict again.
5. Try Flour delivery to see an error cancel out. Water sample has no errors.

## Trace format

```json
{"trace":[{"value":"2.4","unit":"m"},{"value":"240","unit":"cm"},{"value":"240","unit":"mm"}]}
```

Entry zero is trusted. Use 3 to 25 entries, a file up to 64 KiB and nonnegative decimal strings with up to 24 digits on each side of the decimal point. Pick one group per trace.

* Length uses mm, cm, m and km.
* Mass uses mg, g and kg.
* Volume uses mL and L.

The browser shifts decimal digits to compute each expected value. It checks the result separately with scaled integers. The Python verifier uses fractions and its own unit table. Each step compares with both the preceding entry and entry zero. A replay stores these comparisons in checks, plus firstBadStep or null. Import uses only trace. The Python check also rejects conflicting saved verdicts.

Only exact conversions are supported. There is no rounding allowance, source validation or proof of authorship. The page keeps the current trace in memory. Reloading clears it. Examples are handwritten.

## Reproduce the checks

Run from the project folder. Swift requires macOS with WebKit. The verifier uses the Python standard library.

```sh
swift qa/check.swift
python3 -B -S -m qa.test
python3 -B -S adapter.py --check qa/replay.json
```

Passed in an isolated WKWebView at 1280 by 870 and 390 by 950 with no horizontal overflow. The narrow run checked step navigation, recovery, a clean trace, invalid input, a false saved verdict, the export link, replay import, a generated file input and mixed units. The harness captures the replay directly and intercepts the download link. It does not test the operating system save dialogue.

All four Python tests passed, including exact agreement with the browser replay, extreme decimals, recovery and invalid entries. See [desktop](qa/desktop.png), [narrow](qa/narrow.png) and [replay](qa/replay.json).

## Reproduce the Gemini run

Open index.html, choose Import JSON and load qa/live.json. This saved run used OpenMinion 0.1.27 with Gemini 3.5 Flash Lite. The model converted 2.4 m to 240 cm and then 2400 mm. Both conversions passed. The fabric and flour examples are separate fixtures that demonstrate failures. A replay proves the arithmetic only.

For a fresh run use Python 3.12, supply GEMINI_API_KEY through your private environment and check your free quota. The SDK may store session state locally. Only the fixed conversion prompts go to the provider through the SDK. Browser uploads stay in your tab.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install openminion==0.1.27
.venv/bin/python adapter.py --generate agents.json converter > run.json
python3 adapter.py --check run.json
```

## Building Blocks Tested

One Agent session sends two sequential requests with tools disabled. The first response becomes the second input. The provider uses Google's OpenAI compatible endpoint. The adapter requests a tagged amount and rejects ambiguous or unsupported responses. It never substitutes a fixture for a failed call.

## What We Learned

The profile alone selected a different default model in a local request inspection. Passing the model explicitly fixed routing. A task update could also precede the answer. A documented numeric output example with a separate task metadata field would help. A longer trial stopped at step three because the parser rejected the format. Two steps are enough to show how one mistake carries into the next conversion. The saved success is one example, not a reliability estimate.

Codex assisted with design, implementation, tests and documentation.
