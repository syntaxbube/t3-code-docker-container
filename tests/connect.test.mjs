import { test } from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import { EventEmitter } from 'node:events';
import { PassThrough } from 'node:stream';
import { createConnectController, createConnectHandler, parseDeviceAuthorization, summarizeConnect } from '../container/connect.mjs';

// Output format of `t3 connect link --headless` in T3 Code 0.1.15.
const LINK_OUTPUT = 'Starting T3 Connect…\nSign in to T3 Connect. Open on any device:\n  https://t3.codes/device?code=WDJB-MJHT\nCode: WDJB-MJHT\nWaiting for approval. Expires in 10 min. Ctrl+C cancels.\n';
// `t3 connect status --json` in T3 Code 0.1.15, linked and unlinked.
const LINKED = { desired: true, authenticated: true, linked: true, revoked: false, reachability: { status: 'reachable', checkedAt: '2026-12-09T15:08:03.303Z', readyConnections: 4, protocol: 'quic' } };
const OFF = { desired: false, authenticated: false, linked: false, revoked: false, reachability: null };

function fakeController(state = {}) {
  const calls = [];
  return {
    calls,
    snapshot: () => ({ running: false, action: null, phase: 'idle', output: '', status: OFF, checking: false, checkedAt: Date.now(), ...state }),
    run: action => calls.push(action),
    checkStatus: async () => { calls.push('status'); },
  };
}

async function serve(t, handler) {
  const server = http.createServer(handler);
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  t.after(() => { server.closeAllConnections(); server.close(); });
  return `http://127.0.0.1:${server.address().port}`;
}

async function signIn(origin, password = 'secret') {
  const res = await fetch(origin, { method: 'POST', headers: { origin, 'content-type': 'application/x-www-form-urlencoded' }, body: new URLSearchParams({ password }), redirect: 'manual' });
  return { res, cookie: res.headers.get('set-cookie')?.split(';')[0] };
}

test('Connect setup needs the app password once, then a scoped session cookie', async t => {
  const controller = fakeController({ running: true, action: 'link', phase: 'waiting', output: '<script>bad</script>\n' + LINK_OUTPUT });
  const origin = await serve(t, createConnectHandler({ password: 'secret', controller }));
  const locked = await fetch(origin);
  assert.equal(locked.status, 200);
  const lockedHtml = await locked.text();
  assert.match(lockedHtml, /name="password"/);
  assert.doesNotMatch(lockedHtml, /WDJB-MJHT/);
  assert.equal(locked.headers.get('www-authenticate'), null);
  assert.doesNotMatch(await (await fetch(origin, { headers: { cookie: 't3_umbrel_connect=forged' } })).text(), /WDJB-MJHT/);

  const wrong = await signIn(origin, 'nope');
  assert.equal(wrong.res.headers.get('location'), '/umbrel/connect?error=password');
  assert.equal(wrong.cookie, undefined);
  assert.match(await (await fetch(`${origin}/?error=password`)).text(), /That is not the app password/);

  const { res, cookie } = await signIn(origin);
  assert.equal(res.status, 303);
  assert.match(res.headers.get('set-cookie'), /Path=\/umbrel\/connect; HttpOnly; SameSite=Strict; Max-Age=1800/);
  const page = await fetch(origin, { headers: { cookie } });
  const html = await page.text();
  assert.equal(page.headers.get('cache-control'), 'no-store');
  assert.match(page.headers.get('content-security-policy'), /frame-ancestors 'none'/);
  assert.match(html, /&lt;script&gt;/);
  assert.doesNotMatch(html, /<script/);
  assert.match(html, /aria-label="Device code">WDJB-MJHT</);
  assert.match(html, /href="https:\/\/t3\.codes\/device\?code=WDJB-MJHT" target="_blank"/);
  assert.match(html, /http-equiv="refresh"/);

  const post = (body, requestOrigin = origin) => fetch(origin, { method: 'POST', headers: { cookie, origin: requestOrigin }, body, redirect: 'manual' });
  assert.equal((await post('action=link', 'http://evil.test')).status, 403);
  assert.equal((await fetch(origin, { method: 'POST', headers: { origin }, body: 'action=link', redirect: 'manual' })).headers.get('location'), '/umbrel/connect');
  assert.deepEqual(controller.calls, []);
  await post('action=link');
  assert.deepEqual(controller.calls, ['link']);
});

