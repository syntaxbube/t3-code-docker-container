import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { access, mkdtemp, mkdir, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { ensureClaudeCode } from '../container/claude-install.mjs';

const quiet = { log() {}, error() {} };

test('does nothing when disabled or no valid version is pinned', async () => {
  const exec = async () => assert.fail('must not run npm');
  assert.equal(await ensureClaudeCode({ env: { T3_INSTALL_CLAUDE_CODE: '0', T3_CLAUDE_CODE_VERSION: '1.2.3' }, exec, log: quiet }), 'disabled');
  assert.equal(await ensureClaudeCode({ env: {}, exec, log: quiet }), 'no-version');
  assert.equal(await ensureClaudeCode({ env: { T3_CLAUDE_CODE_VERSION: '1.2.3; rm -rf /' }, exec, log: quiet }), 'no-version');
});

test('installs the pinned version into the persistent prefix once with isolated cache', async t => {
  const prefix = await mkdtemp(join(tmpdir(), 'claude-'));
  t.after(() => rm(prefix, { recursive: true, force: true }));
  const calls = [];
  const exec = async (cmd, args) => {
    calls.push([cmd, args]);
    const dir = join(prefix, 'node_modules/@anthropic-ai/claude-code');
    const binDir = join(prefix, 'node_modules/.bin');
    await mkdir(dir, { recursive: true });
    await mkdir(binDir, { recursive: true });
    await writeFile(join(dir, 'package.json'), JSON.stringify({ version: '1.2.3' }));
    await writeFile(join(binDir, 'claude'), '');
  };
  const env = { T3_CLAUDE_CODE_VERSION: '1.2.3' };
  const tarball = Buffer.from('fake claude-code tarball');
  const integrity = `sha512-${createHash('sha512').update(tarball).digest('base64')}`;
  const downloads = [];
  const download = async url => { downloads.push(url); return tarball; };
  assert.equal(await ensureClaudeCode({ env, prefix, exec, log: quiet, integrity, download }), 'installed');
  assert.equal(calls[0][0], 'npm');
  assert.deepEqual(downloads, ['https://registry.npmjs.org/@anthropic-ai/claude-code/-/claude-code-1.2.3.tgz']);
  assert.ok(calls[0][1].at(-1).endsWith('claude-code.tgz'));
  assert.ok(calls[0][1].includes(prefix));
  assert.ok(calls[0][1].includes('--no-package-lock'));
  const cacheIndex = calls[0][1].indexOf('--cache');
  assert.notEqual(cacheIndex, -1);
  const cacheDir = calls[0][1][cacheIndex + 1];
  await assert.rejects(access(cacheDir));
  assert.equal(await ensureClaudeCode({ env, prefix, exec, log: quiet }), 'present');
  assert.equal(calls.length, 1);
});

test('missing binary triggers reinstall even when package.json version matches', async t => {
  const prefix = await mkdtemp(join(tmpdir(), 'claude-'));
  t.after(() => rm(prefix, { recursive: true, force: true }));
  const pkgDir = join(prefix, 'node_modules/@anthropic-ai/claude-code');
  await mkdir(pkgDir, { recursive: true });
  await writeFile(join(pkgDir, 'package.json'), JSON.stringify({ version: '1.2.3' }));
  let installed = 0;
  const exec = async () => {
    installed++;
    await mkdir(join(prefix, 'node_modules/.bin'), { recursive: true });
    await writeFile(join(prefix, 'node_modules/.bin/claude'), '');
  };
  assert.equal(await ensureClaudeCode({ env: { T3_CLAUDE_CODE_VERSION: '1.2.3' }, prefix, exec, log: quiet }), 'installed');
  assert.equal(installed, 1);
  assert.equal(await ensureClaudeCode({ env: { T3_CLAUDE_CODE_VERSION: '1.2.3' }, prefix, exec, log: quiet }), 'present');
  assert.equal(installed, 1);
});

test('pre-aborted signal skips install cleanly', async t => {
  const prefix = await mkdtemp(join(tmpdir(), 'claude-'));
  t.after(() => rm(prefix, { recursive: true, force: true }));
  const controller = new AbortController();
  controller.abort();
  const exec = async () => assert.fail('must not run npm when aborted');
  assert.equal(
    await ensureClaudeCode({ env: { T3_CLAUDE_CODE_VERSION: '1.2.3' }, prefix, exec, log: quiet, signal: controller.signal }),
    'aborted',
  );
});

test('integrity mismatch installs nothing and is non-fatal', async t => {
  const prefix = await mkdtemp(join(tmpdir(), 'claude-'));
  t.after(() => rm(prefix, { recursive: true, force: true }));
  const exec = async () => assert.fail('must not run npm on integrity mismatch');
  const download = async () => Buffer.from('tampered tarball');
  const integrity = `sha512-${createHash('sha512').update(Buffer.from('genuine')).digest('base64')}`;
  assert.equal(
    await ensureClaudeCode({ env: { T3_CLAUDE_CODE_VERSION: '1.2.3' }, prefix, exec, log: quiet, integrity, download }),
    'failed',
  );
});

test('install failure is non-fatal', async t => {
  const prefix = await mkdtemp(join(tmpdir(), 'claude-'));
  t.after(() => rm(prefix, { recursive: true, force: true }));
  const exec = async () => { throw new Error('network down'); };
  assert.equal(await ensureClaudeCode({ env: { T3_CLAUDE_CODE_VERSION: '1.2.3' }, prefix, exec, log: quiet }), 'failed');
});

test('mkdtemp failure is non-fatal and returns failed', async t => {
  const dir = await mkdtemp(join(tmpdir(), 'claude-badtmp-'));
  const badTmp = join(dir, 'not-a-dir');
  await writeFile(badTmp, '');
  const previousTmpdir = process.env.TMPDIR;
  process.env.TMPDIR = badTmp;
  t.after(async () => {
    if (previousTmpdir === undefined) delete process.env.TMPDIR;
    else process.env.TMPDIR = previousTmpdir;
    await rm(dir, { recursive: true, force: true });
  });
  const exec = async () => assert.fail('must not run npm when mkdtemp fails');
  assert.equal(await ensureClaudeCode({ env: { T3_CLAUDE_CODE_VERSION: '1.2.3' }, prefix: join(dir, 'prefix'), exec, log: quiet }), 'failed');
});
