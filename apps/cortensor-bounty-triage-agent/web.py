"""Local-first Web Dashboard for Cortensor Bounty & PR Triage Agent."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from html import escape
from pathlib import Path
import subprocess
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from agent import (
    SDK_VERSION, TURN_TIMEOUT_NOTICE, IssueInputError, TurnTimeoutError,
    provider_pause, quota_notice, run_triage_with_details, validate_target,
)
from review import render_review
from queue_view import render_queue, sdk_script
from pr_references import fetch_timeline
from triage_queue import ROOT, demo, inspect_record, load_records, rank

JOBS: dict[str, dict] = {}
JOBS_LOCK = threading.Lock()

HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Cortensor Bounty &amp; PR Triage Agent — OpenMinion</title>
  <style>
    :root {
      --bg: #080d1a;
      --card: #111b2e;
      --card-2: #192742;
      --border: #33486e;
      --text: #f8fafc;
      --subtext: #cbd5e1;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --purple: #a78bfa;
      --green: #22c55e;
      --red: #f87171;
      --amber: #fbbf24;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: "Segoe UI", Inter, -apple-system, BlinkMacSystemFont, sans-serif;
      background: radial-gradient(circle at top right, #1e2f5c 0%, var(--bg) 52%);
      color: var(--text);
      min-height: 100vh;
      padding: 24px 36px 40px;
    }
    .container { max-width: 1820px; margin: 0 auto; }
    header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      border-bottom: 1px solid var(--border);
      padding-bottom: 16px;
      margin-bottom: 20px;
    }
    .brand h1 {
      font-size: 32px;
      font-weight: 800;
      letter-spacing: -0.02em;
      background: linear-gradient(90deg, #38bdf8, #c084fc);
      -webkit-background-clip: text;
      -webkit-text-fill-color: transparent;
    }
    .brand p { color: var(--subtext); font-size: 16px; margin-top: 4px; }
    .badges { display: flex; gap: 10px; flex-wrap: wrap; }
    .badge {
      background: rgba(56, 189, 248, 0.16);
      border: 1px solid rgba(56, 189, 248, 0.45);
      color: #bae6fd;
      padding: 7px 14px;
      border-radius: 999px;
      font-size: 14px;
      font-weight: 700;
    }
    .top-grid {
      display: grid;
      grid-template-columns: 440px 1fr;
      gap: 20px;
      align-items: start;
    }
    .card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 20px 22px;
      box-shadow: 0 12px 30px rgba(0, 0, 0, 0.35);
    }
    .card h2 {
      font-size: 15px;
      font-weight: 800;
      margin-bottom: 12px;
      color: #e2e8f0;
      text-transform: uppercase;
      letter-spacing: 0.06em;
    }
    label { display: block; font-size: 14px; color: var(--subtext); margin-bottom: 5px; margin-top: 10px; font-weight: 600; }
    input {
      width: 100%;
      background: var(--bg);
      border: 1px solid var(--border);
      color: var(--text);
      padding: 11px 14px;
      border-radius: 9px;
      font-size: 16px;
      outline: none;
    }
    input:focus { border-color: var(--accent); box-shadow: 0 0 0 2px rgba(56,189,248,0.25); }
    .presets { display: flex; gap: 8px; margin-top: 10px; flex-wrap: wrap; }
    .preset-btn {
      background: var(--card-2);
      border: 1px solid var(--border);
      color: #f1f5f9;
      padding: 6px 11px;
      border-radius: 7px;
      font-size: 13px;
      font-weight: 600;
      cursor: pointer;
    }
    .primary-btn {
      width: 100%;
      margin-top: 14px;
      padding: 13px;
      border: none;
      border-radius: 10px;
      background: linear-gradient(90deg, #0284c7, #6366f1);
      color: #fff;
      font-size: 16px;
      font-weight: 700;
      cursor: pointer;
    }
    .primary-btn:disabled { opacity: 0.65; cursor: not-allowed; }
    .secondary-btn {
      width: 100%;
      margin-top: 9px;
      padding: 11px;
      border: 1px solid var(--border);
      border-radius: 10px;
      background: var(--card-2);
      color: #f1f5f9;
      font-size: 15px;
      font-weight: 600;
      cursor: pointer;
    }
    .pipeline { margin-top: 16px; display: flex; flex-direction: column; gap: 8px; }
    .step {
      display: flex;
      align-items: center;
      gap: 10px;
      background: var(--bg);
      border: 1px solid var(--border);
      padding: 10px 13px;
      border-radius: 9px;
      font-size: 14px;
      color: var(--subtext);
    }
    .step.active { border-color: var(--accent); color: #fff; background: rgba(56, 189, 248, 0.14); font-weight: 600; }
    .step.done { border-color: rgba(34, 197, 94, 0.6); color: #dcfce7; background: rgba(34, 197, 94, 0.1); }
    .dot { width: 10px; height: 10px; border-radius: 50%; background: #64748b; flex-shrink: 0; }
    .step.active .dot { background: var(--accent); box-shadow: 0 0 10px var(--accent); }
    .step.done .dot { background: var(--green); }

    .live-bar {
      display: flex;
      justify-content: space-between;
      align-items: center;
      background: #0b1326;
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 11px 16px;
      margin-bottom: 14px;
      font-size: 15px;
      font-weight: 600;
      color: #e2e8f0;
    }
    .live-bar.running { border-color: var(--accent); color: #7dd3fc; }
    .live-bar.error, .step.error { border-color:#a16207; color:#fcd34d; }
    .live-bar.done { border-color: rgba(34, 197, 94, 0.6); color: #86efac; }

    .console-box {
      background: #050912;
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 13px 16px;
      font-family: Consolas, "Cascadia Code", monospace;
      font-size: 14px;
      color: #93c5fd;
      min-height: 110px;
      max-height: 165px;
      overflow-y: auto;
      line-height: 1.55;
      margin-bottom: 16px;
      white-space: pre-wrap;
    }
    .verify-banner {
      background: rgba(34, 197, 94, 0.16);
      border: 1px solid rgba(34, 197, 94, 0.55);
      color: #bbf7d0;
      padding: 12px 16px;
      border-radius: 10px;
      font-size: 15px;
      font-weight: 700;
      margin-bottom: 14px;
    }
    .verdict-header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 12px;
    }
    .verdict-pill {
      padding: 8px 18px;
      border-radius: 999px;
      font-weight: 800;
      font-size: 17px;
    }
    .verdict-GO { background: rgba(34, 197, 94, 0.2); color: #4ade80; border: 1px solid rgba(34, 197, 94, 0.5); }
    .verdict-SKIP { background: rgba(239, 68, 68, 0.2); color: #fca5a5; border: 1px solid rgba(239, 68, 68, 0.55); }
    .verdict-NEEDS_INFO { background: rgba(245, 158, 11, 0.2); color: #fcd34d; border: 1px solid rgba(245, 158, 11, 0.5); }
    .meta-grid {
      display: grid;
      grid-template-columns: repeat(5, 1fr);
      gap: 10px;
      margin-bottom: 14px;
    }
    .meta-box {
      background: var(--bg);
      border: 1px solid var(--border);
      border-radius: 9px;
      padding: 10px 12px;
    }
    .meta-box .k { font-size: 12px; color: var(--muted); text-transform: uppercase; font-weight: 700; }
    .meta-box .v { font-size: 18px; font-weight: 800; margin-top: 4px; color: #fff; }
    .summary-box {
      background: var(--bg);
      border-left: 4px solid var(--accent);
      padding: 13px 16px;
      border-radius: 8px;
      font-size: 16px;
      line-height: 1.55;
      margin-bottom: 12px;
      color: #f8fafc;
    }
    .action-box {
      background: rgba(167, 139, 250, 0.14);
      border: 1px solid rgba(167, 139, 250, 0.45);
      border-radius: 9px;
      padding: 12px 16px;
      font-size: 15px;
      line-height: 1.55;
      margin-bottom: 14px;
      color: #f3e8ff;
    }
    .evidence-table {
      width: 100%;
      border-collapse: collapse;
      margin-bottom: 14px;
      font-size: 14px;
      background: var(--bg);
      border: 1px solid var(--border);
      border-radius: 9px;
      overflow: hidden;
    }
    .evidence-table th, .evidence-table td {
      text-align: left;
      padding: 8px 12px;
      border-bottom: 1px solid #1e293b;
      color: #e2e8f0;
    }
    .evidence-table th { background: #16223a; color: #bae6fd; font-size: 13px; text-transform: uppercase; }
    .tag-pill {
      display: inline-block;
      padding: 2px 8px;
      border-radius: 6px;
      font-size: 12px;
      font-weight: 700;
      background: rgba(239, 68, 68, 0.22);
      color: #fca5a5;
      border: 1px solid rgba(239, 68, 68, 0.45);
    }
    pre {
      background: #050912;
      border: 1px solid var(--border);
      border-radius: 9px;
      padding: 13px 16px;
      font-family: Consolas, "Cascadia Code", monospace;
      font-size: 14px;
      color: #bfdbfe;
      overflow-x: auto;
      white-space: pre-wrap;
      word-break: break-word;
      line-height: 1.5;
    }
    .bottom-grid {
      margin-top: 20px;
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 20px;
    }
    .finding-list { font-size: 15px; line-height: 1.65; color: #e2e8f0; }
    .finding-list code { background: #1e293b; padding: 2px 6px; border-radius: 5px; color: #7dd3fc; font-size: 14px; }
    .hidden { display: none; }
    .secondary-btn:disabled { opacity:.65; cursor:wait; }
    .checks {margin-top:16px; padding-top:14px; border-top:1px solid var(--border)}
    .checks summary {cursor:pointer; font-weight:700; color:#8bd9ff}
    .checks pre {max-height:230px; overflow:auto; font-size:12px}
    #checkSummary {margin-top:10px; font-size:14px; font-weight:700}
    #checkDetails {margin-top:8px; font-size:13px}
    .recordings {display:flex; align-items:center; justify-content:space-between; gap:12px;
      flex-wrap:wrap; background:#132338; border:1px solid #33567c; padding:14px 20px;
      border-radius:12px; margin-bottom:18px; color:#cbd5e1;}
    #replayChoice {max-width:100%;min-width:0;flex:1 1 260px;text-align:left;}
    #replayError {flex-basis:100%; color:#ffcd84; font-size:14px; overflow-wrap:anywhere;}
    .recordings a {color:#8bd9ff; font-weight:700; text-underline-offset:4px;}
    .card {min-width:0; overflow-wrap:anywhere;}
    @media (max-width: 1020px) {
      .top-grid, .bottom-grid {grid-template-columns: minmax(0,1fr);}
      header, .verdict-header {flex-wrap:wrap;}
      .meta-grid {grid-template-columns: repeat(2,minmax(0,1fr));}
      .badges {flex-wrap:wrap; justify-content:flex-start;}
      .presets {flex-wrap:wrap;}
      .container {padding:12px;}
    }
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div class="brand">
        <h1>Cortensor Bounty &amp; PR Triage Agent</h1>
        <p>Live GitHub bounty competition analyzer powered by OpenMinion Python SDK</p>
      </div>
      <div class="badges">
        <span class="badge">openminion==__INSTALLED_SDK__</span>
        <span class="badge">READ_ONLY Tool Scope</span>
        <span class="badge">Pydantic TriageReport</span>
        <span class="badge">Cortensor Hackathon #5</span>
      </div>
    </header>

    <div class="recordings">
      <label for="replayChoice" style="margin:0;color:inherit">Offline replay</label>
      <select id="replayChoice" class="preset-btn" disabled>
        <option value="">Loading verified captures…</option>
      </select>
      <button type="button" id="playCapture" class="preset-btn" disabled>Replay snapshot</button>
      <div id="replayError" role="alert" hidden></div>
      <a href="/review" target="_blank" rel="noopener">Compare recorded runs ↗</a>
      <a href="/queue" target="_blank" rel="noopener">Contributor queue ↗</a>
    </div>
    <div class="top-grid">
      <div class="card">
        <h2>1. Target GitHub Bounty</h2>
        <label for="repo">Repository or GitHub issue URL</label>
        <input id="repo" type="text" required onchange="readIssueUrl(this)" value="Feel-ix-343/markdown-oxide" />

        <label for="issue">Issue Number</label>
        <input id="issue" type="number" min="1" max="9007199254740991" required value="274" />

        <div class="presets">
          <button id="presetContested" class="preset-btn" onclick="setPreset('Feel-ix-343/markdown-oxide', 274)">#274 Example A</button>
          <button id="presetGo" class="preset-btn" onclick="setPreset('Feel-ix-343/markdown-oxide', 541)">#541 Example B</button>
        </div>

        <label style="display:flex;align-items:center;gap:8px;cursor:pointer">
          <input id="checkPrs" type="checkbox" style="width:auto;margin:0" checked />
          Check the public timeline for related pull requests
        </label>
        <button id="runBtn" class="primary-btn" onclick="runTriage()">Run Live OpenMinion Triage Agent</button>
        <div class="pipeline">
          <div id="step1" class="step"><span class="dot"></span><span>1. @tool fetch_github_issue + comments (READ_ONLY)</span></div>
          <div id="step2" class="step"><span class="dot"></span><span>2. Boot OpenMinion APIRuntime + SQLite memory</span></div>
          <div id="step3" class="step"><span class="dot"></span><span>3. Live model inference via runtime.run_turn()</span></div>
          <div id="step4" class="step"><span class="dot"></span><span>4. Validate Pydantic TriageReport &amp; rule consistency</span></div>
        </div>

        <div class="checks">
          <strong>Offline checks</strong> · No API key needed
          <button id="verifyBtn" class="secondary-btn" onclick="runCheck('verify')">Verify recorded runs and SDK findings</button>
          <button id="testBtn" class="secondary-btn" onclick="runCheck('pytest')">Run Local Pytest Suite</button>
          <button id="reproBtn" class="secondary-btn" onclick="runCheck('repro')">Reproduce SDK configuration issues</button>
          <div id="checkSummary" role="status" aria-live="polite"></div>
          <details id="checkDetails" class="hidden">
            <summary>Inspect command output</summary>
            <pre id="checkOutput"></pre>
          </details>
        </div>
      </div>

      <div class="card">
        <div id="liveBar" class="live-bar">
          <span id="liveStatusText">Ready — Inspect real GitHub /attempt &amp; /claim competition before writing code</span>
          <strong id="liveTimer">0.0s</strong>
        </div>

        <h2 id="traceHeading">2. Live OpenMinion Runtime Trace</h2>
        <div id="consoleBox" class="console-box">Choose a recorded snapshot above or start a live run with a configured model.</div>

        <div id="resultPanel" class="hidden">
          <div id="verifyBanner" class="verify-banner"></div>
          <div class="verdict-header">
            <div>
              <div id="issueTitle" style="font-size: 21px; font-weight: 800; color: #fff;"></div>
              <div id="issueSubtitle" style="font-size: 14px; color: var(--subtext); margin-top: 4px;"></div>
            </div>
            <span id="verdictPill" class="verdict-pill"></span>
          </div>

          <div class="meta-grid">
            <div class="meta-box"><div class="k">GitHub State</div><div id="metaState" class="v">-</div></div>
            <div class="meta-box"><div class="k">Total Comments</div><div id="metaComments" class="v">-</div></div>
            <div class="meta-box"><div class="k">Competition Signals</div><div id="metaAttempts" class="v" style="color:#fca5a5;">-</div></div>
            <div class="meta-box"><div class="k">Verdict Source</div><div id="metaSource" class="v" style="color:#4ade80; font-size:15px;">-</div></div>
            <div class="meta-box"><div class="k">Latency</div><div id="metaTime" class="v">-</div></div>
          </div>

          <div id="summaryBox" class="summary-box"></div>
          <div id="actionBox" class="action-box"></div>

          <div id="evidenceSection">
            <h2 id="evidenceHeading">Live Competing Submissions Detected on GitHub</h2>
            <table class="evidence-table">
              <thead><tr><th>Hunter / Bot</th><th>Signal</th><th>Live Comment Excerpt</th></tr></thead>
              <tbody id="evidenceBody"></tbody>
            </table>
          </div>

          <h2>Raw Model Reply &amp; Validated Pydantic TriageReport</h2>
          <pre id="rawJson"></pre>
        </div>
      </div>
    </div>

    <div class="bottom-grid">
      <div class="card">
        <h2>3. Live OpenMinion SDK Findings &amp; Reproduction</h2>
        <div class="finding-list" style="margin-bottom: 12px;">
          <strong>Finding #1 (Silent Model Drop):</strong> Setting <code>model</code> under <code>agents.default</code> in <code>OpenMinionConfig.from_dict()</code> is silently ignored and falls back to <code>providers.openai.model = "gpt-4.1-mini"</code>. Workaround: set <code>providers.openai.model</code>.<br/>
          <strong>Finding #2 (Onboarding &amp; Ergonomics):</strong> <code>APIRuntime.from_config()</code> requires keyword-only <code>config=</code>, <code>home_root=</code>, <code>data_root=</code>, does not implement <code>async with</code>, and uses <code>run_turn(payload=...)</code>.
        </div>
        <pre id="reproOutput"># Select "Reproduce SDK configuration issues" to run this check
from openminion import OpenMinionConfig
# Expected: my-custom-model | Observed: gpt-4.1-mini (silent fallback)</pre>
      </div>

      <div class="card">
        <h2>4. Cortensor Builder Workflow &amp; Reproducibility</h2>
        <div class="finding-list" style="margin-bottom: 12px;">
          Built for <strong>Cortensor Mainnet Full Alpha</strong> builders: switch between Cortensor Router/Portal, Gemma4, local Ollama, or any OpenAI-compatible endpoint via 3 env vars with zero code edits. The application reads public GitHub data with GET requests and passes a snapshot to OpenMinion.
        </div>
        <pre># Reproduce locally (Zero GPU required)
git clone https://github.com/QZIRAN/cortensor-bounty-triage-agent
cd cortensor-bounty-triage-agent
pip install -r requirements.txt
python -m pytest -v

# CLI or Web Dashboard
python agent.py --repo Feel-ix-343/markdown-oxide --issue 274
python web.py   # Opens local dashboard at http://127.0.0.1:8765</pre>
      </div>
    </div>
  </div>

  <script>
    let timerInterval = null;
    let startTime = 0;

    function readIssueUrl(input) {
      input.setCustomValidity('');
      if (!input.value.includes('://')) return;
      const match = input.value.trim().match(/^https:\\/\\/github[.]com\\/([a-z0-9-]+\\/[a-z0-9_.-]+)\\/issues\\/([1-9][0-9]*)\\/?(?:[?#].*)?$/i);
      if (match) setPreset(match[1], match[2]);
      else input.setCustomValidity('Paste a GitHub issue URL or enter owner/repository.');
    }

    function setPreset(repo, issue) {
      document.getElementById('repo').setCustomValidity('');
      document.getElementById('repo').value = repo;
      document.getElementById('issue').value = issue;
    }

    function setStep(id, state) {
      document.getElementById(id).className = 'step' + (state ? ' ' + state : '');
    }

    const choice = document.getElementById('replayChoice');
    const play = document.getElementById('playCapture');
    const runButton = document.getElementById('runBtn');
    async function loadCaptures() {
      try {
        const res = await fetch('/api/recordings');
        if (!res.ok) throw new Error();
        const captures = await res.json();
        choice.replaceChildren();
        for (const [index, capture] of captures.entries()) {
          const owners = capture.issue.assignees.length;
          const stamp = new Date(capture.runtime.fetched_at).toISOString().slice(5,16).replace('T', ' ');
          const origin = capture.issue.repo.split('/')[1];
          // Put ownership first so adjacent snapshots differ even in a narrow native select.
          const assignment = owners ? 'assigned' : 'unassigned';
          choice.add(new Option(`#${capture.issue.issue_number} · ${assignment} · ${origin} · ${stamp} UTC`, index));
        }
        play.onclick = () => {
          const data = captures[choice.selectedIndex];
          const rt = data.runtime;
          setPreset(data.issue.repo, data.issue.issue_number);
          for (let i=1;i<=4;i++) setStep('step'+i, '');
          document.getElementById('traceHeading').textContent = '2. Recorded OpenMinion run';
          document.getElementById('liveBar').className = 'live-bar done';
          document.getElementById('liveStatusText').textContent = 'OFFLINE REPLAY · ' + rt.fetched_at;
          document.getElementById('liveTimer').textContent = '#' + data.issue.issue_number;
          document.getElementById('consoleBox').textContent = [
            'Rechecked locally. No model call or GitHub request.',
            'Captured ' + rt.fetched_at,
            ...rt.turns.map((t, i) => 'Turn ' + (i+1) + ' · ' + t.run_state + ' · ' + t.run_id),
            'Recorded latency ' + rt.elapsed_seconds + 's',
            'Use the live button for a fresh decision.'
          ].join('\\n');
          renderResult(data);
          const banner = document.getElementById('verifyBanner');
          const newer = captures[data.newer_index];
          if (newer) {
            banner.style.cssText = 'color:#fcd34d;background:#352813;border-color:#a16207';
            banner.textContent = `Earlier snapshot · Latest saved action: ${newer.routing.action}. `;
            const jump = document.createElement('button');
            jump.type = 'button';
            jump.className = 'preset-btn';
            jump.textContent = 'Replay latest saved snapshot';
            jump.onclick = () => {
              choice.selectedIndex = data.newer_index;
              play.click();
            };
            banner.appendChild(jump);
            document.getElementById('liveStatusText').textContent = 'EARLIER SNAPSHOT · ' + rt.fetched_at;
            const pill = document.getElementById('verdictPill');
            pill.className = 'verdict-pill verdict-NEEDS_INFO';
            pill.textContent = 'EARLIER MODEL: ' + data.report.verdict;
            document.getElementById('actionBox').prepend('At capture time: ');
          } else {
            banner.textContent = 'Offline replay · Model and rules agreed at capture time';
          }
          if (window.innerWidth <= 1020) document.getElementById('liveBar').scrollIntoView();
        };
        choice.disabled = play.disabled = runButton.disabled;
      } catch {
        choice.replaceChildren(new Option('Replay unavailable'));
        const warning = document.getElementById('replayError');
        warning.textContent = 'Reload the page to retry. If replay still fails, run python verify.py in the project folder to check the evidence files.';
        warning.hidden = false;
      }
    }
    loadCaptures();

    async function runTriage() {
      const input = document.getElementById('repo');
      readIssueUrl(input);
      if (!input.reportValidity() || !document.getElementById('issue').reportValidity()) return;
      const btn = document.getElementById('runBtn');
      const repo = document.getElementById('repo').value.trim();
      const issue = document.getElementById('issue').valueAsNumber;
      btn.disabled = true;
      choice.disabled = play.disabled = true;
      document.getElementById('checkPrs').disabled = true;
      document.getElementById('traceHeading').textContent = '2. Live OpenMinion Runtime Trace';
      btn.textContent = 'Running Live OpenMinion Agent...';
      document.getElementById('resultPanel').classList.add('hidden');
      const consoleBox = document.getElementById('consoleBox');
      consoleBox.textContent = 'Starting live OpenMinion triage run...\\n';

      const liveBar = document.getElementById('liveBar');
      const liveText = document.getElementById('liveStatusText');
      const liveTimer = document.getElementById('liveTimer');
      liveBar.className = 'live-bar running';
      liveText.textContent = `LIVE: Inspecting ${repo} #${issue} via OpenMinion...`;
      startTime = performance.now();
      if (timerInterval) clearInterval(timerInterval);
      timerInterval = setInterval(() => {
        liveTimer.textContent = ((performance.now() - startTime) / 1000).toFixed(1) + 's';
      }, 100);

      setStep('step1', 'active');
      setStep('step2', '');
      setStep('step3', '');
      setStep('step4', '');

      try {
        const startRes = await fetch('/api/triage/start', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ repo, issue, check_prs: document.getElementById('checkPrs').checked })
        });
        const startData = await startRes.json();
        if (!startRes.ok || !startData.job_id) throw new Error(startData.error || 'Could not start triage');
        const jobId = startData.job_id;

        while (true) {
          await new Promise(r => setTimeout(r, 300));
          const pollRes = await fetch('/api/triage/status/' + jobId);
          const job = await pollRes.json();
          if (!pollRes.ok) throw new Error(job.error || 'Job unavailable');
          const logs = job.logs || [];
          consoleBox.textContent = logs.join('\\n');
          consoleBox.scrollTop = consoleBox.scrollHeight;

          const joined = logs.join('\\n');
          if (joined.includes('[1/4] GitHub API')) { setStep('step1', 'done'); setStep('step2', 'active'); }
          if (joined.includes('[3/4] Running')) { setStep('step2', 'done'); setStep('step3', 'active'); }

          if (job.status === 'done') {
            clearInterval(timerInterval);
            liveBar.className = job.result.verification.status === 'verified' ? 'live-bar done' : 'live-bar error';
            const next = job.result.routing?.action || 'Manual review';
            liveText.textContent = `${next} · ${job.result.verification.status.toUpperCase()} · ${job.result.runtime.elapsed_seconds}s`;
            liveTimer.textContent = job.result.runtime.elapsed_seconds + 's';
            setStep('step1', 'done');
            setStep('step2', 'done');
            setStep('step3', 'done');
            setStep('step4', job.result.verification.status === 'verified' ? 'done' : 'error');
            renderResult(job.result);
            break;
          } else if (job.status === 'error') {
            clearInterval(timerInterval);
            liveBar.className = 'live-bar error';
            liveText.textContent = 'ERROR: ' + job.error;
            consoleBox.textContent += '\\nERROR: ' + job.error;
            break;
          }
        }
      } catch (error) {
        clearInterval(timerInterval);
        liveBar.className = 'live-bar error';
        liveText.textContent = 'ERROR: ' + error.message;
      } finally {
        btn.disabled = false;
        document.getElementById('checkPrs').disabled = false;
        if (play.onclick) choice.disabled = play.disabled = false;
        btn.textContent = 'Run Live OpenMinion Triage Agent';
      }
    }

    function renderResult(data) {
      const report = data.report;
      const issueData = data.issue;
      const ver = data.verification;
      const source = data.verdict_source || 'Unknown';
      const ok = ver.status === 'verified';
      const banner = document.getElementById('verifyBanner');
      const message = ok ? 'Verdict and competition level match local rules' : ver.status === 'fallback'
        ? 'Rule estimate only. No valid model report for this issue.'
        : `Review required. Rules predict ${ver.expected_verdict} (${ver.expected_competition}).`;
      banner.textContent = message + '  |  ' + source;
      banner.style.cssText = ok ? '' : 'color:#fcd34d;background:#352813;border-color:#a16207';
      document.getElementById('metaSource').style.color = ok ? '#4ade80' : '#fcd34d';

      document.getElementById('issueTitle').textContent = issueData.title || (report.repo + ' #' + report.issue_number);
      document.getElementById('issueSubtitle').textContent =
        `${report.repo} #${report.issue_number} • Assigned: ${issueData.assignees.map(name => "@" + name).join(", ") || "none"} • Model: ${data.runtime.model} • SDK: ${data.runtime.sdk}`;

      const pill = document.getElementById('verdictPill');
      const overlap = ok && report.verdict === 'GO' && data.routing?.action === 'Coordinate';
      pill.textContent = overlap ? 'COORDINATE · MODEL GO' : (ok ? 'VERDICT: ' : 'REVIEW: ') + report.verdict;
      pill.className = 'verdict-pill verdict-' + (ok && !overlap ? report.verdict : 'NEEDS_INFO');

      document.getElementById('metaState').textContent = (issueData.state || 'unknown').toUpperCase();
      document.getElementById('metaComments').textContent = String(issueData.comments ?? 0);
      document.getElementById('metaAttempts').textContent = String(ver.rule_competition_signals ?? 0) + ' signals';
      document.getElementById('metaSource').textContent = source;
      document.getElementById('metaTime').textContent = data.runtime.elapsed_seconds + 's';
      const prefix = ver.status === 'fallback' ? 'Rule estimate' : 'Model suggestion · unverified text';
      document.getElementById('summaryBox').textContent = prefix + ' — ' + report.summary;

      const actionText = ok && data.routing
        ? data.routing.action + ' · ' + data.routing.reason
        : 'Review the evidence and rerun before acting.';
      const action = document.getElementById('actionBox');
      action.textContent = actionText;
      if (ok && data.routing?.rule_basis) {
        const basis = document.createElement('div');
        basis.textContent = 'Local rule · ' + data.routing.rule_basis;
        action.appendChild(basis);
        if (data.routing.sdk_check) {
          const check = document.createElement('div');
          check.textContent = 'Offline SDK check · ' + data.routing.sdk_check + ' · Find #' + issueData.issue_number;
          action.appendChild(check);
        }
      }
      if (ok && data.routing?.discussion) {
        for (const ref of data.routing.discussion) {
          const link = document.createElement('a');
          link.href = ref.url;
          link.target = '_blank';
          link.rel = 'noopener noreferrer';
          link.style.color = '#7dd3fc';
          link.textContent = ref.label + ' ↗';
          action.append(document.createElement('br'), link);
        }
      }
      if (ok && data.timeline) {
        const info = document.createElement('div');
        info.style.marginTop = '8px';
        info.textContent = 'PR timeline checked ' + data.timeline.checked_at +
          ' · ' + data.timeline.external_pr_count + ' external PRs excluded';
        action.appendChild(info);
        for (const ref of data.timeline.references) {
          const link = document.createElement('a');
          link.href = `https://github.com/${issueData.repo}/pull/${ref.number}`;
          link.target = '_blank';
          link.rel = 'noopener noreferrer';
          link.style.color = '#7dd3fc';
          link.textContent = `PR #${ref.number} · ${ref.state === 'open' && ref.draft === true ? 'open draft' : ref.state} ↗`;
          action.append(document.createElement('br'), link);
        }
      }

      const tbody = document.getElementById('evidenceBody');
      tbody.innerHTML = '';
      const samples = issueData.competing_samples || [];
      const evSec = document.getElementById('evidenceSection');
      if (samples.length > 0) {
        evSec.classList.remove('hidden');
        document.getElementById('evidenceHeading').textContent =
          `Live Competition Signals Detected on GitHub (Showing Top ${samples.length} of ${ver.rule_competition_signals})`;
        for (const s of samples) {
          const tr = document.createElement('tr');
          const link = document.createElement('a');
          link.href = `https://github.com/${issueData.repo}/issues/${issueData.issue_number}#issuecomment-${s.comment_id}`;
          link.target = '_blank';
          link.rel = 'noopener noreferrer';
          link.textContent = '@' + s.user + ' ↗';
          link.style.color = '#7dd3fc';
          tr.insertCell().appendChild(link);
          tr.insertCell().textContent = s.tag;
          tr.insertCell().textContent = s.snippet;
          tbody.appendChild(tr);
        }
      } else {
        evSec.classList.add('hidden');
      }

      document.getElementById('rawJson').textContent =
        `// Verdict Source: ${source}\n// Raw LLM Reply:\n${data.raw_llm_reply || '(none)'}\n\n// Validated Pydantic TriageReport:\n${JSON.stringify(data.report, null, 2)}`;
      document.getElementById('resultPanel').classList.remove('hidden');
    }

    async function runCheck(name) {
      const buttons = document.querySelectorAll('.checks button');
      const message = document.getElementById('checkSummary');
      const details = document.getElementById('checkDetails');
      const output = document.getElementById('checkOutput');
      buttons.forEach(btn => btn.disabled = true);
      details.classList.add('hidden');
      details.open = false;
      output.textContent = '';
      message.style.color = '#8bd9ff';
      message.textContent = 'Running ' + name + ' locally…';
      try {
        const res = await fetch('/api/' + name, {cache: 'no-store'});
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || 'Check unavailable');
        const ok = data.returncode === 0;
        message.style.color = ok ? '#4ade80' : '#fcd34d';
        message.textContent = data.summary;
        output.textContent = data.output;
        details.classList.remove('hidden');
        details.open = !ok;
        if (name === 'repro') document.getElementById('reproOutput').textContent = data.output;
      } catch (error) {
        message.style.color = '#fcd34d';
        message.textContent = 'Could not complete ' + name + '. ' + error.message;
      } finally {
        buttons.forEach(btn => btn.disabled = false);
      }
    }
  </script>
</body>
</html>
""".replace("__INSTALLED_SDK__", escape(SDK_VERSION))


