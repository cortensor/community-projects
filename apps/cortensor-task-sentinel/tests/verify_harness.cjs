// Runs docs/verify.js under Node for tests/test_verify_page.py. Reads one JSON request on stdin.
const fs = require("fs");
const path = require("path");

const request = JSON.parse(fs.readFileSync(0, "utf8"));
if (request.stub === "no-source") {
  const parse = JSON.parse;
  JSON.parse = (text, reviver) => parse(text, reviver && ((k, v) => reviver(k, v)));
}
if (request.stub === "no-ed25519") {
  globalThis.crypto.subtle.importKey = async () => {
    throw new Error("Ed25519 is not supported");
  };
}
// The test copies this file and docs/verify.js into one temporary folder.
const verify = require(path.join(__dirname, "verify.js"));

async function main() {
  const trusted = verify.parseTrusted(request.trusted || "");
  if (request.op === "tally") {
    const out = await verify.tally(request.files, request.minimum, trusted);
    return { rows: out.rows, dropped: out.dropped, valid: out.receipts.map((r) => r.valid) };
  }
  if (request.op === "lines") {
    const out = [];
    for (const line of request.lines) {
      out.push({ signed: verify.signedTextOfLine(line), valid: await verify.receiptValid(verify.parseLine(line), trusted) });
    }
    return { lines: out, trusted: [...trusted].sort() };
  }
  throw new Error("unknown op");
}

main().then(
  (out) => process.stdout.write(JSON.stringify(out)),
  (err) => process.stdout.write(JSON.stringify({ error: err.message, unsupported: err instanceof verify.Unsupported })),
);
