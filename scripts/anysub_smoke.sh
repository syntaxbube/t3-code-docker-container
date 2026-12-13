#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 syntaxbube
# End-to-end test of an Anysub web and worker image pair, run the way the Umbrel package runs
# them: as uid 1000 on bind mounts, with the worker command from t3code-anysub. It creates the
# owner account with the setup code from the log, makes an API token, uploads a spoken clip,
# transcribes it with the Tiny model and checks the subtitles.
#
#   scripts/anysub_smoke.sh WEB_IMAGE WORKER_IMAGE
#
# Needs docker, curl, python3 and espeak-ng.
set -euo pipefail

WEB_IMAGE=$1
WORKER_IMAGE=$2
NAME=anysub-smoke
WORK=$(mktemp -d)
PORT=18865
U="http://127.0.0.1:$PORT"
HOST_HEADERS=(-H "Host: umbrel.local:8865" -H "Origin: http://umbrel.local:8865" -H "x-sveltekit-action: true")

cleanup() {
  status=$?
  if [ "$status" != 0 ]; then
    echo "--- web log"; docker logs "$NAME-web" 2>&1 | tail -40 || true
    echo "--- worker log"; docker logs "$NAME-worker" 2>&1 | tail -60 || true
  fi
  docker rm -f "$NAME-web" "$NAME-worker" >/dev/null 2>&1 || true
  docker network rm "$NAME" >/dev/null 2>&1 || true
  sudo rm -rf "$WORK" >/dev/null 2>&1 || rm -rf "$WORK" >/dev/null 2>&1 || true
  exit "$status"
}
trap cleanup EXIT

json() { python3 -c "import json, sys; print(json.load(sys.stdin)$1)"; }

mkdir -p "$WORK/database" "$WORK/media" "$WORK/models"
chmod 777 "$WORK/database" "$WORK/media" "$WORK/models"  # also writable where uid 1000 is remapped
sudo chown -R 1000:1000 "$WORK/database" "$WORK/media" "$WORK/models"
docker network create "$NAME" >/dev/null

# The redistributed images must carry upstream's AGPL text (scripts/anysub_patch.sh adds it).
for img in "$WEB_IMAGE" "$WORKER_IMAGE"; do
  docker run --rm --entrypoint cat "$img" /usr/share/licenses/anysub/LICENSE \
    | grep -q "GNU AFFERO GENERAL PUBLIC LICENSE" || { echo "AGPL text missing in $img"; exit 1; }
done
echo "AGPL license text in both images: ok"

docker run -d --name "$NAME-web" --network "$NAME" --network-alias t3code-anysub_web_1 \
  --user 1000:1000 -p "127.0.0.1:$PORT:3000" \
  -e HOME=/tmp -e DATA_ROOT=/data -e ANYSUB_DATABASE_FILE=/database/anysub.db -e BODY_SIZE_LIMIT=64M \
  -v "$WORK/database:/database:z" -v "$WORK/media:/data:z" "$WEB_IMAGE" >/dev/null

for _ in $(seq 60); do
  code=$(docker logs "$NAME-web" 2>&1 | grep -oE '[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}' | tail -1 || true)
  [ -n "$code" ] && curl -fs -o /dev/null "$U/setup" && break
  sleep 2
done
test -n "$code" || { echo "No setup code in the web log"; exit 1; }

docker run -d --name "$NAME-worker" --network "$NAME" --user 1000:1000 \
  -e HOME=/models -e ANYSUB_APP_URL=http://t3code-anysub_web_1:3000 -e ANYSUB_WORKER_NAME=smoke \
  -e ANYSUB_DATA_ROOT=/data -e ANYSUB_MODEL_ROOT=/models \
  -v "$WORK/media:/data:ro,z" -v "$WORK/models:/models:z" "$WORKER_IMAGE" \
  python -c 'import logging; logging.getLogger("httpx").setLevel(logging.WARNING); from anysub_worker.cli import main; main()' >/dev/null

jar="$WORK/cookies"
setup=$(curl -fs "${HOST_HEADERS[@]}" -c "$jar" -b "$jar" --form-string name=Smoke --form-string email=smoke@example.com \
  --form-string password=correct-horse-battery --form-string "setupCode=$code" "$U/setup")
[[ "$setup" == *'"location":"/"'* ]] || { echo "Setup failed: $setup"; exit 1; }
login=$(curl -fs "${HOST_HEADERS[@]}" -c "$jar" -b "$jar" --form-string email=smoke@example.com \
  --form-string password=correct-horse-battery "$U/login")
[[ "$login" == *'"location":"/"'* ]] || { echo "Sign-in failed: $login"; exit 1; }
token=$(curl -fs "${HOST_HEADERS[@]}" -c "$jar" -b "$jar" --form-string currentPassword=correct-horse-battery \
  --form-string name=smoke --form-string scope=write --form-string lifetime=30 "$U/account?/createApiToken" \
  | grep -oE 'anysub_pat_[A-Za-z0-9_-]+')
echo "Owner account, sign-in and API token: ok"

auth="Authorization: Bearer $token"
api="$U/api/v1"
espeak-ng -w "$WORK/clip.wav" "Hello from the Umbrel. This is a short test of the subtitle maker."
project=$(curl -fs -H "$auth" -H 'Content-Type: audio/wav' --data-binary @"$WORK/clip.wav" \
  "$api/projects?filename=clip.wav" | json '["id"]')

# The media is prepared before it can be transcribed; retry until the run is accepted.
for _ in $(seq 30); do
  run=$(curl -s -H "$auth" -H 'Content-Type: application/json' -d '{"model":"whisperx:tiny","language":"en"}' \
    "$api/projects/$project/transcriptions" | json '.get("id", "")' || true)
  [ -n "$run" ] && break
  sleep 5
done
test -n "$run" || { echo "Transcription was not accepted"; exit 1; }

for _ in $(seq 120); do
  result=$(curl -fs -H "$auth" "$api/projects/$project/transcriptions/$run")
  status=$(echo "$result" | json '["status"]')
  case "$status" in completed|failed|cancelled) break ;; esac
  sleep 5
done
echo "Transcription: $status"
test "$status" = completed || { echo "$result"; exit 1; }

track=$(echo "$result" | json '["trackId"]')
srt=$(curl -fs -H "$auth" "$api/projects/$project/tracks/$track/export/srt")
echo "$srt"
[[ "${srt,,}" == *subtitle* ]] || { echo "The subtitles miss the spoken words"; exit 1; }
echo "Anysub smoke test passed"
