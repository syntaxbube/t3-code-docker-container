import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { access, mkdir, mkdtemp, readdir, readlink, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { ensureT3, waitForT3 } from '../container/t3-install.mjs';

const quiet = { log() {}, error() {} };
const url = 'https://github.com/pingdotgg/t3code/releases/download/v0.1.14/t3-0.1.14-linux-x64.tar.gz';
const hash = body => createHash('sha256').update(body).digest('hex');
const archive = Buffer.from('fake release archive');

async function setup(t, source = { version: '0.1.14', url, sha256: hash(archive) }) {
  const dir = await mkdtemp(join(tmpdir(), 't3-'));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const sourceFile = join(dir, 't3-release.json');
  await writeFile(sourceFile, JSON.stringify(source));
  return { root: join(dir, 'home/.t3-app'), sourceFile };
}

// Stands in for curl (writes the archive) and tar (extracts a tree with the t3 executable).
function fakeExec(calls, body = archive, { withBinary = true } = {}) {
  return async (cmd, args) => {
    calls.push([cmd, args]);
    if (cmd === 'curl') return writeFile(args[args.indexOf('-o') + 1], body);
    const dest = args[args.indexOf('-C') + 1];
    await mkdir(join(dest, 'node_modules/@cursor/sdk'), { recursive: true });
    if (withBinary) await writeFile(join(dest, 't3'), '');
  };
}

test('only downloads the official T3 Code release archive', async t => {
  const exec = async () => assert.fail('must not download');
  for (const source of [
    { version: '0.1.14', url: 'https://example.com/t3-0.1.14-linux-x64.tar.gz', sha256: hash(archive) },
    { version: '0.1.14', url, sha256: 'abc' },
    { version: '../0', url, sha256: hash(archive) },
  ]) {
    const { root, sourceFile } = await setup(t, source);
    await assert.rejects(ensureT3({ root, sourceFile, exec, log: quiet }), /unexpected contents/);
  }
});

test('installs the verified release, once, and switches releases on update', async t => {
  const { root, sourceFile } = await setup(t);
  const calls = [];
  const options = { root, sourceFile, exec: fakeExec(calls), log: quiet };
  assert.equal(await ensureT3(options), 'installed');
  assert.deepEqual(calls.map(([cmd]) => cmd), ['curl', 'tar']);
  assert.ok(calls[0][1].includes(url));
  assert.ok(calls[1][1].includes('--strip-components=1'));
  const first = `0.1.14-${hash(archive).slice(0, 12)}`;
  assert.equal(await readlink(join(root, 'current')), first);
  await access(join(root, 'current/t3'));
  assert.deepEqual((await readdir(root)).sort(), [first, 'current']); // download staging removed
  assert.equal(await ensureT3(options), 'present');
  assert.equal(calls.length, 2);

  const next = Buffer.from('next release');
  await writeFile(sourceFile, JSON.stringify({ version: '0.1.15', url: url.replaceAll('0.1.14', '0.1.15'), sha256: hash(next) }));
  assert.equal(await ensureT3({ ...options, exec: fakeExec(calls, next) }), 'installed');
  const second = `0.1.15-${hash(next).slice(0, 12)}`;
  assert.equal(await readlink(join(root, 'current')), second);
  assert.deepEqual((await readdir(root)).sort(), [second, 'current']); // the old release is removed
});

test('a checksum mismatch or an archive without t3 installs nothing', async t => {
  const { root, sourceFile } = await setup(t);
  const calls = [];
  await assert.rejects(ensureT3({ root, sourceFile, exec: fakeExec(calls, Buffer.from('tampered')), log: quiet }), /checksum mismatch/);
  assert.deepEqual(calls.map(([cmd]) => cmd), ['curl']);
  assert.deepEqual(await readdir(root), []);
  await assert.rejects(ensureT3({ root, sourceFile, exec: fakeExec(calls, archive, { withBinary: false }), log: quiet }));
  assert.deepEqual(await readdir(root), []);
});

test('waitForT3 retries failed downloads until one succeeds', async () => {
  let attempts = 0;
  const install = async () => { if (++attempts < 3) throw new Error('network down'); return 'installed'; };
  assert.equal(await waitForT3({ install, log: quiet, delays: [1] }), 'installed');
  assert.equal(attempts, 3);
});

test('waitForT3 stops retrying when the container stops', async () => {
  const controller = new AbortController();
  const install = async () => { throw new Error('network down'); };
  const result = waitForT3({ install, log: quiet, signal: controller.signal, delays: [60000] });
  setTimeout(() => controller.abort(), 10);
  assert.equal(await result, 'aborted');
});

test('clears what an interrupted download left behind', async t => {
  const { root, sourceFile } = await setup(t);
  await mkdir(join(root, '.download-abc123/tree'), { recursive: true });
  await writeFile(join(root, '.download-abc123/t3.tar.gz'), 'partial');
  await mkdir(join(root, '0.1.13-0123456789ab'), { recursive: true });
  assert.equal(await ensureT3({ root, sourceFile, exec: fakeExec([]), log: quiet }), 'installed');
  assert.deepEqual((await readdir(root)).sort(), [`0.1.14-${hash(archive).slice(0, 12)}`, 'current']);
});

test('reports the archive being downloaded and its expected size for the setup page', async t => {
  const { root, sourceFile } = await setup(t, { version: '0.1.14', url, sha256: hash(archive), size: archive.length });
  const reports = [];
  await ensureT3({ root, sourceFile, exec: fakeExec([]), log: quiet, onDownload: info => reports.push(info) });
  assert.equal(reports.length, 1);
  assert.equal(reports[0].version, '0.1.14');
  assert.equal(reports[0].total, archive.length);
  assert.match(reports[0].archive, /\.download-[^/]+\/t3\.tar\.gz$/);
  assert.equal(await ensureT3({ root, sourceFile, exec: fakeExec([]), log: quiet, onDownload: info => reports.push(info) }), 'present');
  assert.equal(reports.length, 1, 'no download, no report');
});
