import { test } from 'node:test';
import assert from 'node:assert/strict';
import { renderSetupPage } from '../container/setup-page.mjs';

const tools = [{ name: 'T3 Code', version: '0.1.15', state: 'ready' }, { name: 'Claude Code', version: '2.1.319', state: 'ready' }];

test('first visit submits the password only to the pairing endpoint and links to real pages', () => {
  const page = renderSetupPage({ phase: 'running', tools, paired: false });
  assert.match(page, /<form method="post" action="\/umbrel\/pair">/);
  assert.match(page, /name="password"/);
  assert.match(page, />Pair </);
  assert.match(page, /href="\/umbrel\/connect"/);
  assert.match(page, /class="text-button" href="\/"/);
  assert.match(page, /Not your Umbrel login\./);
  assert.match(page, /\/home\/node\/projects/);
  assert.match(page, /Unslop methodology/);
  assert.doesNotMatch(page, /<script|http-equiv="refresh"/);
});

test('the status pill and pairing follow the server state', () => {
  const downloading = renderSetupPage({ phase: 'downloading', tools: [{ name: 'T3 Code', version: '0.1.15', state: 'downloading' }], download: { received: 104e6, total: 180e6 } });
  assert.match(downloading, /dot warn[^>]*><\/span>Downloading/);
  assert.match(downloading, /104 MB of 180 MB/);
  assert.match(downloading, /aria-valuenow="58"/);
  assert.match(downloading, /http-equiv="refresh"/);
  assert.match(downloading, /required disabled/);
  assert.match(downloading, /type="submit" disabled/);
  assert.doesNotMatch(downloading, /Already paired/);

  const running = renderSetupPage({ phase: 'running', tools });
  assert.match(running, /dot ok[^>]*><\/span>Running/);
  assert.doesNotMatch(running, / disabled>|required disabled/);
});

test('wrong passwords and throttling are explained on the page', () => {
  const wrong = renderSetupPage({ phase: 'running', tools, error: 'password', triesLeft: 3, waitSeconds: 0 });
  assert.match(wrong, /role="alert">That is not the app password\. 3 tries left/);
  assert.match(wrong, /field invalid/);
  assert.match(wrong, /aria-invalid="true"/);
  const blocked = renderSetupPage({ phase: 'running', tools, error: 'wait', triesLeft: 0, waitSeconds: 42 });
  assert.match(blocked, /Try again in 42 s\./);
  const lastTry = renderSetupPage({ phase: 'running', tools, error: 'password', triesLeft: 1, waitSeconds: 0 });
  assert.match(lastTry, /1 try left/);
});

test('a paired browser is sent on to T3 Code first', () => {
  const page = renderSetupPage({ phase: 'running', tools, paired: true, connect: { label: 'On, reachable', tone: 'ok' } });
  assert.match(page, /Welcome back/);
  assert.match(page, /class="btn block" href="\/">Open T3 Code/);
  assert.match(page, /<details>\s*<summary>Pair again/);
  assert.match(page, /On, reachable/);
  assert.doesNotMatch(page, /Already paired/);
});

test('a failed Claude Code install is visible', () => {
  const page = renderSetupPage({ phase: 'running', tools: [tools[0], { name: 'Claude Code', version: '2.1.319', state: 'failed' }] });
  assert.match(page, /dot err[^>]*><\/span>Install failed, restart the app to retry/);
});
