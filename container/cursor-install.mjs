import { execFile } from 'node:child_process';
import { createHash } from 'node:crypto';
import { createReadStream } from 'node:fs';
import { mkdtemp, readFile, rename, rm, writeFile } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import { promisify } from 'node:util';

const run = promisify(execFile);
// @cursor/sdk and the packages it requires. Node resolves them from the SDK's real path,
// which is in the user's storage, so they are extracted next to it.
const PACKAGES = ['@cursor', '@statsig', 'zod'];
const SOURCE_PATTERN = /^https:\/\/github\.com\/pingdotgg\/t3code\/releases\/download\/v[\d.]+\/t3-[\d.]+-linux-(x64|arm64)\.tar\.gz$/;

async function sha256(path) {
  const hash = createHash('sha256');
  for await (const chunk of createReadStream(path)) hash.update(chunk);
  return hash.digest('hex');
}

// The T3 Code release archive ships Cursor's SDK (@cursor/sdk, with T3 Code's patches), which
// is proprietary ("© Anysphere Inc. All rights reserved") and comes with no permission for this
// project to redistribute it. The image build removes it and leaves /opt/t3/node_modules/@cursor
// as a link into the user's persistent storage. On first start, and after each T3 Code update,
// the container downloads the same official, checksum-verified release archive from T3 Code's
// GitHub releases and extracts only the SDK there, so each user obtains it from its upstream
// distributor, as with any T3 Code install, under Cursor's terms. T3 Code loads the SDK only
// when the Cursor provider is used, so it starts and runs without it meanwhile.
export async function ensureCursorSdk({
  env = process.env,
  prefix = '/home/node/.cursor-sdk',
  sourceFile = '/opt/t3/cursor-sdk.json',
  exec = run,
  log = console,
  signal,
} = {}) {
  if (env.T3_INSTALL_CURSOR_SDK === '0') return 'disabled';
  let source;
  try {
    source = JSON.parse(await readFile(sourceFile, 'utf8'));
  } catch {
    return 'no-source'; // This T3 Code release does not include the Cursor SDK.
  }
  const { url, sha256: expected, root, version } = source;
  if (!SOURCE_PATTERN.test(url || '') || !/^[a-f0-9]{64}$/.test(expected || '') || !/^[\w.-]+$/.test(root || '')) {
    log.error(`Ignoring ${sourceFile}: unexpected contents.`);
    return 'no-source';
  }
  const marker = join(prefix, '.source-sha256');
  try {
    if ((await readFile(marker, 'utf8')).trim() === expected) {
      await readFile(join(prefix, 'node_modules/@cursor/sdk/package.json'));
      return 'present';
    }
  } catch {}
  if (signal?.aborted) return 'aborted';
  log.log(`Downloading the Cursor SDK ${version} from the T3 Code release into ${prefix} (first start; subject to Cursor's terms)...`);
  let staging;
  try {
    staging = await mkdtemp(join(dirname(prefix), '.cursor-sdk-download-'));
    const archive = join(staging, 't3.tar.gz');
    const options = { timeout: 1800000, maxBuffer: 4 * 1024 * 1024, ...(signal ? { signal } : {}) };
    await exec('curl', ['-fsSL', '--retry', '3', '--connect-timeout', '30', '-o', archive, url], options);
    const actual = await sha256(archive);
    if (actual !== expected) throw new Error(`checksum mismatch: ${actual} !== ${expected}`);
    await exec('tar', ['-xzf', archive, '-C', staging, '--strip-components=1', ...PACKAGES.map(name => `${root}/node_modules/${name}`)], options);
    await rm(archive);
    await rm(prefix, { recursive: true, force: true });
    await rename(staging, prefix);
    staging = undefined;
    await writeFile(marker, `${expected}\n`);
    log.log(`Cursor SDK ${version} installed in ${prefix}.`);
    return 'installed';
  } catch (error) {
    if (signal?.aborted) return 'aborted';
    // Never block T3 Code from starting; only the Cursor provider needs the SDK.
    log.error(`Cursor SDK download failed (${error.message.split('\n')[0]}). Restart the app to retry.`);
    return 'failed';
  } finally {
    if (staging) await rm(staging, { recursive: true, force: true }).catch(() => {});
  }
}
