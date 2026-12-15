'use strict';

const $ = (id) => document.getElementById(id);
const icon = (name) => `<svg aria-hidden="true"><use href="#i-${name}"/></svg>`;
const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (ch) => ({
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;'
}[ch]));

const HISTORY_KEY = 'regressai.vercel.reports.v2';
const GOAL_MAP = {
  contracts: 'Response contracts',
  lifecycle: 'Business logic',
  validation: 'Edge cases',
  explore: 'State consistency',
};

let config = {};
let current = null;
let history = [];
let tab = 'overview';
let environment = 'demo';
let running = false;
let initialized = false;

function stored() {
  try {
    const rows = JSON.parse(localStorage.getItem(HISTORY_KEY) || '[]');
    const previous = JSON.parse(localStorage.getItem('regressai.vercel.reports.v3') || '[]');
    const all = [...(Array.isArray(rows) ? rows : []), ...(Array.isArray(previous) ? previous : [])];
    return [...new Map(all.map(r => [r.id, r])).values()].sort((a,b) => String(b.started).localeCompare(String(a.started))).slice(0,20);
  } catch {
    return [];
  }
}

function saveReport(report) {
  try {
    const snapshot = {
      ...report,
      ui: {
        environment,
        scenario: $('scenario')?.value || 'ecommerce',
        depth: $('depth').value,
        instructions: $('instructions').value,
        goal: $('goal').value,
      },
    };
    let rows = [snapshot, ...stored().filter((item) => item.id !== snapshot.id)].slice(0, 20);
    while (rows.length) {
      try {
        localStorage.setItem(HISTORY_KEY, JSON.stringify(rows));
        return;
      } catch {
        rows.pop();
      }
    }
  } catch {
    /* ignore */
  }
  $('form-error').textContent = 'Browser storage unavailable. Export the report before closing.';
  $('form-error').classList.remove('hidden');
}

function refreshHistory() {
  history = stored();
  if (tab === 'history') renderView();
}

async function api(url, options) {
  const response = await fetch(url, options);
  if (!response.ok) {
    let message;
    try {
      message = (await response.json()).detail;
    } catch {
      message = response.statusText;
    }
    throw new Error(typeof message === 'string' ? message : JSON.stringify(message));
  }
  return response.json();
}

function setStatus(status) {
  const label = { ready: 'Ready', running: 'Running', completed: 'Completed', failed: 'Failed' }[status] || status;
  $('run-status').className = `status ${status}`;
  $('run-status').innerHTML = `<span class="status-dot"></span>${label}`;
}

function modeHint() {
  const mode = $('mode').value;
  const custom = environment === 'custom';
  const available = !!config.custom_ready;
  $('mode-hint').textContent = custom ? (mode === 'agent' ? 'OpenMinion selects GET checks. If no valid plan is returned, QA runs in fallback mode.' : 'Up to 8 concrete GET checks without a model.') : (mode === 'agent' ? 'OpenMinion selects fixture checks. If no valid selection is returned, QA runs in fallback mode.' : '');
  $('mode-hint').classList.toggle('hidden', !custom);
  $('start').innerHTML = icon(running ? 'activity' : 'circle-play') + (running ? 'Running…' : 'Run investigation');
  document.querySelectorAll('.env-card, .suggestion-chip, #mode, #scenario, #instructions, #target, #baseline, #spec').forEach(node => { node.disabled = running; });
  $('depth').disabled = running || mode !== 'agent';
  $('env-note').classList.toggle('hidden', !custom);
  $('env-note').textContent = available ? 'Public HTTPS only · GET response contracts · no credentials or redirects. Only test APIs you are authorized to test. Response evidence is stored in this browser.' : 'External testing is unavailable until quota protection is configured.';
  const customReady = available && $('target').value.trim().startsWith('https://');
  document.querySelector('.readiness').classList.toggle('unavailable', (custom && !customReady) || (mode === 'agent' && !config.cloud_ready));
  if (custom) {
    $('ready-title').textContent = customReady ? 'Ready to discover API' : 'Complete API setup';
    $('ops-count').textContent = 'OpenAPI 3.x · public concrete GET endpoints';
  }
  $('start').disabled = running || !initialized || (mode === 'agent' && !config.cloud_ready) || (custom && !customReady);
}

