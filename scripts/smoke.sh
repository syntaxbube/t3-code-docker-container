#!/usr/bin/env bash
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
# Verify the released CLI exposes Connect without requiring a user account.
docker exec "$name" t3 connect status --json | jq -e '.relayClient.status == "available"' >/dev/null
# Setup device codes must not be accessible without the separate app password.
test "$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$port/umbrel/connect")" = 401
curl -fsS -u umbrel:smoke-test-password "http://127.0.0.1:$port/umbrel/connect" | grep -q 'Link / sign in'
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
