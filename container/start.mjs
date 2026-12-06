import { spawn, execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { mkdir } from 'node:fs/promises';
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
const shutdown = new AbortController();

function startBackend() {
  backend = spawn('t3', ['serve', '--host', '127.0.0.1', '--port', '3773'], { stdio: ['ignore', 'inherit', 'inherit'] });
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

const exec = promisify(execFile);
const gateway = createGateway({
  password,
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
void ensureClaudeCode({ signal: shutdown.signal });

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
if (await waitForT3({ signal: shutdown.signal }) !== 'aborted') {
  installing = false;
  if (!stopping) startBackend();
}