function applyDemoDefaults() {
  $('target').value = config.target || 'https://lab.regressai.invalid/v2';
  $('baseline').value = config.baseline || 'https://lab.regressai.invalid/v1';
  $('spec').value = '/openapi.json';
}

let customDraft = {target:'', baseline:'', spec:'/openapi.json'};
let demoGoal = 'lifecycle';
function setEnvironment(next) {
  if (environment === 'custom') customDraft = {target:$('target').value,baseline:$('baseline').value,spec:$('spec').value};
  else demoGoal = $('goal').value;
  environment = next;
  document.querySelectorAll('.env-card').forEach((card) => {
    card.classList.toggle('active', card.dataset.env === next);
    card.setAttribute('aria-pressed', String(card.dataset.env === next));
  });
  $('demo-section').classList.toggle('hidden', next !== 'demo');
  $('custom-section').classList.toggle('hidden', next !== 'custom');
  document.querySelectorAll('.suggestion-chip').forEach(chip => chip.classList.toggle('hidden', next === 'custom' && chip.dataset.goal !== 'contracts'));
  if (next === 'demo') {
    applyDemoDefaults();
    $('ready-title').textContent = 'Environment ready';
    $('ops-count').textContent = '8 API operations available';
    setGoal(demoGoal, document.querySelector(`.suggestion-chip[data-goal="${demoGoal}"]`)?.dataset.text);
  } else {
    $('target').value=customDraft.target; $('baseline').value=customDraft.baseline; $('spec').value=customDraft.spec;
    setGoal('contracts', 'Validate response contracts across public GET endpoints and compare against an optional reference release.');
  }
  modeHint();
}

function setGoal(goal, text, updateInput = true) {
  $('goal').value = goal;
  document.querySelectorAll('.suggestion-chip').forEach((chip) => {
    chip.classList.toggle('active', chip.dataset.goal === goal);
    chip.setAttribute('aria-pressed', String(chip.dataset.goal === goal));
  });
  if (updateInput && text) $('instructions').value = text;
}

function empty(title, body, iconName = 'activity') {
  return `<div class="empty">${icon(iconName)}<h3>${esc(title)}</h3><p>${esc(body)}</p></div>`;
}

function percentPassed(checks) {
  if (!checks.length) return '-';
  return `${(100 * checks.filter((item) => item.passed).length / checks.length).toFixed(1)}%`;
}

function render() {
  const report = current;
  const done = report && report.status !== 'running';
  const checks = report?.checks || [];
  const findings = report?.findings || [];
  const requests = report?.requests || [];

  setStatus(report?.status || 'ready');
  if (report?.execution_mode === 'deterministic_fallback' && report.status === 'completed') {
    $('run-status').innerHTML = '<span class="status-dot"></span>Completed (QA fallback)';
  }
  $('m-checks').textContent = done ? checks.length : '-';
  $('m-checks-sub').textContent = done ? `${report.request_count_including_discovery ?? requests.length} HTTP requests` : 'Awaiting execution';
  $('m-pass').textContent = done ? percentPassed(checks) : '-';
  $('m-bugs').textContent = done ? findings.length : '-';
  $('m-cover').textContent = done ? `${report.covered_operations}/${report.total_operations}` : '-';
  $('export').disabled = !done;

  if (!report) {
    $('run-description').textContent = 'Results appear after an actual run.';
  } else if (report.status === 'running') {
    $('run-description').textContent = `${report.mode === 'agent' ? 'AI investigation' : 'Deterministic QA'} · Execution in progress`;
  } else {
    $('run-description').textContent = `${report.execution_mode === 'deterministic_fallback' ? 'Deterministic QA (AI fallback)' : report.mode === 'agent' ? 'OpenMinion agent' : 'Deterministic QA'} · ${new Date(report.started).toLocaleString()}`;
  }
  renderView();
}

