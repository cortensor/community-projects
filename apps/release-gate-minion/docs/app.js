'use strict';

const main = document.querySelector('#content');
const runs = Object.entries(archive.receipts).filter(([name]) => name.startsWith('run_'));
const number = new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 });
const ms = value => number.format(value) + ' ms';
const escapeHTML = value => String(value).replace(/[&<>"']/g, c => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
})[c]);
const inline = value => escapeHTML(value).replace(/`([^`]+)`/g, '<code>$1</code>');
const json = value => '<pre>' + escapeHTML(JSON.stringify(value, null, 2)) + '</pre>';
const pad = n => String(n).padStart(2, '0');

const paths = {
  runs: '<path d="M2 12h4l3-7 4 14 3-9 2 2h4"/>',
  blocks: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  repros: '<path d="m7 8-4 4 4 4m10-8 4 4-4 4m-4-12-3 16"/>',
  setup: '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="m6 9 3 3-3 3m6 0h5"/>',
  verify: '<path d="m4 12 5 5 11-11"/>',
  code: '<path d="M9 3H7a2 2 0 0 0-2 2v4c0 2-1 3-3 3 2 0 3 1 3 3v4a2 2 0 0 0 2 2h2m6-18h2a2 2 0 0 1 2 2v4c0 2 1 3 3 3-2 0-3 1-3 3v4a2 2 0 0 1-2 2h-2"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/>',
  down: '<path d="m8 10 4 4 4-4"/>',
  shield: '<path d="m12 2 8 3v6c0 5-4 8-8 11-4-3-8-6-8-11V5z"/><path d="M9 12h6"/>',
  shieldOk: '<path d="m12 2 8 3v6c0 5-4 8-8 11-4-3-8-6-8-11V5z"/><path d="m8.5 11.5 2.5 2.5 4.5-5"/>',
  shieldWarn: '<path d="m12 2 8 3v6c0 5-4 8-8 11-4-3-8-6-8-11V5zM12 8v5m0 3v.1"/>',
  copy: '<rect x="8" y="8" width="12" height="13" rx="2"/><path d="M16 8V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h3"/>',
  gate: '<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 4v3"/>',
  reply: '<path d="M4 4h16v12H9l-5 4z"/>'
};
function icon(name) {
  return `<svg aria-hidden="true" viewBox="0 0 24 24" class="icon" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">${paths[name]}</svg>`;
}

const views = {
  runs: ['Live model runs', 'Runs', 'Run inspector'],
  blocks: ['Building blocks', 'Blocks', 'Building blocks scorecard'],
  repros: ['SDK edge cases', 'Repros', 'SDK edge cases & repros'],
  setup: ['Quickstart', 'Setup', 'Quickstart & Cortensor config']
};
const verdicts = {
  BLOCK_RELEASE: ['Release blocked', 'blocked', 'shield'],
  APPROVE_RELEASE: ['Release approved', 'approved', 'shieldOk'],
  NEEDS_CHANGES: ['Changes needed', 'changes', 'shieldWarn']
};
let selected = 0;
let filter = 'All';
let shell = 'PowerShell';

