// SPDX-License-Identifier: MIT
// Copyright (c) 2026 syntaxbube
import { execFile, spawn } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { promisify } from 'node:util';
import { createFailureLimiter, createPasswordVerifier, escapeHtml, isSameOrigin, parseCookies, PayloadTooLargeError, readBody } from './http-utils.mjs';
import { PAGE_CSP, renderPage } from './page.mjs';

const run = promisify(execFile);

async function readConnectStatus() {
  const { stdout } = await run('t3', ['connect', 'status', '--json'], { timeout: 30000, maxBuffer: 1024 * 1024, env: { ...process.env, NO_COLOR: '1' } });
  return JSON.parse(stdout);
}

// Short summary of `t3 connect status --json` for the setup and Connect pages.
export function summarizeConnect(status) {
  if (!status) return null;
  if (status.revoked) return { label: 'Authorization revoked, link again', tone: 'err' };
  if (!status.desired) return { label: 'Off', tone: '' };
  if (!status.authenticated || !status.linked) return { label: 'On, waiting for sign-in', tone: 'warn' };
  const reach = status.reachability?.status;
  if (reach === 'reachable') return { label: 'On, reachable', tone: 'ok' };
  return { label: reach ? `On, ${reach}` : 'On, reachability not checked', tone: 'warn' };
}

