// SPDX-License-Identifier: MIT
// Copyright (c) 2026 syntaxbube
import { execFile } from 'node:child_process';
import { createHash } from 'node:crypto';
import { access, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { promisify } from 'node:util';

const run = promisify(execFile);
const PACKAGE = '@anthropic-ai/claude-code';

// sha512 integrity (from the npm registry) of @anthropic-ai/claude-code@<version>.tgz for the
// versions this image pins (see T3_CLAUDE_CODE_VERSION in the Dockerfile). Bump together with
// the version there; a version with no entry here keeps the plain npm-spec install.
export const PINNED_INTEGRITY = {
  '2.1.319': 'sha512-XoyAxGXBmNsb9ahz0xLAtyz/I6b1j+4lyLpucyTQIq4FcKUxrMDM2AzA2sHipHoN1DdMJINQQrLZxRZRq7FqBA==',
};

async function defaultDownload(url) {
  const res = await fetch(url, { signal: AbortSignal.timeout(120000) });
  if (!res.ok) throw new Error(`HTTP ${res.status} for ${url}`);
  return Buffer.from(await res.arrayBuffer());
}

// Claude Code is proprietary software and is not redistributed in the container image.
// It is downloaded from the npm registry into the user's own persistent storage so the
// user obtains it directly from Anthropic under their own terms.
export async function ensureClaudeCode({
  env = process.env,
  prefix = '/home/node/.claude-cli',
  exec = run,
  log = console,
  signal,
  integrity,
  download = defaultDownload,
} = {}) {
  if (env.T3_INSTALL_CLAUDE_CODE === '0') return 'disabled';
  const version = env.T3_CLAUDE_CODE_VERSION;
  if (!/^\d+\.\d+\.\d+$/.test(version || '')) return 'no-version';
  try {
    const installed = JSON.parse(await readFile(`${prefix}/node_modules/${PACKAGE}/package.json`, 'utf8'));
    if (installed.version === version) {
      await access(`${prefix}/node_modules/.bin/claude`);
      return 'present';
    }
  } catch {}
  if (signal?.aborted) return 'aborted';
  log.log(`Installing Claude Code ${version} from npm into ${prefix} (first start; subject to Anthropic's terms)...`);
  let cacheDir;
  try {
    cacheDir = await mkdtemp(join(tmpdir(), 'claude-npm-cache-'));
    const expected = integrity ?? PINNED_INTEGRITY[version];
    let spec = `${PACKAGE}@${version}`;
    if (expected) {
      // Verify the exact pinned tarball before npm sees it, instead of trusting whatever
      // the registry resolves for the version spec today.
      const tarball = join(cacheDir, 'claude-code.tgz');
      const bytes = await download(`https://registry.npmjs.org/@anthropic-ai/claude-code/-/claude-code-${version}.tgz`);
      const actual = `sha512-${createHash('sha512').update(bytes).digest('base64')}`;
      if (actual !== expected) throw new Error(`Claude Code tarball integrity mismatch for ${version}: ${actual} !== ${expected}`);
      await writeFile(tarball, bytes);
      spec = tarball;
    }
    await exec(
      'npm',
      ['install', '--prefix', prefix, '--no-audit', '--no-fund', '--no-package-lock', '--cache', cacheDir, '--loglevel=error', spec],
      {
        timeout: 300000,
        maxBuffer: 4 * 1024 * 1024,
        ...(signal ? { signal } : {}),
      },
    );
    log.log(`Claude Code ${version} installed in ${prefix}.`);
    return 'installed';
  } catch (error) {
    if (signal?.aborted) return 'aborted';
    // Never block T3 Code from starting; Codex and the rest of the app keep working.
    log.error(`Claude Code install failed (${error.message.split('\n')[0]}). Retry by restarting, or run: npm install --prefix ${prefix} ${PACKAGE}@${version}`);
    return 'failed';
  } finally {
    if (cacheDir) await rm(cacheDir, { recursive: true, force: true }).catch(() => {});
  }
}