function gateMode(run) {
  const gate = run.approval_events.find(event => event.tool_name === 'write_release_brief');
  return gate ? (gate.decision === 'APPROVED' ? 'Write approved' : 'Write denied') : 'Read-only';
}
function heading(title, subtitle, action = '') {
  return `<div class="heading"><div><h1>${title}</h1><p>${subtitle}</p></div>${action}</div>`;
}
function group(label, items) {
  return `<div><h4>${label}</h4>${items.length ? '<ul>'+items.map(x=>'<li>'+escapeHTML(x)+'</li>').join('')+'</ul>' : '<p>None recorded</p>'}</div>`;
}
function selector() {
  return `<div class="run-selector" role="group" aria-label="Recorded runs">${runs.map(([, r], i) =>
    `<button data-run="${i}" aria-pressed="${i === selected}">
       <span class="run-index">${pad(i+1)}</span><span><strong>${r.repo_name}</strong><small>${gateMode(r)}</small></span>
       ${i === selected ? '<span class="selected-check">'+icon('verify')+'</span>' : ''}
     </button>`).join('')}</div>
    <label class="mobile-selector">Recorded run<select id="run-select">${runs.map(([, r], i) =>
      `<option value="${i}" ${i === selected ? 'selected' : ''}>${pad(i+1)} · ${r.repo_name} · ${gateMode(r)}</option>`).join('')}</select></label>`;
}
function latency(run) {
  const turns = [
    ['T1', 'Repository audit', run.turn1_audit_ms],
    ['T2', 'Write gate', run.turn2_write_gate_ms],
    ['T3', 'Session follow-up', run.turn3_session_followup_ms]
  ];
  const max = Math.ceil(Math.max(...turns.map(t => t[2])) / 5000) * 5000;
  return `<section class="latency"><div class="section-title"><h2>Turn latency</h2>${icon('clock')}</div>
    <div class="latency-rows">${turns.map(([turn, label, value]) => `<div class="latency-row">
      <span class="turn">${turn}</span><span>${label}</span><strong>${value == null ? 'Skipped' : ms(value)}</strong>
      <div class="track"><i style="width:${100*value/max}%"></i></div></div>`).join('')}</div></section>`;
}
function summary(run) {
  const v = run.verdict;
  const [title, tone, symbol] = verdicts[v.verdict];
  const pct = v.score;
  return `<div class="panel summary"><div class="summary-top">
    <section class="decision ${tone}"><div class="section-title"><span class="label">Release verdict</span><code class="verdict-tag">${v.verdict}</code></div>
      <div class="verdict-line"><span class="shield">${icon(symbol)}</span><h2>${title}</h2></div>
      <div class="score-line"><span>Release score</span><b>${pct}<small> / 100</small></b></div>
      <div class="score-meter" role="meter" aria-label="Release score" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}">${Array.from({length:40},(_,i)=>`<i class="${i < pct / 2.5 ? 'filled' : ''}"></i>`).join('')}</div>
      <details class="findings"><summary>Verdict details <span>${v.blockers.length} blockers · ${v.warnings.length} warnings</span>${icon('down')}</summary>
        <div class="findings-body">${group('Blockers', v.blockers)}${group('Warnings', v.warnings)}${group('Recommended actions', v.recommended_actions)}
        <p><code>report_written</code> <strong>${v.report_written}</strong></p></div></details>
    </section>${latency(run)}</div>
    <div class="receipt-meta"><div><span>Run ID</span><code>${run.run_id}</code></div><div><span>Session ID</span><code>${run.session_id}</code></div><div><span>Run state</span><code>${run.run_state}</code></div></div></div>`;
}
function usage(run) {
  const counts = Object.entries(JSON.parse(run.metadata.llm_call_counts_by_purpose)).filter(([, n]) => n > 0);
  const stats = run.stats;
  return `<section class="panel usage"><div class="panel-head"><h2>Model usage</h2><span class="small-meta">Turn 1</span></div>
    <div class="usage-model">${escapeHTML(run.metadata.provider)} <span>/</span> ${escapeHTML(archive.configs[run.config_file].agents[run.metadata.agent].model)}</div>
    <dl class="stats">${[['Input tokens',stats.input_tokens],['Output tokens',stats.output_tokens],['LLM calls',stats.llm_calls],['Tool calls',stats.tool_calls]].map(([k,n])=>`<div><dt>${k}</dt><dd>${number.format(n)}</dd></div>`).join('')}</dl>
    <div class="breakdown"><h3>LLM call breakdown</h3><div class="break-bar" aria-hidden="true">${counts.map(([,n],i)=>`<i class="shade-${i}" style="flex:${n}"></i>`).join('')}</div>
    <ul class="legend">${counts.map(([k,n],i)=>`<li><i class="shade-${i}"></i><code>${k}</code><b>${n}</b></li>`).join('')}</ul></div></section>`;
}
function eventRow(symbol, title, meta, outcome, content) {
  return `<details class="event"><summary><span class="node">${icon(symbol)}</span><span class="event-name"><strong>${escapeHTML(title)}</strong><small>${escapeHTML(meta)}</small></span><span class="outcome">${escapeHTML(outcome)}</span>${icon('down')}</summary><div class="event-body">${content}</div></details>`;
}
function timeline(run) {
  const results = JSON.parse(run.metadata.tool_results);
  const followupVerdict = /"verdict"\s*:\s*"(\w+)"/.exec(run.followup_turn_reply)?.[1];
  const continuity = followupVerdict && followupVerdict !== run.verdict.verdict
    ? `<p class="continuity">Turn 1 returned <code>${escapeHTML(run.verdict.verdict)}</code>. The follow-up returned <code>${escapeHTML(followupVerdict)}</code>.</p>`
    : '';
  const tools = results.map(t => eventRow('code', t.tool_name, t.call_id, t.verified ? 'Verified' : 'Unverified', json(t.data))).join('');
  const gates = run.approval_events.map(e => {
    const handoff = e.tool_name === 'transfer_to_security_reviewer';
    const reply = handoff ? run.handoff_reply : run.write_turn_reply;
    return `<h3 class="stage">${handoff ? 'Handoff' : 'Turn 2'} <span>Approval callback</span></h3>` +
      eventRow('gate', e.tool_name, e.approval_id+' · '+ms(e.t_ms), e.decision,
        json(e) + (reply ? '<h4>Recorded reply</h4><pre>'+escapeHTML(reply)+'</pre>' : ''));
  }).join('');
  return `<section class="panel timeline"><div class="panel-head"><h2>Execution timeline</h2><span class="small-meta">${results.filter(t=>t.verified).length} verified tools</span></div>
    <h3 class="stage">Turn 1 <span>Read-only audit</span></h3>${tools}
    ${gates || '<h3 class="stage">Turn 2 <span>Write gate</span></h3><p class="skipped">Skipped · No write requested</p>'}
    <h3 class="stage">Turn 3 <span>Session continuity</span></h3>
    ${eventRow('reply','Session follow-up', ms(run.turn3_session_followup_ms), 'Reply', continuity+'<h4>Recorded reply</h4><pre>'+escapeHTML(run.followup_turn_reply)+'</pre>')}
    </section>`;
}
function runView() {
  const [, run] = runs[selected];
  const date = new Intl.DateTimeFormat('en-GB',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'}).format(new Date(run.timestamp_utc));
  return heading('Run inspector',`${runs.length} recorded audits · ${date} UTC · RTX 5060`,
    `<button class="button primary" id="view-receipt">${icon('code')} View receipt</button>`) +
    selector() + summary(run) + `<div class="lower-grid">${timeline(run)}${usage(run)}</div>`;
}
function worked(b) { return ['Worked','Worked cleanly'].includes(b.status); }
const filters = ['All','Worked','Rough Edge / Caveat'];
function matchFilter(b, f) {
  return f === 'All' || (f === 'Worked' ? worked(b) : !worked(b));
}
function blocksView() {
  const blocks = archive.blocks;
  return heading('Building blocks scorecard','Nine SDK building blocks tested with Ollama on Windows 11, Python 3.12.10, and an RTX 5060.') +
    `<section class="panel"><div class="filters" role="group" aria-label="Filter findings">${filters.map((f,i) => `<button data-filter="${i}" aria-pressed="${filter === f}">${f} <span>${blocks.filter(b=>matchFilter(b,f)).length}</span></button>`).join('')}</div>
    <table class="blocks-table"><thead><tr><th>Building block</th><th>Status</th><th>Empirical finding</th></tr></thead><tbody>
    ${blocks.filter(b=>matchFilter(b,filter)).map(b => `<tr><th scope="row">${inline(b.name)}</th><td><span class="status-label">${b.status}</span></td>
    <td>${inline(b.finding)}<details class="exercise"><summary>Test procedure</summary><p>${inline(b.exercise)}</p></details></td></tr>`).join('')}</tbody></table></section>`;
}
const proposals = [
  ['Preserve typed output after a denied write', 'Return a structured denial to the model so it can complete its verdict, or expose ApprovalDeniedError or a confirmation_denied run state and skip coercion.'],
  ['Pass the output schema to the provider', 'Include the Pydantic schema in the prompt or use response_format where supported. Remove the agent-name prefix from programmatic output before validation.'],
  ['Offer a direct execution profile', 'Allow deterministic tool workflows to skip reflection and freshness classification. Fewer sequential calls would reduce routing latency and token costs on Cortensor.'],
  ['Make thread resumption explicit', 'Document thread_id in the multi-turn quickstart, or resume the latest active thread when an agent receives the same session_id.'],
  ['Derive handoff scope from the target tools', 'Use the highest scope required by the target agent. A reviewer with only READ_ONLY tools could then receive a handoff without a confirmation prompt.'],
  ['Fail fast on refused connections and handle stale memory IDs', 'Raise ProviderError immediately for refused loopback connections. Check that memory spans still exist before crediting them in shared SQLite storage.']
];
function codeBox(label, value) {
  return `<div class="code-box"><div><span>${escapeHTML(label)}</span><button class="copy" type="button" aria-label="Copy ${escapeHTML(label)}">${icon('copy')} <span>Copy</span></button></div><pre>${escapeHTML(value)}</pre></div>`;
}
function reproView() {
  const cases = [
    ['repro_01_approval_denied_typed.json','Denied write on a typed agent','python repro/approval_denied_typed_output.py'],
    ['repro_02_provider_error.json','Unreachable provider','python release_gate_minion.py --probe-provider-error']
  ];
  return heading('SDK edge cases & repros','Two recorded failures and six proposed changes to the OpenMinion SDK.') +
    `<div class="case-grid">${cases.map(([file,title,cmd]) => `<section class="panel repro"><p class="label">Recorded output</p><h2>${title}</h2>
    <div class="filename">${file}</div>${json(archive.receipts[file])}${codeBox('Reproduce',cmd)}</section>`).join('')}</div>
    <section class="panel proposals"><div class="panel-head"><h2>Engineering proposals</h2><span class="small-meta">WHAT_WE_LEARNED.md</span></div>
    ${proposals.map(([title,body],i)=>`<article><span class="proposal-index">${pad(i+1)}</span><div><h3>${title}</h3><p>${body}</p></div></article>`).join('')}</section>`;
}
function comparison() {
  const configs = archive.configs;
  const providers = ['ollama','cortensor'];
  const settings = ['model','base_url','tool_call_strategy','timeout_seconds','temperature','api_key_env','api_mode','session_id','privacy_level'];
  return `<section class="panel comparison"><div class="panel-head"><h2>Provider configuration</h2></div>
    <table><thead><tr><th>Setting</th>${providers.map(p=>`<th scope="col">${p}.json</th>`).join('')}</tr></thead><tbody>
    ${settings.map(k=>`<tr><th scope="row">${k}</th>${providers.map(p=>`<td>${escapeHTML(configs[p+'.json'].providers[p][k] ?? '—')}</td>`).join('')}</tr>`).join('')}</tbody></table>
    <details class="config-files"><summary>Full configuration files</summary>${providers.map(p=>codeBox('configs/'+p+'.json',JSON.stringify(configs[p+'.json'],null,2))).join('')}</details></section>`;
}
function setupView() {
  const win = shell === 'PowerShell';
  const install = ['git clone https://github.com/webinstudio-plugins/release-gate-minion.git','cd release-gate-minion','python -m venv .venv',win ? '.\\.venv\\Scripts\\Activate.ps1' : 'source .venv/bin/activate','python -m pip install -r requirements.txt'].join('\n');
  const routerKey = win ? '$key = Read-Host "Cortensor API key" -AsSecureString\n$env:CORTENSOR_API_KEY = [System.Net.NetworkCredential]::new("", $key).Password' : 'read -rs -p "Cortensor API key: " CORTENSOR_API_KEY\nexport CORTENSOR_API_KEY';
  return heading('Quickstart & Cortensor config','Replay the audits with local Ollama or point the agent at your Cortensor Router or Portal endpoint.') +
    `<div class="setup-grid"><section class="panel setup-steps"><div class="panel-head"><h2>Run locally</h2><label class="shell"><span class="sr">Command shell</span><select id="shell"><option ${win ? 'selected' : ''}>PowerShell</option><option ${win ? '' : 'selected'}>Bash</option></select></label></div>
    <section><h3>Install the SDK and dependencies</h3>${codeBox(shell,install)}</section>
    <section><h3>Start Ollama</h3><p>With Ollama installed, start the service if needed. Keep it running in a separate terminal.</p>${codeBox('Ollama service','ollama serve')}</section>
    <section><h3>Audit the sample repositories</h3>${codeBox('Local model','ollama pull qwen2.5:3b')}
    ${runs.map(([,r])=>codeBox(gateMode(r),'python release_gate_minion.py --repo samples/'+r.repo_name+(r.approve_writes_mode ? ' --approve-writes' : r.request_write ? '' : ' --no-write'))).join('')}</section>
    <section><h3>Switch to Cortensor</h3><p>Set <code>base_url</code> in <code>configs/cortensor.json</code> to your Router or Portal completions endpoint and set its session ID. The bundled profile points to a local router.</p>
    ${codeBox('Cortensor credentials',routerKey)}${codeBox('Cortensor audit','python release_gate_minion.py --config configs/cortensor.json --repo samples/clean-cortensor-plugin')}</section></section>${comparison()}</div>`;
}
function activeView() {
  const hash = location.hash.slice(1);
  return Object.hasOwn(views, hash) ? hash : 'runs';
}
function render() {
  const current = activeView();
  document.title = views[current][2]+' · ReleaseGate Minion';
  document.querySelector('#nav').innerHTML = Object.entries(views).map(([key,[label,short]]) =>
    `<a href="#${key}" aria-label="${label}" ${key === current ? 'aria-current="page"' : ''}>${icon(key)}<span class="nav-full">${label}</span><span class="nav-short">${short}</span></a>`).join('');
  main.innerHTML = ({runs:runView,blocks:blocksView,repros:reproView,setup:setupView})[current]();
}
const dialog = document.querySelector('#receipt');
document.querySelector('.skip').addEventListener('click', e => {
  e.preventDefault();
  main.focus();
});
dialog.setAttribute('aria-labelledby','receipt-title');
document.querySelector('#close-receipt').addEventListener('click', () => dialog.close());
dialog.addEventListener('click', e => { if (e.target === dialog) dialog.close(); });
function changeRun(index, focusSelector) {
  selected = index;
  render();
  document.querySelector(focusSelector).focus({preventScroll:true});
  document.querySelector('#live-status').textContent = 'Selected '+runs[selected][1].repo_name;
}
async function copyCommand(button) {
  const value = button.closest('.code-box').querySelector('pre').textContent;
  let copied = false;
  try {
    await navigator.clipboard.writeText(value);
    copied = true;
  } catch {
    const field = document.createElement('textarea');
    field.className = 'sr';
    field.value = value;
    document.body.append(field);
    field.select();
    copied = document.execCommand('copy');
    field.remove();
    button.focus({preventScroll:true});
  }
  button.querySelector('span').textContent = copied ? 'Copied' : 'Select to copy';
  document.querySelector('#live-status').textContent = copied ? 'Copied to clipboard' : 'Select and copy the command manually.';
  setTimeout(()=>button.querySelector('span').textContent = 'Copy',1800);
}
main.addEventListener('click', e => {
  const button = e.target.closest('button');
  if (!button) return;
  if (button.hasAttribute('data-run')) changeRun(Number(button.dataset.run),`[data-run="${button.dataset.run}"]`);
  if (button.hasAttribute('data-filter')) {
    filter = filters[Number(button.dataset.filter)];
    render();
    main.querySelector(`[data-filter="${button.dataset.filter}"]`).focus({preventScroll:true});
  }
  if (button.id === 'view-receipt') {
    document.querySelector('#receipt-title').textContent = runs[selected][0];
    document.querySelector('#receipt-json').textContent = JSON.stringify(runs[selected][1],null,2);
    dialog.showModal();
  }
  if (button.classList.contains('copy')) copyCommand(button);
});
main.addEventListener('change', e => {
  if (e.target.id === 'run-select') changeRun(Number(e.target.value),'#run-select');
  if (e.target.id === 'shell') {
    shell = e.target.value;
    render();
    main.querySelector('#shell').focus({preventScroll:true});
  }
});
window.addEventListener('hashchange', () => {
  render();
  window.scrollTo(0,0);
  if (Object.hasOwn(views,location.hash.slice(1))) main.focus({preventScroll:true});
});
render();

