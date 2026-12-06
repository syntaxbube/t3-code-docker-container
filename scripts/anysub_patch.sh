#!/usr/bin/env bash
# The one change this project makes to Anysub's source for the ARM64 images: the worker leaves
# out torchcodec, which has no Linux ARM64 wheel at the locked version. pyannote-audio requires
# torchcodec, but WhisperX itself already leaves it out on Linux ARM64, and only gives pyannote
# decoded audio, never a file to decode. Without it pyannote logs a warning and transcription
# works the same. Used by the image build and by the published corresponding source.
set -euo pipefail
upstream=${1:?Supply the Anysub source directory}
dockerfile="$upstream/workers/inference/Dockerfile"
sed -i 's/uv sync --locked --no-dev /uv sync --locked --no-dev --no-install-package torchcodec /' "$dockerfile"
test "$(grep -c -- '--no-install-package torchcodec' "$dockerfile")" = 2
