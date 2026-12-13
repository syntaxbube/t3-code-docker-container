#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 syntaxbube
set -euo pipefail

image=${1:?Supply an image}
docker_bin=${DOCKER_BIN:-docker}
max_attempts=${PUSH_MAX_ATTEMPTS:-4}
retry_delay=${PUSH_RETRY_DELAY:-5}

if ! [[ "$max_attempts" =~ ^[1-9][0-9]*$ ]]; then
  echo "PUSH_MAX_ATTEMPTS must be a positive integer: $max_attempts" >&2
  exit 2
fi
if ! [[ "$retry_delay" =~ ^[0-9]+$ ]]; then
  echo "PUSH_RETRY_DELAY must be a non-negative integer: $retry_delay" >&2
  exit 2
fi

# Retry only transient registry/network failures (such as GHCR's post-commit
# "unknown blob" 404, which Docker Engine marks as DoNotRetry). Auth, permission,
# and invalid-image errors fail immediately on the first attempt.
transient_pattern='unknown blob|blob unknown|blob upload unknown|BLOB_UNKNOWN|BLOB_UPLOAD_UNKNOWN|received unexpected HTTP status: 5[0-9]{2}|500 Internal Server Error|502 Bad Gateway|503 Service Unavailable|504 Gateway Timeout|429 Too Many Requests|TOOMANYREQUESTS|unexpected EOF|connection reset by peer|i/o timeout|TLS handshake timeout|timeout awaiting response headers'

log=$(mktemp)
trap 'rm -f "$log"' EXIT

attempt=1
while true; do
  status=0
  "$docker_bin" push "$image" 2>&1 | tee "$log" || status=$?
  if [ "$status" -eq 0 ]; then
    exit 0
  fi

  if [ "$attempt" -ge "$max_attempts" ] || ! grep -Eiq "$transient_pattern" "$log"; then
    exit "$status"
  fi

  delay=$((retry_delay * attempt))
  echo "Transient push failure for $image (attempt $attempt/$max_attempts, exit $status); retrying in ${delay}s..." >&2
  if [ "$delay" -gt 0 ]; then
    sleep "$delay"
  fi
  attempt=$((attempt + 1))
done
