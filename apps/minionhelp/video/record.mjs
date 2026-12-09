// Record one MinionHelp demo step as a Playwright video of the live terminal.
// Usage:
//   node record.mjs <step> [outdir]
//   step: version | q1 | q2 | q3 ; outdir defaults to ./clips
// Requires the video server running:  python3 server.py  (127.0.0.1:8899)
// Playwright is loaded from the tombstone-tasks install:
//   NODE_PATH=~/workspace/kiroween/tombstone-tasks/node_modules node record.mjs ...
import { chromium } from "playwright";
import fs from "node:fs";

const step = process.argv[2];
const outdir = process.argv[3] || "./clips";
const STEPS = ["version", "q1", "q2", "q3"];
if (!STEPS.includes(step)) {
  console.error(`usage: node record.mjs <${STEPS.join("|")}> [outdir]`);
  process.exit(2);
}
fs.mkdirSync(outdir, { recursive: true });

const browser = await chromium.launch({
  headless: true,
  channel: "chromium", // full build is cached; the 1255 headless shell is not
  // Lightweight flags: the VM runs many tasks at once and free RAM is
  // often <200 MB; a full 1280x720 SwiftShader renderer gets OOM-killed.
  // Record at 960x540 and upscale to 1280x720 in the edit (still real
  // motion; the terminal text stays readable).
  args: ["--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage"],
});
const context = await browser.newContext({
  viewport: { width: 960, height: 540 },
  recordVideo: { dir: outdir, size: { width: 960, height: 540 } },
});
const page = await context.newPage();
await page.goto(
  `http://127.0.0.1:8899/?step=${step}&autostart=1`,
  { waitUntil: "domcontentloaded" },
);
console.log(`recording step ${step} ...`);
// Wait until the step reports done, then give the last lines a beat to land.
for (;;) {
  await page.waitForTimeout(5000);
  const status = await page.evaluate(async (s) => {
    const r = await fetch(`/api/status?step=${s}`);
    return r.json();
  }, step);
  if (!status.running && status.log_bytes > 0) break;
}
await page.waitForTimeout(2500);
const video = page.video();
await context.close();
await browser.close();
const path = await video.path();
console.log(`saved ${path}`);