def with_routing(data: dict) -> dict:
    if data["verification"]["status"] != "verified":
        return data
    _, row = inspect_record(data)
    routing = {key: row[key] for key in ("action", "reason", "rule_basis")}
    if row.get("discussion"):
        routing["discussion"] = row["discussion"]
    if script := sdk_script(row):
        routing["sdk_check"] = f"python {script}"
    return {**data, "routing": routing}


def recorded_runs() -> list[dict]:
    # Keep the ownership change together. The rest follow issue number.
    captures = demo() + load_records(ROOT / "overlap")
    rank(captures)  # Validate the entire collection, including conflicting timestamps.
    rows = [with_routing(data) for data in captures]
    if not rows:
        raise ValueError("No recorded runs")
    rows.sort(key=lambda data: (
        data["issue"]["issue_number"] != 1236,
        data["issue"]["issue_number"],
        data["issue"]["repo"].casefold(),
        datetime.fromisoformat(data["runtime"]["fetched_at"]),
    ))
    newest = {}
    for index in reversed(range(len(rows))):
        issue = rows[index]["issue"]
        key = issue["repo"].casefold(), issue["issue_number"]
        latest = newest.setdefault(key, index)
        if latest != index:
            rows[index]["newer_index"] = latest
    return rows


def live_result(repo: str, issue: int, check_prs: bool, on_log=None) -> dict:
    try:
        data = asyncio.run(run_triage_with_details(repo, issue, on_log=on_log))
    except TurnTimeoutError:
        raise RuntimeError(TURN_TIMEOUT_NOTICE) from None
    if check_prs and data["verification"]["status"] == "verified":
        if on_log:
            on_log("Checking public GitHub timeline for related PRs...")
        try:
            data = {**data, "timeline": fetch_timeline(repo, issue)}
        except Exception as exc:
            guidance = quota_notice(exc) or "Check the issue manually before proceeding."
            raise ValueError(f"PR timeline incomplete. {guidance}") from exc
    return with_routing(data)


