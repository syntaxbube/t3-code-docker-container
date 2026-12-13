// SPDX-License-Identifier: MIT
// Copyright (c) 2026 syntaxbube
import http from 'node:http';
import { createFailureLimiter, createPasswordVerifier, isSameOrigin, PayloadTooLargeError, readBody } from './http-utils.mjs';
import { PAGE_CSP } from './page.mjs';
import { renderSetupPage } from './setup-page.mjs';

const SETUP_HEADERS = {
  'content-type': 'text/html; charset=utf-8',
  'cache-control': 'no-store',
  'content-security-policy': `${PAGE_CSP}; frame-ancestors 'self'`,
  'referrer-policy': 'same-origin',
};
const SETUP_ERRORS = new Set(['password', 'wait', 'starting']);

const HOP_BY_HOP = new Set([
  'connection',
  'keep-alive',
  'proxy-authenticate',
  'proxy-authorization',
  'te',
  'trailers',
  'transfer-encoding',
  'upgrade',
]);

function forwardHeaders(headers) {
  const connection = typeof headers.connection === 'string'
    ? new Set(headers.connection.split(',').map(name => name.trim().toLowerCase()).filter(Boolean))
    : null;
  const out = {};
  for (const [key, value] of Object.entries(headers)) {
    const lower = key.toLowerCase();
    if (HOP_BY_HOP.has(lower) || connection?.has(lower)) continue;
    out[key] = value;
  }
  return out;
}

// Asks T3 whether the browser's own session cookie is valid. T3 sets that cookie with Path=/,
// so it reaches /umbrel too. Any failure counts as not paired, which only shows the pairing form.
function checkPaired({ cookie, target, timeoutMs = 1500 }) {
  if (!cookie) return Promise.resolve(false);
  return new Promise(resolve => {
    const req = http.get({ ...target, path: '/api/auth/session', headers: { cookie, accept: 'application/json' }, timeout: timeoutMs }, res => {
      let body = '';
      res.setEncoding('utf8');
      res.on('data', chunk => { if (body.length < 65536) body += chunk; });
      res.on('end', () => {
        try { resolve(res.statusCode === 200 && JSON.parse(body).authenticated === true); } catch { resolve(false); }
      });
      res.on('error', () => resolve(false));
    });
    req.on('timeout', () => req.destroy());
    req.on('error', () => resolve(false));
  });
}

const redirect = (res, location) => {
  res.writeHead(303, { location });
  res.end();
};

