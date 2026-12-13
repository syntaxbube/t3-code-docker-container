#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 syntaxbube
set -euo pipefail
image=${1:?Supply an image}
name="t3-smoke-${RANDOM}"
volume="${name}-home"
tmpdir=$(mktemp -d)
trap 'rm -rf "$tmpdir"; docker rm -f "$name" >/dev/null 2>&1 || true; docker volume rm "$volume" >/dev/null 2>&1 || true' EXIT

# Combine static binary, proprietary-package exclusion, and license checks in one container run.
docker run --rm "$image" sh -ec '
  for binary in codex cloudflared; do "$binary" --version; done
  if command -v claude >/dev/null 2>&1 || find / \( -path /proc -o -path /sys -o -path /dev \) -prune -o -type d -path "*@anthropic-ai/claude-code" -print -quit 2>/dev/null | grep -q .; then
    echo "Claude Code must not be bundled in the image" >&2
    exit 1
  fi
  # T3 Code (with the Cursor SDK and the Claude Agent SDK it bundles) is downloaded on first start.
  if [ -e /opt/t3 ] || [ -e /usr/local/bin/t3 ] || find / \( -path /proc -o -path /sys -o -path /dev \) -prune -o \( -type d -path "*@cursor/sdk*" -o -type d -path "*claude-agent-sdk*" \) -print -quit 2>/dev/null | grep -q .; then
    echo "T3 Code and the proprietary SDKs it bundles must not be in the image" >&2
    exit 1
  fi
  test "$(readlink /usr/local/bin/t3)" = /home/node/.t3-app/current/t3
  grep -Eq "\"sha256\":\"[0-9a-f]{64}\"" /usr/local/share/t3-umbrel/t3-release.json
  cd /usr/share/licenses/t3-umbrel
  for file in LICENSE THIRD_PARTY_NOTICES.md t3code-MIT.txt codex-Apache-2.0.txt codex-NOTICE.txt cloudflared-Apache-2.0.txt; do
    test -s "$file"
  done
'

docker volume create "$volume" >/dev/null
start() {
  docker run -d --name "$name" --init \
    -e APP_PASSWORD=smoke-test-password \
    -e T3_INSTALL_CLAUDE_CODE=0 \
    -v "$volume:/home/node" -p 127.0.0.1::8080 "$image" >/dev/null
  port=$(docker port "$name" 8080/tcp | cut -d: -f2)
  # The first start downloads T3 Code (about 180 MB) before it can answer.
  for attempt in $(seq 1 1200); do
    if curl -fs "http://127.0.0.1:$port/.well-known/t3/environment" > "$tmpdir/descriptor.json"; then
      jq -e . "$tmpdir/descriptor.json" >/dev/null
      return
    fi
    if [ "$(docker inspect -f '{{.State.Running}}' "$name")" != true ]; then
      break
    fi
    sleep 0.5
  done
  docker logs "$name"
  return 1
}
start

docker exec "$name" t3 --version
docker exec "$name" sh -c 'test -x "$(readlink -f /usr/local/bin/t3)"; test -d /home/node/.t3-app/current/node_modules/@cursor/sdk'
# T3 Code's built-in browser: launch the exact headless Chrome this T3 release downloads on
# first use, so a missing library or a sandbox that cannot start fails here, not for users.
docker exec -i "$name" python3 - <<'EOF'
import io, os, platform, re, subprocess, tempfile, urllib.request, zipfile

with open('/home/node/.t3-app/current/t3', 'rb') as release:
    match = re.search(rb'`(\d+\.\d+\.\d+\.\d+)`,[\w$]+=\{linux64:\{bytes:', release.read())
