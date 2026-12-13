# SimFix Minion demo: English narration script

For an AI voiceover (any free TTS; a calm, neutral English voice). About 389 words,
3.2 minutes at a normal pace. The contest allows 1 to 5 minutes.

**[RESULT_LINE] in S5 depends on the real run.** Use the line that matches what the real clip shows:
- if the clip ends with `outcome: fixed` -> "The test now passes, so the fix is verified, not just claimed."
- otherwise -> "This time the patch did not pass. That result goes in our report as it is."
`subtitles.srt` has the "fixed" wording; change that one subtitle if the run did not fix it.
Never claim a result the clip does not show.

## S1 Title
*Visual:* `slides/01_title.png`

- This is SimFix Minion, an agent built on the OpenMinion 0.1 Python SDK.
- It fixes failing Verilog designs, and it never edits a file without a human's approval.

## S2 The loop
*Visual:* `slides/01b_loop.png`

- The loop is simple. Run the testbench, read the spec and the RTL, and propose the smallest patch.
- OpenMinion holds that patch until a human approves it.
- Then the agent re-simulates, a reviewer agent checks the diff, and the harness re-runs the simulation itself.

## S3 Six bugs
*Visual:* `clips/02_tasks.mp4 (still: stills/02_tasks.png)`

- It ships with six small hardware designs. Each has a self-checking testbench, and each one currently fails.
- A shift in the wrong direction, a counter that wraps at the wrong value, a missing overflow clamp, and so on.

## S4 Task gray_code
*Visual:* `clips/03_spec.mp4 then clips/03b_dut.mp4`

- Take gray_code. The spec says gray equals bin XOR bin shifted right by one.
- The design shifts left instead, so the testbench fails.

## S5 Real model run
*Visual:* `clips/04_real_run.mp4 (NOT YET RECORDED; stand-in for timing only: clips/04m_mock_run.mp4 or slides/04_PLACEHOLDER_real_run.png)`

- Now a real run with a real language model.
- The agent runs the testbench and sees the failures. Then it reads the spec and the RTL, and proposes a small patch.
- OpenMinion's action policy stops the write and asks first. Here the answer is yes.
- The agent re-runs the simulation, and an independent reviewer agent checks the change.
- Finally the harness re-runs the simulation on its own. [RESULT_LINE]

## S6 Decline path
*Visual:* `clips/05_decline.mp4`

- Here is the other path. On onehot_check, the answer is no.
- OpenMinion ends the turn, the design file is left untouched, and the harness confirms it still fails.

## S7 SDK findings
*Visual:* `slides/06_findings.png`

- While building this, thirteen probes of the SDK produced ten findings.
- For example, the output schema is never sent to the model, and a denied approval ends the whole turn.
- One is a real bug not yet reported upstream: the repeat-call guard is reset only by built-in file tools, so the agent never sees its own successful fix. We traced it to the source.

## S8 Keyless tests
*Visual:* `clips/07_pytest.mp4 (re-record on WSL so it shows 35 passed; the cloud clip shows 34)`

- Everything is reproducible without a key. Thirty-five tests, including end-to-end runs through the real OpenMinion runtime with a scripted endpoint.

## S8b Your own design (optional)
*Visual:* `clips/07b_new.mp4`

- And it works on your own designs too. One command wraps any design and self-checking testbench as a new task.

## S9 End card
*Visual:* `slides/08_end.png (replace <REPO_URL> with the real link, or drop that line)`

- The same command runs on Cortensor's network with the cortensor-portal preset, and the rate-limit pacer works on its own for any OpenMinion agent on a free key.
- The code, the findings and the bug report are in the repository. Thanks for watching.