function renderOverview(report) {
  const checks = report.checks || [];
  const findings = report.findings || [];
  const grouped = new Map();
  for (const check of checks) {
    const row = grouped.get(check.category) || { total: 0, passed: 0 };
    row.total += 1;
    if (check.passed) row.passed += 1;
    grouped.set(check.category, row);
  }
  const bars = [...grouped.entries()].map(([category, row]) => {
    const width = row.total ? (row.passed / row.total) * 100 : 0;
    return `
      <div class="bar-row">
        <div class="bar-label"><span>${esc(category)}</span><span>${row.passed}/${row.total}</span></div>
        <div class="bar-track"><div class="bar-fill" style="width:${width}%"></div></div>
      </div>`;
  }).join('') || '<div class="summary-text">No verified checks yet.</div>';

  const regressionCount = findings.filter((item) => /new/i.test(item.classification || '')).length;
  const summaryText = report.error || report.model?.summary || report.evidence_note || 'No narrative summary was generated for this run.';

  return `
    <div class="overview-grid">
      <section class="result-panel">
        <h3>Test results</h3>
        ${bars}
      </section>
      <section class="result-panel">
        <h3>Regression summary</h3>
        <div class="summary-row"><span>New regressions</span><b>${regressionCount}</b></div>
        <div class="summary-row"><span>Existing / unbaselined</span><b>${Math.max(0, findings.length - regressionCount)}</b></div>
        <div class="summary-row"><span>HTTP requests</span><b>${report.request_count_including_discovery ?? report.requests.length}</b></div>
        <div class="summary-row"><span>Duration</span><b>${report.finished ? `${Math.max(0, Math.round((new Date(report.finished) - new Date(report.started)) / 100) / 10)} s` : '-'}</b></div>
        <div class="summary-row"><span>Runtime</span><b>${esc(report.execution_mode === 'deterministic_fallback' ? 'Deterministic QA (AI fallback)' : report.model?.sdk_version ? `SDK ${report.model.sdk_version}` : (report.mode === 'agent' ? 'OpenMinion AI' : 'Deterministic QA'))}</b></div>
        ${report.model?.selection_source ? `<div class="summary-row"><span>Selection path</span><b>${esc(({sdk_tool:'SDK tool',sdk_structured_plan:'SDK plan · app execution',sdk_text_plan:'SDK text plan · app execution',sdk_validated_raw_plan:'SDK raw plan · app validated',deterministic_fallback:'Deterministic fallback (not AI-selected)',none:'No verified selection'})[report.model.selection_source] || 'Unknown')}</b></div>` : ''}
        ${report.skipped?.length ? `<div class="summary-row"><span>Skipped / inconclusive</span><b>${report.skipped.length}</b></div>` : ''}
        <div class="summary-text">${esc(summaryText)}</div>
      </section>
    </div>
    <section class="checks">
      ${checks.map((check) => `
        <div class="check-row">
          ${check.passed ? icon('check') : icon('bug')}
          <div>
            <div>${esc(check.name)}</div>
            <small>${esc(check.endpoint || check.category)} · ${esc(check.actual || '')}</small>
          </div>
        </div>`).join('')}
    </section>`;
}

function severityClass(severity) {
  const normalized = String(severity || '').toLowerCase();
  if (normalized.includes('high')) return 'high';
  if (normalized.includes('medium')) return 'medium';
  return 'low';
}

function renderFindings(report) {
  const findings = report.findings || [];
  if (!findings.length) return empty('No confirmed defects', 'The run completed without reproduced failures.', 'check');
  return findings.map((finding) => `
    <details class="finding">
      <summary>
        <span class="pill ${severityClass(finding.severity)}">${esc(finding.severity || 'Info')}</span>
        <div>
          <h3>${esc(finding.title)}</h3>
          <small>${esc(finding.endpoint || '')} · ${esc(finding.classification || '')}</small>
        </div>
        <svg class="chev"><use href="#i-chevron"/></svg>
      </summary>
      <div class="finding-body">
        <div class="detail-grid">
          <div><small>Expected</small><p>${esc(finding.expected)}</p></div>
          <div><small>Actual</small><p>${esc(finding.actual)}</p></div>
          <div><small>Category</small><p>${esc(finding.category || '')}</p></div>
          <div><small>Reproduced</small><p>${esc(finding.reproduced || '')}</p></div>
        </div>
        ${(finding.evidence || []).map((item) => `
          <div class="evidence">
            <div class="evidence-top">
              <span class="pill">${esc(item.method)} ${esc(item.status)}</span>
              <span>${esc(item.base)}${esc(item.path)}</span>
              <span>${esc(item.ms)} ms</span><button type="button" class="text-btn copy" data-copy="${esc(item.curl)}">${icon('copy')} Copy cURL</button>
            </div>
            ${item.body_truncated ? `<small>Redacted response preview; full bounded body validated${item.body_item_count != null ? ` (${esc(item.body_item_count)} items)` : '' }.</small>` : ''}
            <pre>${esc(JSON.stringify(item.body, null, 2))}</pre>
            <pre>${esc(item.curl || '')}</pre>
          </div>`).join('')}
      </div>
    </details>`).join('');
}