def _run_job(job_id: str, repo: str, issue: int, check_prs: bool = False) -> None:
    def on_log(msg: str) -> None:
        with JOBS_LOCK:
            JOBS[job_id]["logs"].append(msg)

    try:
        result = live_result(repo, issue, check_prs, on_log)
        with JOBS_LOCK:
            JOBS[job_id]["status"] = "done"
            JOBS[job_id]["result"] = result
    except Exception as exc:
        with JOBS_LOCK:
            JOBS[job_id]["status"] = "error"
            JOBS[job_id]["error"] = quota_notice(exc) or provider_pause(exc) or str(exc)


CHECKS = {
    "/api/pytest": ["-m", "pytest", "-q", "--tb=short"],
    "/api/repro": ["repro_sdk_finding.py"],
    "/api/verify": ["verify.py"],
}


def local_check(path: str) -> dict:
    root = Path(__file__).resolve().parent
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", *CHECKS[path]],
        cwd=root, capture_output=True, encoding="utf-8", errors="replace",
        timeout=260 if path == "/api/verify" else 90,
    )
    output = proc.stdout + proc.stderr
    for folder, token in [(root, "<project>"), (Path(sys.prefix), "<python>"), (Path.home(), "<home>")]:
        for value in (str(folder), folder.as_posix()):
            if folder != folder.parent:
                output = output.replace(value, token)
    lines = output.strip().splitlines()
    if proc.returncode:
        summary = f"Check failed (exit {proc.returncode}). Inspect the output below."
    elif path == "/api/pytest":
        summary = lines[-1] if lines else "Tests completed."
    elif path == "/api/verify":
        summary = " · ".join(line for line in lines if line.startswith(("Replay |", "SDK |", "#1240 SKIP")))
    else:
        summary = "Configuration comparison finished. Inspect the observed SDK behavior."
    return {"returncode": proc.returncode, "output": output, "summary": summary}


class TriageHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        return

    def _send_json(self, payload: dict, status: int = 200) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path in ("/", "/review", "/queue"):
            try:
                if path == "/queue":
                    raw = render_queue(rank(demo())).encode("utf-8")
                else:
                    raw = (HTML_PAGE if path == "/" else render_review()).encode("utf-8")
            except (ValueError, TypeError, KeyError, OSError):
                self.send_error(422, "Recorded evidence failed validation. Run python replay.py to inspect.")
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        elif path == "/api/recordings":
            try:
                self._send_json(recorded_runs())
            except (ValueError, TypeError, KeyError, OSError):
                self._send_json({"error": "Recorded evidence failed validation."}, status=422)
        elif path in CHECKS:
            try:
                self._send_json(local_check(path))
            except subprocess.TimeoutExpired:
                self._send_json({"error": "Timed out. Retry from the project directory."}, status=504)
            except OSError:
                self._send_json({"error": "Could not start the local Python process."}, status=500)
        elif path.startswith("/api/triage/status/"):
            job_id = path.rsplit("/", 1)[-1]
            with JOBS_LOCK:
                job = JOBS.get(job_id)
            if not job:
                self._send_json({"error": "Job not found"}, status=404)
            else:
                self._send_json(job, status=200)
        else:
            self._send_json({"error": "Not found"}, status=404)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        length = int(self.headers.get("Content-Length", "0"))
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(body, dict):
                raise ValueError()
            repo = body.get("repo")
            if isinstance(repo, str):
                repo = repo.strip()
            issue = body.get("issue")
            if isinstance(issue, str) and issue.isascii() and issue.isdecimal():
                issue = int(issue)
            validate_target(repo, issue)
        except ValueError:
            self._send_json({"error": "Provide a JSON object with repo (owner/repository) and issue (positive integer)."}, status=400)
            return
        check_prs = body.get("check_prs", False)
        if not isinstance(check_prs, bool):
            self._send_json({"error": "Use true or false for check_prs."}, status=400)
            return

        if path == "/api/triage/start":
            job_id = uuid.uuid4().hex[:12]
            with JOBS_LOCK:
                JOBS[job_id] = {"status": "running", "logs": [], "result": None, "error": None}
            threading.Thread(target=_run_job, args=(job_id, repo, issue, check_prs), daemon=True).start()
            self._send_json({"job_id": job_id}, status=202)
        elif path == "/api/triage":
            try:
                self._send_json(live_result(repo, issue, check_prs), status=200)
            except IssueInputError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": quota_notice(exc) or provider_pause(exc) or str(exc)}, status=500)
        else:
            self._send_json({"error": "Not found"}, status=404)


def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 8765), TriageHandler)
    print("Cortensor Bounty & PR Triage UI running at http://127.0.0.1:8765")
    server.serve_forever()


if __name__ == "__main__":
    main()
