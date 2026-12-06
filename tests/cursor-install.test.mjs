import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { access, mkdtemp, mkdir, readdir, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { ensureCursorSdk } from '../container/cursor-install.mjs';

const quiet = { log() {}, error() {} };
const url = 'https://github.com/pingdotgg/t3code/releases/download/v0.1.14/t3-0.1.14-linux-x64.tar.gz';
const archive = Buffer.from('fake release archive');
const sha256 = createHash('sha256').update(archive).digest('hex');
const root = 't3-0.1.14-linux-x64';

async function setup(t, source = { version: '1.5.5', url, sha256, root }) {
  const dir = await mkdtemp(join(tmpdir(), 'cursor-'));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const sourceFile = join(dir, 'cursor-sdk.json');
  if (source) await writeFile(sourceFile, JSON.stringify(source));
  return { dir, prefix: join(dir, 'home/.cursor-sdk'), sourceFile };
}

// Stands in for curl (writes the archive) and tar (extracts the SDK into the staging directory).
function fakeExec(calls, body = archive) {
  return async (cmd, args) => {
    calls.push([cmd, args]);
    if (cmd === 'curl') return writeFile(args[args.indexOf('-o') + 1], body);
    const dest = args[args.indexOf('-C') + 1];
    await mkdir(join(dest, 'node_modules/@cursor/sdk'), { recursive: true });
    await writeFile(join(dest, 'node_modules/@cursor/sdk/package.json'), '{"version":"1.5.5"}');
  };
}

test('does nothing when disabled, or when the release has no Cursor SDK', async t => {
  const exec = async () => assert.fail('must not download');
  const { prefix, sourceFile } = await setup(t);
  assert.equal(await ensureCursorSdk({ env: { T3_INSTALL_CURSOR_SDK: '0' }, prefix, sourceFile, exec, log: quiet }), 'disabled');
  const missing = await setup(t, null);
  assert.equal(await ensureCursorSdk({ env: {}, prefix: missing.prefix, sourceFile: missing.sourceFile, exec, log: quiet }), 'no-source');
});

test('only downloads the official T3 Code release archive', async t => {
  const exec = async () => assert.fail('must not download');
  for (const source of [
    { version: '1.5.5', url: 'https://example.com/t3-0.1.14-linux-x64.tar.gz', sha256, root },
    { version: '1.5.5', url, sha256: 'abc', root },
    { version: '1.5.5', url, sha256, root: '../etc' },
  ]) {
    const { prefix, sourceFile } = await setup(t, source);
    assert.equal(await ensureCursorSdk({ env: {}, prefix, sourceFile, exec, log: quiet }), 'no-source');
  }
});

test('extracts only the SDK from the verified archive, once per release', async t => {
  const { dir, prefix, sourceFile } = await setup(t);
  await mkdir(join(dir, 'home'));
  const calls = [];
  const options = { env: {}, prefix, sourceFile, exec: fakeExec(calls), log: quiet };
  assert.equal(await ensureCursorSdk(options), 'installed');
  assert.deepEqual(calls.map(([cmd]) => cmd), ['curl', 'tar']);
  assert.ok(calls[0][1].includes(url));
  const tarArgs = calls[1][1];
  assert.deepEqual(tarArgs.slice(-3), [`${root}/node_modules/@cursor`, `${root}/node_modules/@statsig`, `${root}/node_modules/zod`]);
  assert.ok(tarArgs.includes('--strip-components=1'));
  await access(join(prefix, 'node_modules/@cursor/sdk/package.json'));
  assert.equal((await readFile(join(prefix, '.source-sha256'), 'utf8')).trim(), sha256);
  assert.deepEqual((await readdir(join(dir, 'home'))), ['.cursor-sdk']); // staging cleaned up, archive gone
  await assert.rejects(access(join(prefix, 't3.tar.gz')));
  assert.equal(await ensureCursorSdk(options), 'present');
  assert.equal(calls.length, 2);

  // A T3 Code update changes the archive checksum: the SDK is replaced.
  const updated = Buffer.from('next release');
  const next = { version: '1.6.0', url: url.replaceAll('0.1.14', '0.1.15'), sha256: createHash('sha256').update(updated).digest('hex'), root: 't3-0.1.15-linux-x64' };
  await writeFile(sourceFile, JSON.stringify(next));
  assert.equal(await ensureCursorSdk({ ...options, exec: fakeExec(calls, updated) }), 'installed');
  assert.equal((await readFile(join(prefix, '.source-sha256'), 'utf8')).trim(), next.sha256);
});

test('a checksum mismatch keeps nothing and is non-fatal', async t => {
  const { dir, prefix, sourceFile } = await setup(t);
  await mkdir(join(dir, 'home'));
  const calls = [];
  assert.equal(await ensureCursorSdk({ env: {}, prefix, sourceFile, exec: fakeExec(calls, Buffer.from('tampered')), log: quiet }), 'failed');
  assert.deepEqual(calls.map(([cmd]) => cmd), ['curl']);
  assert.deepEqual(await readdir(join(dir, 'home')), []);
});

test('download failure is non-fatal', async t => {
  const { dir, prefix, sourceFile } = await setup(t);
  await mkdir(join(dir, 'home'));
  const exec = async () => { throw new Error('network down'); };
  assert.equal(await ensureCursorSdk({ env: {}, prefix, sourceFile, exec, log: quiet }), 'failed');
  assert.deepEqual(await readdir(join(dir, 'home')), []);
});

test('pre-aborted signal skips the download', async t => {
  const { prefix, sourceFile } = await setup(t);
  const controller = new AbortController();
  controller.abort();
  const exec = async () => assert.fail('must not download when aborted');
  assert.equal(await ensureCursorSdk({ env: {}, prefix, sourceFile, exec, log: quiet, signal: controller.signal }), 'aborted');
});