function renderTrace(report) {
  const events = report.events || report.trace || [];
  if (!events.length) return empty('Trace unavailable', 'This run did not produce a detailed trace log.', 'terminal');
  return `<div class="trace">${events.map((event) => {
    const kind = String(event.kind || '').toUpperCase();
    const error = /ERROR|FAIL/.test(kind);
    const time = event.time ? new Date(event.time).toLocaleTimeString() : '-';
    return `<div class="trace-line ${error ? 'error-line' : ''}"><span class="trace-time">${esc(time)}</span><span class="trace-kind">${esc(kind)}</span><span class="trace-msg">${esc(event.message)}</span></div>`;
  }).join('')}</div>`;
}

function renderHistory() {
  if (!history.length) return empty('No saved runs', 'Completed investigations will be stored here in this browser.', 'clock');
  return history.map((item) => `
    <button class="history-row" data-run="${esc(item.id)}">
      ${icon('clock')}
      <span>
        <strong>${esc(item.target)}</strong>
        <small>${esc(new Date(item.started).toLocaleString())} · ${esc(item.execution_mode || item.mode)} · ${item.checks?.length || 0} checks</small>
      </span>
      <span class="pill">${item.findings?.length || 0} findings · ${esc(item.status)}</span>
      ${icon('chevron')}
    </button>`).join('');
}

function renderView() {
  const view = $('view');
  view.style.animation = 'none';
  void view.offsetWidth;
  view.style.animation = '';

  if (tab === 'history') {
    view.innerHTML = renderHistory();
    return;
  }

  if (!current) {
    view.innerHTML = empty('Ready for the first investigation', 'Choose an environment, refine the goal, and run a real investigation.', 'spark');
    return;
  }

  if (current.status === 'running') { view.innerHTML = empty('Investigation running', 'The trace appears when the batch completes.', 'activity'); return; }
  if (tab === 'overview') view.innerHTML = renderOverview(current);
  else if (tab === 'findings') view.innerHTML = renderFindings(current);
  else view.innerHTML = renderTrace(current);
}

function setTab(next) {
  tab = next;
  document.querySelectorAll('[data-tab]').forEach((node) => {
    node.classList.toggle('active', node.dataset.tab === next);
  });
  renderView();
}