// `t3 connect link --headless` prints "Open on any device:", the URL on the next line, then "Code: XXXX".
export function parseDeviceAuthorization(output) {
  const code = [...output.matchAll(/^Code:\s*(\S+)/gm)].at(-1)?.[1] ?? null;
  const urls = [...new Set((output.match(/https:\/\/[^\s<>"']+/g) ?? []).map(u => u.replace(/[.,);]+$/, '')).filter(Boolean))];
  return { code, url: urls.at(-1) ?? null };
}

export function createConnectController({ restart, launch = spawn, readStatus = readConnectStatus, statusMaxAgeMs = 60_000 }) {
  let child;
  let output = '';
  let action = null;
  // idle | waiting | restarting | done | failed
  let phase = 'idle';
  let status = null;
  let checkedAt = 0;
  let checking = null;

  const checkStatus = ({ maxAgeMs = 0 } = {}) => {
    if (checking) return checking;
    if (child || Date.now() - checkedAt < maxAgeMs) return Promise.resolve(status);
    checking = readStatus()
      .then(result => { status = result; })
      .catch(() => {})
      .finally(() => { checkedAt = Date.now(); checking = null; })
      .then(() => status);
    return checking;
  };

  return {
    snapshot: () => ({ running: Boolean(child), action, phase, output, status, checking: Boolean(checking), checkedAt }),
    // Starts a refresh when the saved status is old; returns the status known now.
    summary() {
      void checkStatus({ maxAgeMs: statusMaxAgeMs });
      return summarizeConnect(status);
    },
    checkStatus,
    stop: () => child?.kill('SIGTERM'),
    run(next) {
      if (child) return;
      const args = { link: ['link', '--headless'], unlink: ['unlink'] }[next];
      if (!args) throw new Error('Unknown Connect action');
      action = next;
      phase = 'waiting';
      output = 'Starting T3 Connect…\n';
      const current = launch('t3', ['connect', ...args], { stdio: ['ignore', 'pipe', 'pipe'], env: { ...process.env, NO_COLOR: '1' } });
      child = current;
      const append = data => { output = (output + data.toString().replace(/\x1b\[[0-9;]*[A-Za-z]/g, '')).slice(-32768); };
      current.stdout.on('data', append);
      current.stderr.on('data', append);
      let finished = false;
      const finish = () => { finished = true; child = undefined; };
      const timer = setTimeout(() => { append('\nSign-in timed out. Start linking again.'); current.kill('SIGTERM'); }, 15 * 60 * 1000).unref();
      current.once('error', error => { clearTimeout(timer); append(error.message); phase = 'failed'; if (!finished) finish(); });
      current.once('close', async code => {
        clearTimeout(timer);
        if (finished) return;
        if (code === 0) {
          phase = 'restarting';
          append('\nRestarting the T3 server to apply Connect settings…\n');
          try {
            await restart();
            append('Server restarted.');
            phase = 'done';
          } catch (error) {
            append(`Restart failed: ${error.message}`);
            phase = 'failed';
          }
        } else {
          append('\nCommand failed. Review the message above and retry.');
          phase = 'failed';
        }
        finish();
        void checkStatus();
      });
    },
  };
}

const formatTime = ms => new Date(ms).toISOString().slice(11, 19) + ' UTC';

function signInPage({ error, waitSeconds }) {
  const message = error === 'password' ? 'That is not the app password.'
    : error === 'wait' ? `Too many attempts. Try again in ${waitSeconds} s.` : '';
  return renderPage({
    title: 'T3 Connect · Sign in',
    heading: 'T3 Connect',
    body: `  <div class="col">
    <div>
      <h1>Remote access</h1>
      <p class="sub">Enter the app password to manage T3 Connect. It is the same password you use to pair a browser.</p>
    </div>
    <form method="post" action="/umbrel/connect">
      <label class="field${message ? ' invalid' : ''}">
        <input type="password" name="password" placeholder="App password" aria-label="App password" autocomplete="current-password" required autofocus${message ? ' aria-describedby="connect-error" aria-invalid="true"' : ''}>
        <button class="btn" type="submit">Continue</button>
      </label>
      ${message ? `<p class="alert" id="connect-error" role="alert">${escapeHtml(message)}</p>` : ''}
    </form>
  </div>`,
    footer: '<a class="text-button" href="/umbrel">Back to setup</a>',
  });
}

function statusRows(state) {
  const s = state.status;
  if (!s) {
    return `<div class="rows"><div class="row"><span>Status</span><span>${state.checking ? 'Checking…' : state.checkedAt ? 'Could not read the status' : 'Not checked yet'}</span></div></div>`;
  }
  const reach = s.reachability;
  const reachText = !s.desired ? 'Not exposed'
    : reach?.status === 'reachable' ? `Reachable${reach.readyConnections ? ` (${reach.readyConnections} connections)` : ''}`
    : reach?.status ?? 'Not checked';
  const tone = !s.desired ? '' : reach?.status === 'reachable' ? 'ok' : 'warn';
  const row = (label, value, dot) => `<div class="row"><span>${label}</span><span>${dot === undefined ? '' : `<span class="dot ${dot}" aria-hidden="true"></span>`}${escapeHtml(value)}</span></div>`;
  return `<div class="rows">
      ${row('Remote access', s.desired ? 'On' : 'Off', s.desired ? 'ok' : '')}
      ${row('T3 account', s.revoked ? 'Authorization revoked' : s.authenticated ? 'Signed in' : 'Not signed in', s.revoked ? 'err' : s.authenticated ? 'ok' : '')}
      ${row('Reachability', reachText, tone)}
      ${row('Checked', state.checkedAt ? formatTime(state.checkedAt) : '–')}
    </div>`;
}

function linkSteps(state) {
  const { code, url } = parseDeviceAuthorization(state.output);
  const approved = state.phase === 'restarting' || state.phase === 'done';
  const step = (n, cls, content) => `<li class="${cls}"><span aria-hidden="true">${cls === 'done' ? '✓' : n}</span><div>${content}</div></li>`;
  const approve = code || url
    ? `<span>Open the sign-in page on any device and confirm this code.</span>
        ${code ? `<div class="code" aria-label="Device code">${escapeHtml(code)}</div>` : ''}
        ${url && !approved ? `<a class="btn block" href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">Open sign-in page <span aria-hidden="true">↗</span></a>` : ''}`
    : '<span>Waiting for the sign-in link…</span>';
  return `<ol class="steps" aria-label="Linking progress">
      ${step(1, 'done', '<span>Started linking this server</span>')}
      ${step(2, approved ? 'done' : '', approve)}
      ${step(3, state.phase === 'done' ? 'done' : approved ? '' : 'todo', `<span>${state.phase === 'done' ? 'T3 Code restarted with T3 Connect on.' : 'T3 Code restarts once after approval. Running tasks stop.'}</span>`)}
    </ol>`;
}

function controls(state, confirm) {
  // Until the first status read finishes, it is not known whether Connect is on.
  if (state.running || (state.checking && !state.status)) return '';
  if (confirm) {
    return `<div class="confirm" role="alertdialog" aria-labelledby="confirm-title">
      <b id="confirm-title">Turn off remote access?</b>
      <span class="note">T3 Code restarts and running tasks stop. Your T3 account stays signed in, so turning it on again needs no new code.</span>
      <div class="actions">
        <form method="post" action="/umbrel/connect"><input type="hidden" name="confirm" value="1"><button class="btn danger" name="action" value="unlink">Turn off</button></form>
        <a class="btn quiet" href="/umbrel/connect">Cancel</a>
      </div>
    </div>`;
  }
  const on = state.status?.desired;
  return `<div class="actions">
      <form method="post" action="/umbrel/connect">
        ${on ? '' : '<button class="btn" name="action" value="link">Turn on remote access</button>'}
        <button class="btn quiet" name="action" value="status">Check again</button>
        ${on ? '<button class="btn quiet" name="action" value="unlink">Turn off</button>' : ''}
      </form>
    </div>
    <p class="note">${on ? 'Use T3 Code from the T3 desktop or mobile app, or <a class="text-button" href="https://app.t3.codes" target="_blank" rel="noopener noreferrer">app.t3.codes</a>, signed in to the same T3 account.' : 'Turning it on asks you to approve this server with your T3 account. T3 Code then restarts once, which stops running tasks.'}</p>`;
}

function connectPage(state, { confirm }) {
  const summary = summarizeConnect(state.status);
  const pill = state.running ? { label: state.phase === 'restarting' ? 'Restarting' : state.action === 'unlink' ? 'Turning off' : 'Waiting for approval', tone: 'warn' }
    : summary ? { label: summary.label, tone: summary.tone } : null;
  const showSteps = state.action === 'link' && state.phase !== 'idle';
  const result = !state.running && state.phase === 'failed'
    ? '<p class="alert" role="alert">The last change did not finish. The command output below says why.</p>' : '';
  return renderPage({
    title: 'T3 Connect',
    heading: 'T3 Connect',
    pill,
    refresh: state.running || state.checking ? 3 : 0,
    body: `  <div class="col wide">
    <div>
      <h1>Remote access</h1>
      <p class="sub">Reach this T3 Code server from the T3 apps on your phone or another computer, through your T3 account.</p>
    </div>
    ${showSteps && (state.running || state.phase !== 'failed') ? linkSteps(state) : ''}
    ${result}
    ${statusRows(state)}
    ${controls(state, confirm)}
    ${state.output ? `<details${state.phase === 'failed' ? ' open' : ''}><summary>Command output</summary><pre>${escapeHtml(state.output)}</pre></details>` : ''}
  </div>`,
    footer: '<a class="text-button" href="/umbrel">Back to setup</a>',
  });
}

// Access needs the app password, entered once in a form; the page then keeps a short session
// in an HttpOnly cookie scoped to /umbrel/connect.
export function createConnectHandler({ password, controller, sessionTtlMs = 30 * 60 * 1000 }) {
  const verifyPassword = createPasswordVerifier(password);
  const failures = createFailureLimiter();
  const sessions = new Map();
  const hasSession = req => {
    const id = parseCookies(req.headers.cookie).get('t3_umbrel_connect');
    const expires = id && sessions.get(id);
    if (!expires) return false;
    if (expires < Date.now()) { sessions.delete(id); return false; }
    return true;
  };
  const newSession = () => {
    const now = Date.now();
    for (const [id, expires] of sessions) if (expires < now) sessions.delete(id);
    if (sessions.size >= 100) sessions.delete(sessions.keys().next().value);
    const id = randomBytes(32).toString('base64url');
    sessions.set(id, now + sessionTtlMs);
    return `t3_umbrel_connect=${id}; Path=/umbrel/connect; HttpOnly; SameSite=Strict; Max-Age=${Math.floor(sessionTtlMs / 1000)}`;
  };
  const send = (res, html) => {
    res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
    res.end(html);
  };
  const redirect = (res, location, headers = {}) => {
    res.writeHead(303, { location, ...headers });
    res.end();
  };

  return async (req, res) => {
    res.setHeader('cache-control', 'no-store');
    res.setHeader('referrer-policy', 'same-origin');
    res.setHeader('content-security-policy', `${PAGE_CSP}; frame-ancestors 'none'`);
    const query = new URLSearchParams((req.url || '').split('?')[1] ?? '');

    if (req.method === 'POST') {
      if (!isSameOrigin(req)) { res.writeHead(403); return res.end('Forbidden'); }
      let form;
      try {
        form = new URLSearchParams(await readBody(req, 1024));
      } catch (error) {
        if (!res.destroyed) {
          if (error instanceof PayloadTooLargeError) {
            res.writeHead(413, { connection: 'close' });
            res.end('Request too large');
          } else {
            res.writeHead(400);
            res.end('Setup request interrupted. Reload and try again.');
          }
        }
        return;
      }
      if (!hasSession(req)) {
        if (!form.has('password')) return redirect(res, '/umbrel/connect');
        if (failures.isBlocked()) return redirect(res, '/umbrel/connect?error=wait');
        if (!verifyPassword(form.get('password'))) {
          failures.recordFailure();
          return redirect(res, '/umbrel/connect?error=password');
        }
        failures.reset();
        return redirect(res, '/umbrel/connect', { 'set-cookie': newSession() });
      }
      const action = form.get('action');
      if (action === 'status') {
        void controller.checkStatus();
        return redirect(res, '/umbrel/connect');
      }
      if (action === 'unlink' && form.get('confirm') !== '1') return redirect(res, '/umbrel/connect?confirm=unlink');
      if (action !== 'link' && action !== 'unlink') { res.writeHead(400); return res.end('Unknown action'); }
      controller.run(action);
      return redirect(res, '/umbrel/connect');
    }
    if (req.method !== 'GET') { res.writeHead(405); return res.end(); }
    if (!hasSession(req)) {
      const error = query.get('error');
      return send(res, signInPage({ error, waitSeconds: failures.retryAfterSeconds() }));
    }
    const state = controller.snapshot();
    if (!state.running && !state.checkedAt && !state.checking) {
      void controller.checkStatus();
      state.checking = true;
    }
    return send(res, connectPage(state, { confirm: query.get('confirm') === 'unlink' }));
  };
}
