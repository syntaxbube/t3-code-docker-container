#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 syntaxbube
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
# Also ship upstream's AGPL license text inside each image (these images are redistributed).
# The COPY lands in each Dockerfile's final stage, which is the `runtime` target built here.
test -f "$upstream/LICENSE"
for target in "$upstream/apps/web/Dockerfile" "$upstream/workers/inference/Dockerfile"; do
  printf '\n# License text shipped in the image (added by the App Store build).\nCOPY LICENSE /usr/share/licenses/anysub/LICENSE\n' >> "$target"
done