function xmlEscape(text) {
  return esc(text).replace(/&#39;/g, '&apos;');
}

function markdownReport(report) {
  const lines = [
    '# RegressAI run',
    `Requested mode: ${report.mode} | Status: ${report.status}`,
    `Execution mode: ${report.execution_mode || report.mode}`,
    `Selection path: ${report.model?.selection_source || 'deterministic'}`,
    report.model?.fallback_reason || '',
    `Target: ${report.target}`,
    `Reference: ${report.baseline || 'None'}`,
    `Checks: ${report.checks.length} | Findings: ${report.findings.length}`,
    report.evidence_note || '',
    report.error || '',
  ];
  for (const finding of report.findings) {
    lines.push('', `## ${finding.id} - ${finding.title}`,
      `${finding.severity} | ${finding.classification}`,
      `Expected: ${finding.expected}`,
      `Actual: ${finding.actual}`,
      `Reproduced: ${finding.reproduced}`);
    for (const evidence of finding.evidence || []) {
      lines.push(`- ${evidence.method} ${evidence.base}${evidence.path} (${evidence.status})`, '```sh', evidence.curl, '```');
    }
  }
  return `${lines.join('\n')}\n`;
}

function exportLocal(report, format) {
  let text;
  let type;
  if (format === 'json') {
    text = JSON.stringify(report, null, 2);
    type = 'application/json';
  } else if (format === 'md') {
    text = markdownReport(report);
    type = 'text/markdown';
  } else if (format === 'html') {
    text = `<!doctype html><meta charset="utf-8"><title>RegressAI report</title><pre style="white-space:pre-wrap;font:15px system-ui">${esc(markdownReport(report))}</pre>`;
    type = 'text/html';
  } else if (format === 'xml') {
    text = `<?xml version="1.0" encoding="UTF-8"?><testsuite name="RegressAI (${xmlEscape(report.execution_mode || report.mode)})" tests="${report.checks.length}" failures="${report.checks.filter((c) => !c.passed).length}" errors="0">${report.checks.map((check) => `<testcase name="${xmlEscape(check.name)}" classname="${xmlEscape(check.category)}">${check.passed ? '' : `<failure message="${xmlEscape(check.actual)}">${xmlEscape(check.actual)}</failure>`}</testcase>`).join('')}</testsuite>`;
    type = 'application/xml';
  } else {
    return;
  }
  const url = URL.createObjectURL(new Blob([text], { type }));
  const link = document.createElement('a');
  link.href = url;
  link.download = `regressai-${report.id}.${format}`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function startRun(event) {
  event.preventDefault();
  if (running || !initialized || $('start').disabled) return;
  running = true;
  $('form-error').classList.add('hidden');
  modeHint();

  const payload = {
    environment,
    authorized: true,
    target: $('target').value.trim(),
    baseline: $('baseline').value.trim(),
    spec_path: $('spec').value.trim() || '/openapi.json',
    token: '',
    model: '',
    mode: $('mode').value,
    goal: $('goal').value,
    depth: $('depth').value,
    instructions: $('instructions').value.trim(),
  };

  current = {
    status: 'running',
    mode: payload.mode,
    target: payload.target,
    baseline: payload.baseline,
    started: new Date().toISOString(),
    checks: [],
    findings: [],
    requests: [],
    total_operations: 0,
    covered_operations: 0,
  };
  render();

  try {
    const report = await api('/api/runs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    current = {...report, ui: {environment, scenario: $('scenario').value, depth: payload.depth, instructions: payload.instructions, goal: payload.goal}};
    setTab('overview');
    saveReport(current);
    refreshHistory();
    render();
  } catch (error) {
    current = {
      ...current,
      status: 'failed',
      error: error.message,
    };
    $('form-error').textContent = error.message;
    $('form-error').classList.remove('hidden');
    render();
  } finally {
    running = false;
    modeHint();
  }
}

async function init() {
  applyDemoDefaults();
  history = stored();

  try {
    config = await api('/api/config');
  } catch {
    config = { target: 'https://lab.regressai.invalid/v2', baseline: 'https://lab.regressai.invalid/v1', serverless: true, sdk_installed: false, cloud_ready: false };
  }

  applyDemoDefaults();
  $('sdk-label').textContent = config.cloud_ready ? 'Cloud AI configured' : (config.sdk_installed ? 'OpenMinion installed' : 'SDK unavailable');
  $('sdk-dot').classList.toggle('green', !!(config.cloud_ready || config.sdk_installed));
  $('sdk-dot').classList.toggle('red', !config.cloud_ready && !config.sdk_installed);
  initialized = true;
  if (!config.cloud_ready) { $('mode').value = 'deterministic'; $('mode').querySelector('[value=agent]').disabled = true; }
  setEnvironment('demo');
  render();
}

window.addEventListener('DOMContentLoaded', () => {
  $('run-form').addEventListener('submit', startRun);
  $('mode').addEventListener('change', modeHint);
  $('depth').addEventListener('change', modeHint);
  for (const id of ['target','baseline','spec']) $(id).addEventListener('input', modeHint);
  $('export').addEventListener('change', (event) => {
    if (current && event.target.value) exportLocal(current, event.target.value);
    event.target.value = '';
  });

  document.querySelectorAll('.env-card').forEach((card) => {
    card.addEventListener('click', () => setEnvironment(card.dataset.env));
  });

  document.querySelectorAll('.suggestion-chip').forEach((chip) => {
    chip.addEventListener('click', () => setGoal(chip.dataset.goal, chip.dataset.text, true));
  });

  document.querySelectorAll('[data-tab]').forEach((node) => {
    node.addEventListener('click', () => setTab(node.dataset.tab));
  });


  $('view').addEventListener('click', (event) => {
    const copy = event.target.closest('[data-copy]');
    if (copy) { navigator.clipboard.writeText(copy.dataset.copy).then(() => {copy.textContent = 'Copied';}).catch(() => {copy.textContent = 'Copy unavailable';}); return; }
    if (running) return;
    const row = event.target.closest('.history-row');
    if (!row) return;
    const match = history.find((item) => item.id === row.dataset.run);
    if (!match) return;
    current = match;
    setTab('overview');
    render();
  });

  init();
  setGoal('lifecycle', document.querySelector('.suggestion-chip.active')?.dataset.text || '', false);
});
