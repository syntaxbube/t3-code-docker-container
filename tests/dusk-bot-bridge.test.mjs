import assert from 'node:assert/strict';
import { spawn, spawnSync } from 'node:child_process';
import fs from 'node:fs';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const COMPOSE_PATH = path.join(ROOT, 't3code-dusk-bot', 'docker-compose.yml');

/** Extract an inline YAML block scalar from a command list and apply Compose's $$ -> $ unescaping. */
function extractInlineScript(composeText, serviceName) {
  const lines = composeText.split('\n');
  const svcStart = lines.findIndex((line) => line === `  ${serviceName}:`);
  assert.ok(svcStart >= 0, `service ${serviceName} not found`);
  let svcEnd = lines.length;
  for (let i = svcStart + 1; i < lines.length; i++) {
    if (/^  [a-zA-Z0-9_-]+:$/.test(lines[i])) {
      svcEnd = i;
      break;
    }
  }
  const blockIdx = lines.slice(svcStart, svcEnd).findIndex((line) => /^\s+-\s+\|\s*$/.test(line));
  assert.ok(blockIdx >= 0, `inline block script not found in ${serviceName}`);
  const start = svcStart + blockIdx + 1;
  const indent = lines[start].match(/^(\s+)/)?.[1].length ?? 0;
  const scriptLines = [];
  for (let i = start; i < svcEnd; i++) {
    const line = lines[i];
    if (line.trim() === '') {
      scriptLines.push('');
      continue;
    }
    const lineIndent = line.match(/^(\s*)/)[1].length;
    if (lineIndent < indent) break;
    scriptLines.push(line.slice(indent));
  }
  const raw = scriptLines.join('\n');
  // Every $ inside an inline script must be escaped as $$ for Docker Compose.
  assert.equal(raw.replaceAll('$$', '').includes('$'), false, `unescaped $ in ${serviceName} script`);
  return raw.replaceAll('$$', '$');
}

function waitForFile(filePath, timeoutMs = 5000) {
  const deadline = Date.now() + timeoutMs;
  return new Promise((resolve, reject) => {
    const poll = () => {
      if (fs.existsSync(filePath)) return resolve();
      if (Date.now() > deadline) return reject(new Error(`timed out waiting for ${filePath}`));
      setTimeout(poll, 25);
    };
    poll();
  });
}

test('dusk-bot Compose inline scripts have valid syntax and Compose escaping', () => {
  const composeText = fs.readFileSync(COMPOSE_PATH, 'utf8');
  for (const svc of ['docker_bridge', 'pairing']) {
    const script = extractInlineScript(composeText, svc);
    const check = spawnSync(process.execPath, ['--input-type=module', '--check'], {
      input: script,
      encoding: 'utf8',
    });
    assert.equal(check.status, 0, `${svc} JS syntax error: ${check.stderr}`);
  }
  const shutdownScript = extractInlineScript(composeText, 'shutdown');
  const shCheck = spawnSync('sh', ['-n'], { input: shutdownScript, encoding: 'utf8' });
  assert.equal(shCheck.status, 0, `shutdown sh syntax error: ${shCheck.stderr}`);
});

