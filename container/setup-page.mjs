// SPDX-License-Identifier: MIT
// Copyright (c) 2026 syntaxbube
import { escapeHtml } from './http-utils.mjs';
import { formatMegabytes, renderPage } from './page.mjs';

const PHASES = {
  downloading: { label: 'Downloading', tone: 'warn', heading: 'Getting T3 Code ready', text: 'Downloading the official T3 Code release into your storage. This takes a few minutes on first start and after updates.' },
  starting: { label: 'Starting', tone: 'warn', heading: 'T3 Code is starting', text: '' },
  restarting: { label: 'Restarting', tone: 'warn', heading: 'T3 Code is restarting', text: 'Applying T3 Connect settings.' },
  running: { label: 'Running', tone: 'ok' },
};

const TOOL_STATES = {
  ready: { label: 'Ready', tone: 'ok' },
  downloading: { label: 'Downloading', tone: 'warn' },
  installing: { label: 'Installing', tone: 'warn' },
  failed: { label: 'Install failed, restart the app to retry', tone: 'err' },
};

function errorMessage({ error, triesLeft, waitSeconds }) {
  if (error === 'password') {
    if (triesLeft === 0) return `That is not the app password. Too many attempts: wait ${waitSeconds} s before trying again.`;
    return `That is not the app password. ${triesLeft} ${triesLeft === 1 ? 'try' : 'tries'} left before a one-minute pause.`;
  }
  if (error === 'wait') {
    return waitSeconds > 0 ? `Too many attempts. Try again in ${waitSeconds} s.` : 'You can try again now.';
  }
  if (error === 'starting') return 'T3 Code is not ready yet. Try again in a moment.';
  return '';
}

function pairForm(state, ready) {
  const message = errorMessage(state);
  const invalid = state.error === 'password' || state.error === 'wait';
  return `<form method="post" action="/umbrel/pair">
      <label class="field${invalid ? ' invalid' : ''}">
        <input type="password" name="password" placeholder="App password" aria-label="App password" autocomplete="current-password" required${ready ? '' : ' disabled'}${message ? ' aria-describedby="pair-error" aria-invalid="true"' : ''}${state.paired ? '' : ' autofocus'}>
        <button class="btn" type="submit"${ready ? '' : ' disabled'}>Pair <kbd aria-hidden="true">↵</kbd></button>
      </label>
      ${message ? `<p class="alert" id="pair-error" role="alert">${escapeHtml(message)}</p>` : ''}
    </form>`;
}

function statusRows({ tools = [] }) {
  const rows = tools.map(tool => {
    const state = TOOL_STATES[tool.state] ?? TOOL_STATES.installing;
    const name = tool.version ? `${tool.name} ${tool.version}` : tool.name;
    return `<div class="row"><span>${escapeHtml(name)}</span><span><span class="dot ${state.tone}" aria-hidden="true"></span>${escapeHtml(state.label)}</span></div>`;
  });
  rows.push('<div class="row"><span>Projects folder</span><span class="mono">/home/node/projects</span></div>');
  return `<div class="rows" aria-label="Status">${rows.join('')}</div>`;
}

function connectCard({ connect }) {
  const status = connect ? `<small><span class="dot ${connect.tone}" aria-hidden="true"></span>${escapeHtml(connect.label)}</small>` : '<small>Use T3 Code from your phone or another computer</small>';
  return `<a class="card" href="/umbrel/connect"><span><b>Remote access with T3 Connect</b>${status}</span></a>`;
}

function progress({ download }) {
  if (!download?.received) return '';
  const { received, total } = download;
  if (!total) return `<p class="note mono">${formatMegabytes(received)} downloaded</p>`;
  const percent = Math.min(100, Math.round((received / total) * 100));
  return `<div class="stack"><div class="progress" role="progressbar" aria-label="Download" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${percent}"><span style="width:${percent}%"></span></div>
    <p class="note mono">${formatMegabytes(received)} of ${formatMegabytes(total)}</p></div>`;
}

export function renderSetupPage(state) {
  const phase = PHASES[state.phase] ?? PHASES.starting;
  const ready = state.phase === 'running';
  let main;
  if (!ready) {
    main = `<div>
      <h1>${escapeHtml(phase.heading)}</h1>
      ${phase.text ? `<p class="sub">${escapeHtml(phase.text)}</p>` : ''}
    </div>
    ${progress(state)}
    ${pairForm(state, false)}`;
  } else if (state.paired) {
    main = `<div>
      <h1>Welcome back</h1>
      <p class="sub">This browser is paired with T3 Code.</p>
    </div>
    <a class="btn block" href="/">Open T3 Code</a>
    <details${state.error ? ' open' : ''}>
      <summary>Pair again with the app password</summary>
      ${pairForm(state, true)}
    </details>`;
  } else {
    main = `<div>
      <h1>Pair this browser</h1>
      <p class="sub">Enter the app password from T3 Code's page in Umbrel. Not your Umbrel login.</p>
    </div>
    ${pairForm(state, true)}`;
  }
  return renderPage({
    title: 'T3 Code · Setup',
    heading: 'T3 Code',
    pill: phase,
    refresh: ready ? 0 : 3,
    body: `  <div class="col">
    ${main}
    ${connectCard(state)}
    ${statusRows(state)}
  </div>`,
    footer: ready && !state.paired ? '<a class="text-button" href="/">Already paired? Open T3 Code</a>' : '',
  });
}
