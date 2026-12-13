// SPDX-License-Identifier: MIT
// Copyright (c) 2026 syntaxbube
import { execFile } from 'node:child_process';
import { createHash } from 'node:crypto';
import { createReadStream } from 'node:fs';
import { access, mkdir, mkdtemp, readdir, readFile, readlink, rename, rm, symlink } from 'node:fs/promises';
import { basename, join } from 'node:path';
import { promisify } from 'node:util';

const run = promisify(execFile);
const SOURCE_PATTERN = /^https:\/\/github\.com\/pingdotgg\/t3code\/releases\/download\/v[\d.]+\/t3-[\d.]+-linux-(x64|arm64)\.tar\.gz$/;

async function sha256(path) {
  const hash = createHash('sha256');
  for await (const chunk of createReadStream(path)) hash.update(chunk);
  return hash.digest('hex');
}

// T3 Code itself is not part of the container image. Its release build bundles proprietary
// libraries that this project has no permission to redistribute: Cursor's SDK (@cursor/sdk) and
// Anthropic's Claude Agent SDK, compiled into the t3 executable. On first start, and after each
// T3 Code update, the container downloads the official, checksum-verified release archive from
// T3 Code's GitHub releases into the user's persistent storage, so each user obtains T3 Code and
// everything in it from its upstream distributor under the respective terms.
// /usr/local/bin/t3 links to <root>/current/t3.
export async function ensureT3({
  sourceFile = '/usr/local/share/t3-umbrel/t3-release.json',
  root = '/home/node/.t3-app',
  exec = run,
  log = console,
  signal,
  onDownload = () => {},
} = {}) {
  let source;
  try {
    source = JSON.parse(await readFile(sourceFile, 'utf8'));
  } catch (error) {
    throw new Error(`Cannot read ${sourceFile}: ${error.message}`);
  }
  const { url, sha256: expected, version } = source;
  if (!SOURCE_PATTERN.test(url || '') || !/^[a-f0-9]{64}$/.test(expected || '') || !/^[\d.]+$/.test(version || '')) {
    throw new Error(`${sourceFile} has unexpected contents`);
  }
  const name = `${version}-${expected.slice(0, 12)}`;
  const current = join(root, 'current');
  try {
    if ((await readlink(current)) === name) {
      await access(join(root, name, 't3'));
      return 'present';
    }
  } catch {}
  if (signal?.aborted) return 'aborted';
  log.log(`Downloading T3 Code ${version} from its official GitHub release into ${root} (first start or update)...`);
  await mkdir(root, { recursive: true });
  // A container stopped mid-download exits without cleaning up, so clear what it left.
  for (const entry of await readdir(root)) {
    if (entry.startsWith('.download-') || entry.startsWith('.current-')) {
      await rm(join(root, entry), { recursive: true, force: true });
    }
  }
  const staging = await mkdtemp(join(root, '.download-'));
  try {
    const archive = join(staging, 't3.tar.gz');
    // Lets the setup page show progress by checking the archive's size as curl writes it.
    onDownload({ version, archive, total: Number.isSafeInteger(source.size) && source.size > 0 ? source.size : null });
    const options = { timeout: 1800000, maxBuffer: 4 * 1024 * 1024, ...(signal ? { signal } : {}) };
    await exec('curl', ['-fsSL', '--retry', '3', '--connect-timeout', '30', '-o', archive, url], options);
    const actual = await sha256(archive);
    if (actual !== expected) throw new Error(`checksum mismatch: ${actual} !== ${expected}`);
    const tree = join(staging, 'tree');
    await mkdir(tree);
    await exec('tar', ['-xzf', archive, '-C', tree, '--strip-components=1'], options);
    await access(join(tree, 't3'));
    await rm(join(root, name), { recursive: true, force: true });
    await rename(tree, join(root, name));
    // Switch the link atomically, then remove older releases.
    const link = join(root, `.current-${process.pid}`);
    await rm(link, { force: true });
    await symlink(name, link);
    await rename(link, current);
    for (const entry of await readdir(root)) {
      if (entry !== name && entry !== 'current' && entry !== basename(staging)) {
        await rm(join(root, entry), { recursive: true, force: true });
      }
    }
    log.log(`T3 Code ${version} installed in ${join(root, name)}.`);
    return 'installed';
  } catch (error) {
    if (signal?.aborted) return 'aborted';
    throw error;
  } finally {
    await rm(staging, { recursive: true, force: true }).catch(() => {});
  }
}

// Retries until T3 Code is installed or the container stops; T3 Code cannot start without it.
export async function waitForT3({ install = ensureT3, log = console, signal, onDownload, delays = [10000, 30000, 60000, 120000] } = {}) {
  for (let attempt = 0; ; attempt++) {
    try {
      const result = await install({ log, signal, onDownload });
      if (result !== 'aborted') return result;
      return 'aborted';
    } catch (error) {
      if (signal?.aborted) return 'aborted';
      const delay = delays[Math.min(attempt, delays.length - 1)];
      log.error(`T3 Code download failed (${error.message.split('\n')[0]}). Retrying in ${Math.round(delay / 1000)}s.`);
      const stopped = await new Promise(resolve => {
        const timer = setTimeout(() => resolve(false), delay);
        signal?.addEventListener('abort', () => { clearTimeout(timer); resolve(true); }, { once: true });
      });
      if (stopped) return 'aborted';
    }
  }
}
