// SPDX-License-Identifier: MIT
// Copyright (c) 2026 syntaxbube
import { createHash, timingSafeEqual } from 'node:crypto';

export const sha256 = value => createHash('sha256').update(value).digest();

export function createPasswordVerifier(password) {
  if (!password) throw new Error('APP_PASSWORD must be set');
  const expected = sha256(password);
  return candidate => typeof candidate === 'string' && candidate.length > 0 && timingSafeEqual(sha256(candidate), expected);
}

export function createFailureLimiter({ maxFailures = 5, windowMs = 60_000 } = {}) {
  let count = 0;
  let windowStart = 0;
  const maybeReset = now => {
    if (count > 0 && now - windowStart >= windowMs) count = 0;
  };
  return {
    remaining() {
      maybeReset(Date.now());
      return Math.max(0, maxFailures - count);
    },
    retryAfterSeconds() {
      const now = Date.now();
      maybeReset(now);
      return count >= maxFailures ? Math.max(1, Math.ceil((windowStart + windowMs - now) / 1000)) : 0;
    },
    isBlocked() {
      maybeReset(Date.now());
      return count >= maxFailures;
    },
    recordFailure() {
      const now = Date.now();
      maybeReset(now);
      if (count === 0) windowStart = now;
      count++;
    },
    reset() {
      count = 0;
      windowStart = 0;
    },
  };
}

export const escapeHtml = text => String(text).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

export function parseCookies(header) {
  const cookies = new Map();
  for (const part of String(header || '').split(';')) {
    const eq = part.indexOf('=');
    if (eq > 0) cookies.set(part.slice(0, eq).trim(), part.slice(eq + 1).trim());
  }
  return cookies;
}

export function isSameOrigin(req) {
  const { origin, host } = req.headers;
  if (!origin || !host) return false;
  try {
    return new URL(origin).host === host.toLowerCase();
  } catch {
    return false;
  }
}

export class PayloadTooLargeError extends Error {
  constructor(message = 'Request too large') {
    super(message);
    this.name = 'PayloadTooLargeError';
  }
}

export async function readBody(req, maxBytes) {
  const chunks = [];
  let total = 0;
  for await (const chunk of req) {
    const buf = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk);
    total += buf.length;
    if (total > maxBytes) throw new PayloadTooLargeError();
    chunks.push(buf);
  }
  return Buffer.concat(chunks, total).toString('utf8');
}