test('turning remote access off needs a confirmation step', async t => {
  const controller = fakeController({ status: LINKED });
  const origin = await serve(t, createConnectHandler({ password: 'secret', controller }));
  const { cookie } = await signIn(origin);
  const html = await (await fetch(origin, { headers: { cookie } })).text();
  assert.match(html, /Reachable \(4 connections\)/);
  assert.match(html, /value="unlink">Turn off/);
  const post = body => fetch(origin, { method: 'POST', headers: { cookie, origin }, body, redirect: 'manual' });
  const first = await post('action=unlink');
  assert.equal(first.headers.get('location'), '/umbrel/connect?confirm=unlink');
  assert.deepEqual(controller.calls, []);
  const confirm = await (await fetch(`${origin}/?confirm=unlink`, { headers: { cookie } })).text();
  assert.match(confirm, /Turn off remote access\?/);
  assert.match(confirm, /name="confirm" value="1"/);
  await post('confirm=1&action=unlink');
  assert.deepEqual(controller.calls, ['unlink']);
  await post('action=status');
  assert.deepEqual(controller.calls, ['unlink', 'status']);
  assert.equal((await post('action=logout')).status, 400);
});

test('Connect sign-in is rate limited', async t => {
  const origin = await serve(t, createConnectHandler({ password: 'secret', controller: fakeController() }));
  for (let i = 0; i < 6; i++) assert.equal((await fetch(origin)).status, 200);
  for (let i = 0; i < 5; i++) assert.equal((await signIn(origin, 'wrong')).res.headers.get('location'), '/umbrel/connect?error=password');
  assert.equal((await signIn(origin, 'wrong')).res.headers.get('location'), '/umbrel/connect?error=wait');
  const blocked = await signIn(origin);
  assert.equal(blocked.res.headers.get('location'), '/umbrel/connect?error=wait');
  assert.equal(blocked.cookie, undefined);
  assert.match(await (await fetch(`${origin}/?error=wait`)).text(), /Try again in \d+ s/);
});

test('status and device code parsing match the T3 CLI output', () => {
  assert.deepEqual(parseDeviceAuthorization(LINK_OUTPUT), { code: 'WDJB-MJHT', url: 'https://t3.codes/device?code=WDJB-MJHT' });
  assert.deepEqual(parseDeviceAuthorization('Starting T3 Connect…\n'), { code: null, url: null });
  assert.deepEqual(summarizeConnect(LINKED), { label: 'On, reachable', tone: 'ok' });
  assert.deepEqual(summarizeConnect(OFF), { label: 'Off', tone: '' });
  assert.equal(summarizeConnect({ ...LINKED, reachability: { status: 'unreachable' } }).label, 'On, unreachable');
  assert.equal(summarizeConnect({ ...LINKED, revoked: true }).tone, 'err');
  assert.equal(summarizeConnect(null), null);
});

test('headless linking is single-flight, restarts only after success, then rechecks status', async () => {
  const launches = [];
  let restarts = 0;
  let statusReads = 0;
  const controller = createConnectController({
    restart: async () => { restarts++; },
    readStatus: async () => { statusReads++; return LINKED; },
    launch: (command, args) => {
      const child = new EventEmitter();
      child.stdout = new PassThrough(); child.stderr = new PassThrough();
      child.kill = () => child.emit('close', 1);
      launches.push({ command, args, child }); return child;
    },
  });
  controller.run('link'); controller.run('link');
  assert.equal(launches.length, 1);
  assert.deepEqual(launches[0].args, ['connect', 'link', '--headless']);
  assert.equal(controller.snapshot().phase, 'waiting');
  launches[0].child.stdout.write(LINK_OUTPUT);
  assert.match(controller.snapshot().output, /Code: WDJB-MJHT/);
  launches[0].child.emit('close', 0);
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(restarts, 1);
  assert.equal(controller.snapshot().running, false);
  assert.equal(controller.snapshot().phase, 'done');
  assert.equal(statusReads, 1);
  assert.deepEqual(controller.snapshot().status, LINKED);
  assert.deepEqual(controller.summary(), { label: 'On, reachable', tone: 'ok' });
  assert.equal(statusReads, 1, 'a fresh status is not read again');
  assert.throws(() => controller.run('status'), /Unknown Connect action/);
  controller.run('link'); launches[1].child.emit('close', 1);
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(restarts, 1);
  assert.equal(controller.snapshot().phase, 'failed');
  assert.match(controller.snapshot().output, /Command failed/);
});

test('an interrupted setup submission cannot escape the HTTP handler', async () => {
  const handler = createConnectHandler({ password: 'secret', controller: { run: () => assert.fail('must not run') } });
  const req = { method: 'POST', url: '/umbrel/connect', headers: { host: 'umbrel:3774', origin: 'http://umbrel:3774' }, async *[Symbol.asyncIterator]() { throw new Error('ECONNRESET'); } };
  const res = { setHeader() {}, writeHead(code) { this.code = code; }, end() {} };
  await assert.doesNotReject(handler(req, res));
  assert.equal(res.code, 400);
});
