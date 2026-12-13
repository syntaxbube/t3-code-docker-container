// SPDX-License-Identifier: MIT
// Copyright (c) 2026 syntaxbube
import { spawn, execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { readFileSync, statSync } from 'node:fs';
import { mkdir } from 'node:fs/promises';
import http from 'node:http';
import { createGateway } from './gateway.mjs';
import { createConnectController, createConnectHandler } from './connect.mjs';
import { ensureClaudeCode } from './claude-install.mjs';
import { waitForT3 } from './t3-install.mjs';

const password = process.env.APP_PASSWORD;
if (!password) throw new Error('APP_PASSWORD must be supplied by Umbrel');
delete process.env.APP_PASSWORD;
await mkdir('/home/node/projects', { recursive: true });

let stopping = false;
let restarting = false;
let backend;
let installing = true;
let ready = false;
let download = null;
let claudeState = process.env.T3_INSTALL_CLAUDE_CODE === '0' ? 'disabled' : 'installing';
const shutdown = new AbortController();

let t3Version = null;
try { t3Version = JSON.parse(readFileSync('/usr/local/share/t3-umbrel/t3-release.json', 'utf8')).version; } catch {}

const probe = () => new Promise(resolve => {
  const req = http.get({ hostname: '127.0.0.1', port: 3773, path: '/.well-known/t3/environment', timeout: 2000 }, res => { res.resume(); resolve(res.statusCode === 200); });
  req.on('timeout', () => req.destroy());
  req.on('error', () => resolve(false));
});

// The setup page reports "Starting" until T3 answers.
async function watchReady(child) {
  while (backend === child && child.exitCode === null && !stopping) {
    if (await probe()) { if (backend === child) ready = true; return; }
    await new Promise(resolve => setTimeout(resolve, 500));
  }
}

function startBackend() {
  ready = false;
  backend = spawn('t3', ['serve', '--host', '127.0.0.1', '--port', '3773'], { stdio: ['ignore', 'inherit', 'inherit'] });
  void watchReady(backend);
  backend.on('error', error => { console.error(error.message); process.exit(1); });
  backend.on('exit', code => {
    if (!restarting) { gateway.close(); process.exit(stopping ? 0 : code || 1); }
  });
}

const connect = createConnectController({
  restart: async () => {
    if (stopping) return;
    restarting = true;
    try {
      const current = backend;
      if (current && current.exitCode === null && current.signalCode === null) {
        await new Promise(resolve => {
          const timer = setTimeout(() => { current.kill('SIGKILL'); }, 20000);
          current.once('exit', () => { clearTimeout(timer); resolve(); });
          current.kill('SIGTERM');
        });
      }
      if (!stopping) startBackend();
    } finally { restarting = false; }
  },
});

function downloadedBytes() {
  try { return statSync(download.archive).size; } catch { return 0; }
}

function status() {
  const phase = installing ? (download ? 'downloading' : 'starting') : restarting ? 'restarting' : ready ? 'running' : 'starting';
  const tools = [{ name: 'T3 Code', version: t3Version, state: installing ? (download ? 'downloading' : 'installing') : 'ready' }];
  if (claudeState !== 'disabled') tools.push({ name: 'Claude Code', version: process.env.T3_CLAUDE_CODE_VERSION, state: claudeState });
  return {
    phase,
    tools,
    download: installing && download ? { received: downloadedBytes(), total: download.total } : null,
    connect: phase === 'running' ? connect.summary() : null,
  };
}

const exec = promisify(execFile);
const gateway = createGateway({
  password,
  status,
  connectHandler: createConnectHandler({ password, controller: connect }),
  startingMessage: () => installing
    ? 'T3 Code is being downloaded from its official release (first start or update). This can take a few minutes; please retry shortly.'
    : 'T3 Code is starting. Please retry shortly.',
  mint: async () => {
    const { stdout } = await exec('t3', ['auth', 'pairing', 'create', '--json', '--ttl', '5m', '--label', 'Umbrel browser'], { timeout: 30000, maxBuffer: 1024 * 1024 });
    const { credential } = JSON.parse(stdout);
    if (typeof credential !== 'string' || !credential) throw new Error('No pairing credential');
    return credential;
  },
});

gateway.listen(8080, '0.0.0.0');
void ensureClaudeCode({ signal: shutdown.signal }).then(result => {
  claudeState = { present: 'ready', installed: 'ready', failed: 'failed' }[result] ?? 'disabled';
});

function stop(signal = 'SIGTERM') {
  if (stopping) return;
  stopping = true;
  shutdown.abort();
  connect.stop();
  gateway.close();
  gateway.closeAllConnections();
  if (!backend || backend.exitCode !== null || backend.signalCode !== null) process.exit(0);
  backend.kill(signal);
  setTimeout(() => { backend.kill('SIGKILL'); process.exit(1); }, 20000).unref();
}
process.on('SIGTERM', () => stop());
process.on('SIGINT', () => stop('SIGINT'));

// Handlers above are registered first, so stopping the app during the download exits cleanly.
if (await waitForT3({ signal: shutdown.signal, onDownload: info => { download = info; } }) !== 'aborted') {
  installing = false;
  if (!stopping) startBackend();
}