export function createGateway({
  password,
  upstreamPort = 3773,
  mint,
  connectHandler,
  status = () => ({ phase: 'running' }),
  startingMessage = () => 'T3 Code is starting. Please retry shortly.',
}) {
  const verifyPassword = createPasswordVerifier(password);
  const failures = createFailureLimiter();
  let lastMint = 0;
  const agent = new http.Agent({ keepAlive: true, maxSockets: 64 });
  const target = { hostname: '127.0.0.1', port: upstreamPort };

  const server = http.createServer(async (req, res) => {
    const pathname = (req.url || '/').split('?', 1)[0];
    if (pathname === '/umbrel/connect' && connectHandler) return connectHandler(req, res);
    if (pathname === '/umbrel' || pathname === '/umbrel/') {
      if (req.method !== 'GET' && req.method !== 'HEAD') {
        res.writeHead(405, { allow: 'GET, HEAD' });
        return res.end();
      }
      const state = { ...status() };
      const error = new URLSearchParams((req.url || '').split('?')[1] ?? '').get('error');
      state.error = SETUP_ERRORS.has(error) ? error : null;
      state.triesLeft = failures.remaining();
      state.waitSeconds = failures.retryAfterSeconds();
      state.paired = state.phase === 'running' && await checkPaired({ cookie: req.headers.cookie, target });
      const html = Buffer.from(renderSetupPage(state));
      res.writeHead(200, { ...SETUP_HEADERS, 'content-length': String(html.byteLength) });
      return res.end(req.method === 'HEAD' ? undefined : html);
    }
    if (pathname === '/umbrel/pair') {
      res.setHeader('cache-control', 'no-store');
      // Check host only: Umbrel may terminate HTTPS before forwarding HTTP.
      if (req.method !== 'POST' || !isSameOrigin(req)) {
        res.writeHead(403);
        return res.end('Forbidden');
      }
      // Wrong passwords and throttling go back to the setup page, which explains them.
      if (failures.isBlocked()) return redirect(res, '/umbrel?error=wait');
      try {
        const body = await readBody(req, 4096);
        if (failures.isBlocked()) return redirect(res, '/umbrel?error=wait');
        const supplied = new URLSearchParams(body).get('password') ?? '';
        if (!verifyPassword(supplied)) {
          failures.recordFailure();
          return redirect(res, '/umbrel?error=password');
        }
        failures.reset();
        const now = Date.now();
        if (now - lastMint < 1000) return redirect(res, '/umbrel?error=wait');
        lastMint = now;
        const token = await mint();
        res.writeHead(303, { location: `/pair#token=${encodeURIComponent(token)}` });
        return res.end();
      } catch (error) {
        if (error instanceof PayloadTooLargeError) {
          res.writeHead(413, { connection: 'close' });
          return res.end('Request too large');
        }
        return redirect(res, '/umbrel?error=starting');
      }
    }

    const proxy = http.request(
      { ...target, agent, path: req.url, method: req.method, headers: forwardHeaders(req.headers) },
      upstream => {
        res.writeHead(upstream.statusCode, upstream.headers);
        upstream.on('aborted', () => res.destroy());
        upstream.on('error', () => res.destroy());
        upstream.on('close', () => {
          if (!upstream.complete && !res.writableEnded) res.destroy();
        });
        upstream.pipe(res);
      },
    );
    proxy.on('error', () => {
      if (!res.headersSent) {
        // A browser opening T3 Code while it is down sees the setup page, which shows progress.
        // Other clients (health checks, API calls) keep getting a 502.
        if (req.method === 'GET' && /\btext\/html\b/.test(req.headers.accept || '')) {
          res.setHeader('cache-control', 'no-store');
          return redirect(res, '/umbrel');
        }
        res.writeHead(502, { 'content-type': 'text/plain; charset=utf-8' });
        res.end(startingMessage());
      } else {
        res.destroy();
      }
    });
    res.on('close', () => {
      if (!res.writableEnded) proxy.destroy();
    });
    req.pipe(proxy);
  });

  server.on('upgrade', (req, socket, head) => {
    const proxy = http.request({ ...target, agent: false, path: req.url, method: req.method, headers: req.headers });
    const abortProxy = () => proxy.destroy();
    socket.on('error', abortProxy);
    socket.on('close', abortProxy);

    proxy.on('upgrade', (response, upstream, upstreamHead) => {
      socket.off('error', abortProxy);
      socket.off('close', abortProxy);
      let raw = `HTTP/1.1 ${response.statusCode} ${response.statusMessage}\r\n`;
      for (let i = 0; i < response.rawHeaders.length; i += 2) {
        raw += `${response.rawHeaders[i]}: ${response.rawHeaders[i + 1]}\r\n`;
      }
      raw += '\r\n';
      socket.write(raw);
      if (upstreamHead.length) socket.write(upstreamHead);
      if (head.length) upstream.write(head);
      upstream.on('error', () => socket.destroy());
      socket.on('error', () => upstream.destroy());
      socket.on('close', () => upstream.destroy());
      socket.on('end', () => upstream.destroy());
      upstream.on('close', () => socket.destroy());
      upstream.on('end', () => socket.destroy());
      socket.pipe(upstream).pipe(socket);
    });

    proxy.on('response', response => {
      socket.off('error', abortProxy);
      socket.off('close', abortProxy);
      socket.end(`HTTP/1.1 ${response.statusCode} ${response.statusMessage}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n`);
      response.resume();
    });
    proxy.on('error', () => socket.destroy());
    proxy.end();
  });

  server.on('close', () => agent.destroy());
  return server;
}