assert match, "Cannot find T3's pinned browser version in the t3 executable; update scripts/smoke.sh"
version = match[1].decode()
target = {'x86_64': 'linux64', 'aarch64': 'linux-arm64'}[platform.machine()]
url = f'https://storage.googleapis.com/chrome-for-testing-public/{version}/{target}/chrome-headless-shell-{target}.zip'
with tempfile.TemporaryDirectory() as work:
    with urllib.request.urlopen(url, timeout=300) as response:
        zipfile.ZipFile(io.BytesIO(response.read())).extractall(work)
    chrome = f'{work}/chrome-headless-shell-{target}/chrome-headless-shell'
    os.chmod(chrome, 0o755)
    sandbox = ['--no-sandbox'] if os.environ.get('T3CODE_SERVER_BROWSER_SANDBOX') == '0' else []
    subprocess.run([chrome, *sandbox, '--headless', '--disable-gpu', f'--user-data-dir={work}/profile',
                    f'--screenshot={work}/page.png', 'data:text/html,<h1>smoke</h1>'], check=True, timeout=120)
    assert os.path.getsize(f'{work}/page.png') > 0
assert subprocess.check_output(['fc-match', '--format=%{file}', 'sans-serif']), 'No system font'
print(f'Headless Chrome {version} renders a page.')
EOF
# Verify the released CLI exposes Connect without requiring a user account.
docker exec "$name" t3 connect status --json | jq -e '.relayClient.status == "available"' >/dev/null
# Connect setup (device codes, linking) must not be reachable without the app password.
curl -fsS "http://127.0.0.1:$port/umbrel/connect" > "$tmpdir/connect-locked.html"
grep -q 'name="password"' "$tmpdir/connect-locked.html"
test "$(grep -c 'name="action"' "$tmpdir/connect-locked.html")" = 0
curl -fsS -o /dev/null -D "$tmpdir/connect-headers" -H "Origin: http://127.0.0.1:$port" \
  --data 'password=smoke-test-password' "http://127.0.0.1:$port/umbrel/connect"
connect_cookie=$(sed -n 's/^[Ss]et-[Cc]ookie: \(t3_umbrel_connect=[^;]*\).*/\1/p' "$tmpdir/connect-headers")
test -n "$connect_cookie"
# The first visit starts a `t3 connect status` read; the controls appear once it finishes.
for attempt in $(seq 1 60); do
  curl -fsS -H "Cookie: $connect_cookie" "http://127.0.0.1:$port/umbrel/connect" > "$tmpdir/connect.html"
  grep -q 'name="action"' "$tmpdir/connect.html" && break
  sleep 1
done
grep -q 'name="action"' "$tmpdir/connect.html"
curl -fsS "http://127.0.0.1:$port/umbrel" | grep -q 'App password'

# Exercise the real native CLI/database pairing contract through the gateway.
curl -fsS -D "$tmpdir/pair-headers" -o /dev/null \
  -H "Origin: http://127.0.0.1:$port" \
  --data 'password=smoke-test-password' "http://127.0.0.1:$port/umbrel/pair"
grep -qi 'location: /pair#token=' "$tmpdir/pair-headers"
token=$(sed -n 's/^[Ll]ocation: \/pair#token=//p' "$tmpdir/pair-headers" | tr -d '\r')
curl -fsS -c "$tmpdir/cookies" -o /dev/null \
  -H "Origin: http://127.0.0.1:$port" -H 'Content-Type: application/json' \
  --data "$(jq -n --arg credential "$token" '{credential:$credential}')" \
  "http://127.0.0.1:$port/api/auth/browser-session"
curl -fsS -b "$tmpdir/cookies" -H "Origin: http://127.0.0.1:$port" \
  "http://127.0.0.1:$port/api/auth/session" | jq -e '.authenticated == true' >/dev/null
# The setup page recognises the paired browser from T3's own session cookie.
curl -fsS -b "$tmpdir/cookies" "http://127.0.0.1:$port/umbrel" | grep -q 'Welcome back'

docker exec "$name" sh -c 'test "$(id -u)" = 1000; echo persistent > /home/node/projects/smoke.txt; test -d /home/node/.t3'
docker stop --time 25 "$name" >/dev/null
test "$(docker inspect -f '{{.State.ExitCode}}' "$name")" = 0
docker rm "$name" >/dev/null

start
curl -fsS -b "$tmpdir/cookies" -H "Origin: http://127.0.0.1:$port" \
  "http://127.0.0.1:$port/api/auth/session" | jq -e '.authenticated == true' >/dev/null
docker exec "$name" sh -c 'test "$(cat /home/node/projects/smoke.txt)" = persistent'
# No backend host port is published.
test -z "$(docker port "$name" 3773/tcp 2>/dev/null || true)"
