// The Capy Dock app's script (in t3code-capy/docker-compose.yml) against a stand-in for Capy's
// downloads and for the dock itself, which behaves like `capy dock` 0.11: it pairs only in a
// terminal, shows a link and a code, waits for approval in Capy, then asks to confirm.
import test from 'node:test';
import assert from 'node:assert/strict';
import { execFile, spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { chmod, mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { promisify } from 'node:util';

const run = promisify(execFile);
const root = new URL('..', import.meta.url).pathname;

// The script is the last item of the dock service's command; Compose turns $$ into $.
async function dockScript() {
  const lines = (await readFile(join(root, 't3code-capy/docker-compose.yml'), 'utf8')).split('\n');
  const start = lines.findIndex((line, i) => line === '      - |' && lines[i - 1] === '      - -e') + 1;
  assert.ok(start > 0, 'script block not found');
  const body = [];
  for (const line of lines.slice(start)) {
    if (line && !line.startsWith('        ')) break;
    body.push(line.slice(8));
  }
  return body.join('\n').replaceAll('$$', '$');
}

const FAKE_DOCK = `#!/bin/bash
paired="$HOME/.capy/fake-paired"
case "$1 $2" in
  "dock verify") exit 0 ;;
  "dock version") echo 9.9.9; exit 0 ;;
  "dock status")
    if [ -f "$paired" ]; then echo "│  device   umbrel in Acme"; else echo "│  device   not paired · run capy dock in a terminal"; fi
    exit 0 ;;
esac
echo "args: $*" > "$HOME/dock-args"
if [ ! -f "$paired" ]; then
  [ -t 0 ] || { echo "This machine is not paired, and pairing needs an interactive terminal"; exit 1; }
  printf '\\033[2m Scan the code, or open\\033[0m \\033[36mhttps://capy.ai/settings/devices/link#code=ABCD-EFGH\\033[0m\\n'
  printf ' Code  ABCD-EFGH\\n'
  while [ ! -f "$HOME/approved" ]; do printf '\\r Waiting for approval · expires in 4:59'; sleep 0.2; done
  printf '\\n Approved in \\033[1mAcme\\033[0m as \\033[1mumbrel\\033[0m\\n Device dev_1. Continue only if you approved this code yourself.\\n'
  printf ' Pair this machine with Acme?\\n'
  IFS= read -rsn1 key
  if [ "$key" != y ]; then echo " Pairing declined; nothing was saved."; exit 1; fi
  touch "$paired"
  printf ' Paired \\033[2m· token saved in ~/.capy/dock\\033[0m\\n'
fi
echo " Connected to api.capy.ai"
while sleep 1; do :; done
`;

async function startMirror(t, { badChecksum = false } = {}) {
  const work = await mkdtemp(join(tmpdir(), 'capy-mirror-'));
  t.after(() => rm(work, { recursive: true, force: true }));
  await mkdir(join(work, 'capy-dock/bin'), { recursive: true });
  await writeFile(join(work, 'capy-dock/bin/capy'), FAKE_DOCK);
  await chmod(join(work, 'capy-dock/bin/capy'), 0o755);
  const archive = `capy-dock-linux-${process.arch === 'arm64' ? 'arm64' : 'x64'}.tar.gz`;
  await run('tar', ['-czf', join(work, archive), '-C', work, 'capy-dock']);
  const bytes = await readFile(join(work, archive));
  const sum = badChecksum ? '0'.repeat(64) : createHash('sha256').update(bytes).digest('hex');
  const files = { '/latest': '9.9.9\n', '/9.9.9/SHA256SUMS': `${sum}  ${archive}\n`, [`/9.9.9/${archive}`]: bytes };
  const server = createServer((req, res) => {
    const body = files[req.url];
    res.writeHead(body === undefined ? 404 : 200).end(body);
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  t.after(() => server.close());
  return `http://127.0.0.1:${server.address().port}`;
}

async function startApp(t, base) {
  const home = await mkdtemp(join(tmpdir(), 'capy-home-'));
  t.after(() => rm(home, { recursive: true, force: true }));
  const scriptFile = join(home, '..', `capy-dock-${process.pid}-${Date.now()}.mjs`);
  await writeFile(scriptFile, await dockScript());
  t.after(() => rm(scriptFile, { force: true }));
  const port = 20000 + Math.floor(Math.random() * 20000);
  const app = spawn(process.execPath, [scriptFile], {
    env: { PATH: process.env.PATH, HOME: home, PORT: String(port), CAPY_DOCK_BASE: base },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  let log = '';
  app.stdout.on('data', (chunk) => { log += chunk; });
  app.stderr.on('data', (chunk) => { log += chunk; });
  const exited = new Promise((resolve) => app.on('exit', resolve));
  t.after(async () => { if (app.exitCode === null) { app.kill('SIGTERM'); await exited; } });
  const url = `http://127.0.0.1:${port}/`;
  const page = async () => {
    try { return await (await fetch(url)).text(); } catch { return ''; }
  };
  const waitFor = async (pattern, what) => {
    const deadline = Date.now() + 15000;
    for (;;) {
      const html = await page();
      if (pattern.test(html)) return html;
      if (Date.now() > deadline) assert.fail(`page never showed ${what}:\n${html}\n--- log ---\n${log}`);
      await new Promise((resolve) => setTimeout(resolve, 200));
    }
  };
  return { home, url, waitFor, log: () => log, app, exited };
}

test('pairs through the page: link, approval in Capy, then confirmation', async (t) => {
  const { home, url, waitFor, log, app, exited } = await startApp(t, await startMirror(t));
  const pairing = await waitFor(/Approve in Capy/, 'the pairing link');
  assert.match(pairing, /href="https:\/\/capy\.ai\/settings\/devices\/link#code=ABCD-EFGH"/);
  assert.match(pairing, /<strong>ABCD-EFGH<\/strong> · expires in 4:59/);
  assert.match(await readFile(join(home, 'dock-args'), 'utf8'), new RegExp(`--dir ${home}/projects`));

  await writeFile(join(home, 'approved'), '');
  const question = await waitFor(/Pair this Umbrel with Acme\?/, 'the confirmation');
  assert.match(question, /as <strong>umbrel<\/strong>/);
  assert.doesNotMatch(question, /http-equiv="refresh"/, 'the question must not reload away');
  const token = question.match(/name="token" value="([0-9a-f]{32})"/)[1];

  const forged = await fetch(new URL('confirm', url), { method: 'POST', body: new URLSearchParams({ answer: 'yes', token: 'f'.repeat(32) }), redirect: 'manual' });
  assert.equal(forged.status, 409, 'an answer without the question token is refused');
  const answered = await fetch(new URL('confirm', url), { method: 'POST', body: new URLSearchParams({ answer: 'yes', token }), redirect: 'manual' });
  assert.equal(answered.status, 303);

  const paired = await waitFor(/This Umbrel is paired with Capy/, 'the paired state');
  await waitFor(/umbrel in Acme/, 'the status from capy dock status');
  assert.match(paired, /http-equiv="refresh"/);
  assert.match(paired, /<th>github<\/th><td>no token: set one in the app&#39;s settings/, 'without a token the page says how to add one');
  assert.doesNotMatch(log(), /ABCD-EFGH/, 'the pairing code stays out of the log');
  assert.match(log(), /Connected to api\.capy\.ai/, 'the paired dock logs to the app log');

  app.kill('SIGTERM');
  await exited;
  const { stdout } = await run('ps', ['-eo', 'args']);
  assert.doesNotMatch(stdout, new RegExp(`${home}/.capy/bin/capy dock`), 'the dock stops with the app');
});

test('declining the confirmation saves nothing and shows a new code', async (t) => {
  const { home, url, waitFor, log } = await startApp(t, await startMirror(t));
  await waitFor(/Approve in Capy/, 'the pairing link');
  await writeFile(join(home, 'approved'), '');
  const token = (await waitFor(/Pair this Umbrel with Acme\?/, 'the confirmation')).match(/name="token" value="(\w+)"/)[1];
  await rm(join(home, 'approved'));
  await fetch(new URL('confirm', url), { method: 'POST', body: new URLSearchParams({ answer: 'no', token }), redirect: 'manual' });
  await waitFor(/Approve in Capy/, 'a new pairing link');
  assert.match(log(), /Capy Dock stopped \(exit 1\); starting it again/);
});

test('refuses a download that fails its checksum', async (t) => {
  const { home, waitFor } = await startApp(t, await startMirror(t, { badChecksum: true }));
  const html = await waitFor(/Capy Dock is not installed/, 'the install error');
  assert.match(html, /checksum mismatch for capy-dock-linux-/);
  await assert.rejects(readFile(join(home, '.capy/bin/capy')));
});