test('docker_bridge proxies Docker socket, validates viewer targets, and hooks ESM createConnection', async () => {
  const composeText = fs.readFileSync(COMPOSE_PATH, 'utf8');
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'dusk-bridge-test-'));
  const bridgeDir = path.join(tmpDir, 'bridge');
  const fakeDockerSock = path.join(tmpDir, 'host-docker.sock');

  // Mock host Docker daemon socket that echoes bytes with a prefix.
  // Like the daemon on `docker exec`: answers the request, then sends more output after the client's FIN.
  const mockDocker = net.createServer({ allowHalfOpen: true }, (sock) => {
    sock.on('error', () => {});
    sock.on('data', (chunk) => sock.write(Buffer.concat([Buffer.from('DOCKER:'), chunk])));
    sock.on('end', () => setTimeout(() => sock.end('+AFTER-FIN'), 20));
  });
  await new Promise((resolve) => mockDocker.listen(fakeDockerSock, resolve));

  // Mock viewer TCP server on loopback (simulates a bot desktop noVNC port).
  const mockViewer = net.createServer((sock) => {
    sock.on('data', (chunk) => sock.write(Buffer.concat([Buffer.from('RFB:'), chunk])));
  });
  await new Promise((resolve) => mockViewer.listen(0, '127.0.0.1', resolve));
  const viewerPort = mockViewer.address().port;

  // Adapt the real Compose script to temp paths (and omit chown when non-root).
  const uid = process.getuid();
  const gid = process.getgid();
  const bridgeScript = extractInlineScript(composeText, 'docker_bridge')
    .replaceAll('"/docker-bridge"', JSON.stringify(bridgeDir))
    .replaceAll('"/docker-bridge/viewer.sock"', JSON.stringify(path.join(bridgeDir, 'viewer.sock')))
    .replaceAll('"/var/run/docker.sock"', JSON.stringify(fakeDockerSock))
    .replaceAll(', 1000, 1000)', `, ${uid}, ${gid})`);

  const child = spawn(process.execPath, ['--input-type=module', '-e', bridgeScript], {
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  let stderr = '';
  child.stderr.on('data', (d) => { stderr += String(d); });

  try {
    const dockerSock = path.join(bridgeDir, 'docker.sock');
    const viewerSock = path.join(bridgeDir, 'viewer.sock');
    const hookFile = path.join(bridgeDir, 'viewer-hook.cjs');
    await Promise.all([waitForFile(dockerSock), waitForFile(viewerSock), waitForFile(hookFile)]);

    // 1. Docker socket proxy forwards traffic cleanly.
    const dockerReply = await new Promise((resolve, reject) => {
      const client = net.createConnection(dockerSock);
      client.once('error', reject);
      client.once('data', (d) => { client.destroy(); resolve(d.toString()); });
      client.write('GET /_ping HTTP/1.1\r\n\r\n');
    });
    assert.equal(dockerReply, 'DOCKER:GET /_ping HTTP/1.1\r\n\r\n');

    // 1b. A client that half-closes (as `docker exec` does) still receives the daemon's output.
    const halfClosed = await new Promise((resolve, reject) => {
      let got = '';
      const client = net.createConnection({ path: dockerSock, allowHalfOpen: true });
      client.once('error', reject);
      client.on('data', (d) => { got += d; });
      client.once('close', () => resolve(got));
      client.write('exec');
      client.end();
    });
    assert.equal(halfClosed, 'DOCKER:exec+AFTER-FIN');

    // 2. Viewer socket rejects public IPs, loopback, and non-viewer ports.
    for (const badTarget of ['8.8.8.8:6901', '127.0.0.1:6901', '172.20.0.2:8080', '172.20.0.2:7000']) {
      const closedWithoutData = await new Promise((resolve) => {
        let gotData = false;
        const client = net.createConnection(viewerSock);
        client.on('data', () => { gotData = true; });
        client.on('close', () => resolve(!gotData));
        client.on('error', () => resolve(!gotData));
        client.write(`${badTarget}\n`);
      });
      assert.equal(closedWithoutData, true, `viewer bridge must reject ${badTarget}`);
    }

    // 3. Generated viewer-hook.cjs loads via NODE_OPTIONS=--require, intercepts ESM
    //    createConnection for privateIP:6901, passes non-viewer ports through untouched,
    //    and aligns os.userInfo().homedir with HOME for uid 1000.
    // Replace viewer.sock with an echoing listener to prove the hook sends "IP:PORT\n" + payload.
    child.kill('SIGTERM');
    await new Promise((resolve) => child.once('exit', resolve));
    const echoViewer = net.createServer((sock) => {
      sock.once('data', (d) => {
        sock.write(Buffer.concat([Buffer.from('BRIDGED:'), d]));
      });
    });
    await new Promise((resolve) => echoViewer.listen(viewerSock, resolve));
    try {
      const probe = await new Promise((resolve, reject) => {
        const p = spawn(
          process.execPath,
          [
            '--input-type=module',
            '-e',
            `
            import { createConnection } from "node:net";
            import os from "node:os";
            const direct = await new Promise((resolve, reject) => {
              const s = createConnection({ host: "127.0.0.1", port: ${viewerPort} });
              s.once("error", reject);
              s.once("data", (d) => { s.destroy(); resolve(d.toString()); });
              s.write("hello");
            });
            const bridged = await new Promise((resolve, reject) => {
              const s = createConnection({ host: "172.20.0.2", port: 6901 });
              s.once("error", reject);
              s.once("data", (d) => { s.destroy(); resolve(d.toString()); });
              s.write("RFB 003.008\\n");
            });
            const bridged10 = await new Promise((resolve, reject) => {
              const s = createConnection({ host: "10.0.0.2", port: 6902 });
              s.once("error", reject);
              s.once("data", (d) => { s.destroy(); resolve(d.toString()); });
              s.write("RFB 003.008\\n");
            });
            console.log(JSON.stringify({ direct, bridged, bridged10, homedir: os.userInfo().homedir }));
            `,
          ],
          {
            env: {
              ...process.env,
              HOME: '/data',
              NODE_OPTIONS: `--require=${hookFile}`,
            },
            stdio: ['ignore', 'pipe', 'pipe'],
          },
        );
        let stdout = '';
        let err = '';
        p.stdout.on('data', (d) => { stdout += String(d); });
        p.stderr.on('data', (d) => { err += String(d); });
        p.once('error', reject);
        p.once('exit', (status) => resolve({ status, stdout, stderr: err }));
      });
      assert.equal(probe.status, 0, `hook probe failed: ${probe.stderr}`);
      const parsed = JSON.parse(probe.stdout.trim());
      assert.equal(parsed.direct, 'RFB:hello');
      assert.ok(parsed.bridged.startsWith('BRIDGED:172.20.0.2:6901\n'), `unexpected bridged output: ${parsed.bridged}`);
      assert.ok(parsed.bridged10.startsWith('BRIDGED:10.0.0.2:6902\n'), `unexpected 10/8 bridged output: ${parsed.bridged10}`);
      if (process.getuid() === 1000) {
        assert.equal(parsed.homedir, '/data');
      }
    } finally {
      echoViewer.close();
    }
  } finally {
    if (child.exitCode === null) {
      child.kill('SIGTERM');
      await new Promise((resolve) => child.once('exit', resolve));
    }
    mockDocker.close();
    mockViewer.close();
    fs.rmSync(tmpDir, { recursive: true, force: true });
    assert.equal(stderr, '', `unexpected bridge stderr: ${stderr}`);
  }
});
