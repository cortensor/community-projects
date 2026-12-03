const assert = require("node:assert/strict");
const childProcess = require("node:child_process");
const { EventEmitter } = require("node:events");
const fs = require("node:fs/promises");
const path = require("node:path");
const { PassThrough } = require("node:stream");
const test = require("node:test");
const { REPO_ROOT } = require("../src/config.ts");
const { runPythonTriage } = require("../src/triage.ts");

function cliPipes(t) {
  const child = Object.assign(new EventEmitter(), {
    stdout: new PassThrough(), stderr: new PassThrough(),
  });
  const spawn = t.mock.method(childProcess, "spawn", () => child);
  return { child, spawn };
}

test("a UTF-8 snapshot marker can span two stdout chunks", async (t) => {
  const { child, spawn } = cliPipes(t);
  const report = { issue_title: "文档", status: "pending" };
  const id = "example-docs-7-abcd1234";
  t.mock.method(fs, "readFile", async (file, encoding) => {
    assert.equal(file, path.join(REPO_ROOT, ".issue-triage", "pending", id + ".json"));
    assert.equal(encoding, "utf-8");
    return JSON.stringify(report);
  });
  const run = runPythonTriage("example/docs", 7, { triageBin: "issue-triage", timeoutMs: 5000 });
  const output = `文档\n[snapshot saved: ${id} — pending approval]\n`;
  const bytes = Buffer.from(output);
  const split = bytes.indexOf("—") + 1;
  child.stdout.write(bytes.subarray(0, split));
  child.stdout.end(bytes.subarray(split));
  child.emit("close", 0);

  assert.deepEqual(await run, { snapshotId: id, report, cliOutput: output });
  assert.equal(spawn.mock.calls[0].arguments[2].env.PYTHONIOENCODING, "utf-8");
});

test("a multibyte CLI error can span two stderr chunks", async (t) => {
  const { child } = cliPipes(t);
  const run = runPythonTriage("example/docs", 7, { triageBin: "issue-triage", timeoutMs: 5000 });
  const message = "读取失败";
  const bytes = Buffer.from(message);
  child.stderr.write(bytes.subarray(0, 1));
  child.stderr.end(bytes.subarray(1));
  child.emit("close", 1);
  await assert.rejects(run, { message: "issue-triage exited with code 1: " + message });
});
