# Development and releases

This document describes how the independently maintained [T3 Code for Umbrel](../README.md) package is built, tested, and released. For installation and daily usage, start with the main README.

## Architecture and security

The image is separate from user data; T3 Code itself is downloaded into the user's volume (`/home/node/.t3-app`) on first start. Umbrel mounts `${APP_DATA_DIR}/data/home` to `/home/node`. The app runs as UID/GID `1000:1000` and has no privileged mode, host networking, host Docker socket, or unrelated host mounts.

The T3 backend listens only on the container loopback interface. Umbrel's app proxy reaches the gateway; no backend port is published directly to the host. The `/umbrel` setup page requires the app password, including requests arriving from other containers on the Umbrel network. Both the Umbrel proxy and T3 Code's native session protect access.

T3 Code's built-in browser needs system libraries and fonts that the unprivileged app cannot install, so the image includes the ones `t3 browser setup` would. T3 downloads headless Chrome itself into the user's volume on first use. The image sets `T3CODE_SERVER_BROWSER_SANDBOX=0`: Chrome's sandbox needs unprivileged user namespaces, which Docker's default seccomp profile denies, and relaxing that profile would weaken isolation for everything else in the container. A page that exploits Chrome therefore gets the same access as the agents, including projects and provider credentials. `scripts/smoke.sh` launches the Chrome version the pinned T3 release downloads.

Browser pairing links last five minutes. Native sessions survive restarts. Gateway integration tests exercise real Chromium form submission, password and cross-origin rejection, native pairing redirects, cookie forwarding, and WebSocket upgrades.

Remote access via T3 Connect is **opt-in**. Its separate headless setup page supports device-code linking and disconnecting, and restarts T3 when the tunnel is enabled or disabled. No host service is installed. Setup codes and command output are password-protected and are not written to container logs. The bundled Cloudflare tunnel client is version-pinned and checksum-verified. The local LAN web UI still follows upstream sign-in-domain restrictions.

## Automatic stable updates

[Update stable T3 Code](../.github/workflows/update-t3.yml) checks upstream releases every six hours, scheduled at **00:17, 06:17, 12:17, and 18:17 UTC** (GitHub may delay scheduled jobs). A maintainer can also run **Actions → Update stable T3 Code → Run workflow**.

Only a newer stable `vX.Y.Z` release qualifies. Drafts and prereleases are excluded. The update process:

1. Requires published Linux AMD64 and ARM64 archives and matching SHA-256 checksums.
2. Builds a candidate Dockerfile and tests it on native GitHub runners for both architectures.
3. Publishes tested images and assembles a multi-platform manifest.
4. Updates the Dockerfile, release notes, manifest digest in the Compose reference, and the main README's **Pinned tools** version.
5. Atomically pushes the release commit (with `[skip ci]`) and `v<version>-umbrel.1` tag directly to `main`, only if `main` has not changed since candidate preparation.

Codex stays pinned in the Dockerfile, and the Claude Code version is pinned in `T3_CLAUDE_CODE_VERSION`; this automatic updater only advances upstream T3 Code. Failed checks do not alter the store package. If `main` changes during the build, promotion stops and a subsequent run can retry. Umbrel exposes the new package as an update; the workflow does not force-update running installations.

The workflow uses the built-in `GITHUB_TOKEN` for repository reads and package publishing to GHCR, and uses a write-enabled repository deploy key stored in the `UPDATE_T3_DEPLOY_KEY` Actions secret to push directly to `main`. The `Protect main` ruleset includes `Deploy keys` on its bypass list so verified automated releases land without a pull request, while all other pushes to `main` still require a PR. Because a deploy-key push would otherwise trigger the [Container image](../.github/workflows/image.yml) workflow on `main` and the `v*` tag, the release commit includes `[skip ci]` so CI does not rebuild both architectures and overwrite the already-published, digest-pinned multi-platform manifest. GitHub may [disable scheduled workflows after 60 days of inactivity](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule) for public repositories; maintainers can re-enable them in Actions.

## Other apps: updates and image checks

Every app except T3 Code runs its developer's image unchanged, pinned by tag and digest; Pelican Panel's container edits a few of the image's files when it starts. Nothing is built here, so CI does two things for these apps. Anysub and Mem0 are the exceptions, covered below, and Capy Dock, which has no image of its own.

**[Update apps](../.github/workflows/update-apps.yml)** runs daily at 04:41 UTC, or from **Actions → Update apps → Run workflow**. For each app it looks for a newer stable tag of every image, using the rules in [`scripts/app-updates.yml`](../scripts/app-updates.yml):

- **Tag rules:** each image has a regex for its stable release tags. Postgres and the Docker CLI sidecar stay on their current major version, because a Postgres major upgrade needs a data migration.
- **New version of the app's own image:** the package version becomes `<version>-umbrel.1`.
- **Only a database or sidecar changed:** the `-umbrel.N` revision goes up by one.
- **Pull requests:** each app with an update gets one pull request on an `update-apps/<app>` branch. It contains the new tags pinned by digest, release notes and the image check results. If the checks fail, the pull request is a draft. Closing a pull request without merging declines that update, and the workflow won't reopen it.
- **Automatic merges:** the workflow merges an update's pull request as soon as every check passed, unless the first version number of any of the app's images changes (such as 7.4.0 to 8.0.0). Such a major update waits for a maintainer, and later releases of that app join the same pull request until it's merged or closed. An app marked `auto_merge` (today only Hermes Agent, which is meant to stay on the latest release) merges major updates too. Paperclip's versions start with the year, so its first release of a year counts as major. A failed check leaves a draft for a maintainer. If the merge itself keeps failing, the run logs a warning and the pull request stays open.
- **Checks on these pull requests:** GitHub holds the workflow runs of a pull request opened with the built-in `GITHUB_TOKEN` until someone with write access selects **Approve workflows to run**, and marks them failed if it is merged first. The updater therefore pushes, opens and merges with the `UPDATE_APPS_TOKEN` Actions secret, so **App images** and **Validate store** start on their own. Set it to a [fine-grained personal access token](https://github.com/settings/personal-access-tokens/new) limited to this repository, with **Contents** and **Pull requests** set to *Read and write*. Those pull requests are then authored by the token's owner, and the token has to be replaced when it expires. Without the secret the updater falls back to `GITHUB_TOKEN` and logs a warning.
- **Hermes Agent:** the app uses upstream's `vX.Y.Z-desktop` images, which add the Agent Screen desktop to the regular image, so the tag rule only matches those. Release candidates and canaries have other tag shapes and are never picked.
- **Capy Dock:** Capy publishes no image, and Capy Dock is proprietary, so nothing is built: the app runs the stock Node.js image (`node:24.x.y-bookworm`), and a script in its `docker-compose.yml` downloads the latest Capy Dock into the app's data on every start (checksum and `capy dock verify`, like Capy's installer), runs it under `script` because pairing needs a terminal, and serves the pairing page, which also answers the dock's confirmation question. With the `GITHUB_TOKEN` app setting it installs the latest GitHub CLI the same way and signs git in, because Capy uses a paired device's own credentials. `tests/capy-dock.test.mjs` runs the script against a stand-in for Capy's downloads and the dock. The app is skipped here because no image gives its version (its package version is its own); bump the Node.js image by hand.
- **Valheim and Maigret:** their images are only tagged by commit, so they're updated by hand. For Maigret, pick a recent `web-<commit>` tag on Docker Hub, pin it by digest, and set the package version to the `version` in upstream's `pyproject.toml` at that commit.
- **SpiderFoot:** upstream publishes no image and has had no release since 2022, so the app runs the community fork spiderfoot-ng (MIT), which tags its images by version. Its images are checked and updated like the others.
- **Pelican Panel:** the tag rules only match stable `vX.Y.Z` tags of the panel and Wings. The boot check matters most here: the app's panel edits a few upstream PHP files at startup so it works by IP address (see the comment in its `docker-compose.yml`), and stops with `Cannot patch` if upstream changed those lines.

**[App images](../.github/workflows/app-images.yml)** runs on pull requests that change an app, the checks themselves, or the rules. You can also run it by hand for some or all apps. For each image it checks that:

- the pinned digest includes `linux/amd64` and `linux/arm64`, unless the app is marked `amd64_only`;
- every ARM64 executable and library can be mapped with 16 KB memory pages, the Raspberry Pi 5 default. The layers are streamed from the registry and scanned without pulling the image. `scan_ignore` lists files a package never loads, such as Paperclip's embedded PostgreSQL;
- the app boots. It's started with Docker Compose the way umbrelOS starts it: the same container names, the umbrelOS variables, its `exports.sh` and the defaults of its app settings. The service behind Umbrel's app proxy must then answer HTTP.

The updater also runs these checks itself and puts the results in the pull request, so it can mark a failed update as a draft and decide on an automatic merge. Run `python scripts/check_images.py <app> [--boot]` locally for the same checks; `--boot` needs Docker with Compose.

### Anysub's ARM64 images

Anysub publishes AMD64 images only. [Anysub images](../.github/workflows/anysub-image.yml) builds the web app and the worker for ARM64 from the upstream release tag, with the upstream Dockerfiles, on GitHub's ARM64 runners. It then publishes `ghcr.io/syntaxbube/anysub` and `anysub-worker` as multi-platform images: the upstream AMD64 image, unchanged, plus the ARM64 build. The one change to the source, in [`scripts/anysub_patch.sh`](../scripts/anysub_patch.sh), is that the ARM64 worker leaves out `torchcodec`, which has no Linux ARM64 wheel at the locked version. WhisperX already leaves it out on Linux ARM64, and pyannote, which requires it, works without it because WhisperX gives it decoded audio.

Anysub is AGPL-3.0, so the modified images must come with their corresponding source. The workflow's `source` job publishes the release `anysub-v<version>` in this repository with the upstream tag's source plus the change and a `MODIFICATIONS.md` notice, and the change as a patch. The image labels point to that release. The job runs on every scheduled or manual run and fills in a missing release, including for versions published before it existed.

- **Daily at 03:11 UTC**, an hour before Update apps, it builds the latest upstream release if it isn't published yet. Update apps then pins it like any other image and opens the usual pull request.
- **By hand:** **Actions → Anysub images → Run workflow** builds a given version, and *force* rebuilds one that is already published.
- **Pull requests** that change the workflow build both images. From this repository they also publish a missing version, so the pull request that adds a version can pin it.
- **Package visibility:** the two GHCR packages must be public, or Umbrel can't pull them. GitHub creates new packages as private: set each one to public once, under the package's settings.

### Mem0's images

Mem0 publishes no current images of its self-hosted server (its Docker Hub images are from 2025, and its docker compose builds from source). [Mem0 images](../.github/workflows/mem0-image.yml) builds the server and the dashboard from the upstream release tag (`vX.Y.Z`, the Python SDK release; Mem0's other packages use prefixed tags) with the upstream Dockerfiles, unmodified, on native AMD64 and ARM64 runners, and publishes `ghcr.io/syntaxbube/mem0-server` and `mem0-dashboard` as multi-platform images. Mem0 is Apache-2.0; its `LICENSE` is added to both images.

Before pushing, each architecture runs [`scripts/mem0_smoke.py`](../scripts/mem0_smoke.py): it starts `t3code-mem0/docker-compose.yml` as umbrelOS would, with the new images and a stand-in for the OpenAI API, goes through the setup wizard's requests, signs in to the dashboard, creates an API key, adds and searches a memory, and checks it all survives recreating the containers. It also checks that the server image installed the mem0ai version of the tag, since upstream's Dockerfile installs mem0ai from PyPI.

- **Daily at 03:23 UTC**, before Update apps, it builds the latest upstream release if it isn't published yet. Update apps then pins it like any other image and opens the usual pull request.
- **By hand:** **Actions → Mem0 images → Run workflow** builds a given version, and *force* rebuilds one that is already published.
- **Pull requests** that change the workflow, the smoke test or the app's compose file build and test both images. From this repository they also publish a missing version.
- **Package visibility:** the two GHCR packages must be public, or Umbrel can't pull them. Set each one to public once, under the package's settings.

The app serves the dashboard and the API on one port through a Caddy `edge` service: the API is under `/mem0-api` (the dashboard's browser code is pointed there with `NEXT_PUBLIC_API_URL`), so there are no cross-origin requests. Umbrel's login covers the dashboard and the first-admin registration; the rest of `/mem0-api` skips it and relies on Mem0's own API keys and sign-in. Two parts of the setup keep that safe, and the smoke test checks both. The edge refuses `%2F` and `%5C` in API paths, because the server decodes them and `/mem0-api/auth%2Fregister` would otherwise slip past the app proxy's blacklist. Every route in the API's OpenAPI schema, except setup status, register, login and refresh, must answer 401 without a key, so an update that adds an open route fails the build. The smoke test runs without Umbrel's app proxy: after an install on a real Umbrel, check by hand that `/mem0-api/auth/register` asks for the Umbrel login. Mem0 rate-limits sign-ins per client address, and every request reaches it from the edge, so the limits (10 logins and 5 registrations a minute) apply to all clients together. That is deliberate: per-client limits would mean trusting `X-Forwarded-For`, which a client could forge if the app proxy passes it through.

## Licensing rules for the image

- **Never bake proprietary software into the published image.** Claude Code is "All rights reserved" (Anthropic) and is installed at runtime into the user's volume by `container/claude-install.mjs`. T3 Code's release bundles proprietary libraries (Cursor's SDK and Anthropic's Claude Agent SDK, compiled into `t3`), so the image does not contain T3 Code at all: the Dockerfile's `t3` stage verifies the pinned release archive and records its URL and checksum in `/usr/local/share/t3-umbrel/t3-release.json`, `/usr/local/bin/t3` links to `/home/node/.t3-app/current/t3`, and `container/t3-install.mjs` downloads and unpacks the release there before `start.mjs` starts T3 Code. `scripts/smoke.sh` fails if Claude Code, T3 Code or either SDK appears in the image.
- Keep `LICENSE`, `THIRD_PARTY_NOTICES.md` and `licenses/` in the image (`/usr/share/licenses/t3-umbrel/`). Update them when adding or upgrading a bundled component, and check each new component's license allows redistribution before adding it to the Dockerfile.
- The upstream T3 archive is not redistributed; users download it unmodified from T3 Code's GitHub releases. A T3 Code update changes the pinned URL and checksum, which makes each install download the new release on its next start.
- **Store apps** use their developers' published images and are not redistributed. An image this project builds or republishes (today Anysub's and Mem0's) must meet its license: for Anysub (AGPL-3.0), that means the modification notice and the corresponding source release described above; for Mem0 (Apache-2.0), a copy of its license in each image.

## Image publishing and manual releases

Public images are published to [GitHub Container Registry](https://github.com/syntaxbube/t3-code-docker-container/pkgs/container/t3-code-docker-container) as `ghcr.io/syntaxbube/t3-code-docker-container`. Images are built and smoke-tested for AMD64 and ARM64. The Umbrel Compose file pins the multi-platform image by digest. GitHub repository visibility alone does not guarantee anonymous access to a GHCR package: verify that the published image is publicly pullable.

For a manual release:

1. Update pinned tool versions and verified checksums in [Dockerfile](../Dockerfile).
2. Update the package version, release notes, and relevant documentation.
3. Push a tag matching `v<version>-umbrel.<revision>`.
4. After the [Container image workflow](../.github/workflows/image.yml) succeeds, obtain the multi-platform digest with `docker buildx imagetools inspect`.
5. Update the Compose image reference and commit it to `main` only after confirming that the image can be pulled anonymously.

### Build and CI performance notes

- The [Dockerfile](../Dockerfile) downloads T3 Code and `cloudflared` and installs Codex in separate parallel BuildKit stages with no extra `apt-get` download stage. The T3 Code layer is last among the tool layers, so a T3 version bump (the most frequent change) reuses the cached apt and Codex layers. Keep the `ARG T3_VERSION=`, `test "$T3_VERSION" = …;` and `checksum=` line formats unchanged; `scripts/update_t3.py` rewrites them.
- Image builds and smoke tests run in parallel with the unit and browser tests. Only the multi-platform manifest (`manifest` job) and update promotion require the tests to pass.
- App images checks every app in its own job, as many at once as GitHub allows (20 on the Free plan). The apps marked `slow` in `scripts/app-updates.yml` start first. Within a job, the app boots while the ARM64 layers are scanned in parallel processes. During the boot test, health checks that another service waits for run every second at startup, which needs Docker Engine 25 or later.
- A change to `scripts/validate.py`, such as the app count when adding an app, only runs Validate store; it does not rebuild the T3 Code image.
- Superseded pull request runs are cancelled automatically.

Prefer Umbrel-managed application updates to running `t3 update` or global npm upgrades inside the container. Image recreation should replace the runtime without hiding new binaries behind old persisted installations.

## Local tests

Run from the repository root. Adjust `CHROMIUM_PATH` to a locally installed Chromium or Chrome executable.

```sh
CHROMIUM_PATH=/usr/bin/chromium node --test tests/*.test.mjs
python -m pip install PyYAML
python scripts/validate.py
python -m unittest discover -s tests -p 'test_*.py'
bash -n scripts/smoke.sh
docker buildx build --platform linux/amd64 --load -t t3-umbrel:test .
bash scripts/smoke.sh t3-umbrel:test
```

CI exercises actual executable startup, HTTP access, pairing, non-root writes, shutdown, and recreation/persistence on both architectures. CI does not need a provider account.

## Manual Umbrel acceptance test

Before calling a release fully verified on Umbrel:

1. Install the app from this community store.
2. Open it through Umbrel's authenticated proxy and pair a browser.
3. Sign into both providers and complete a test task with each.
4. Recreate or update the app; confirm projects, history, settings, and credentials persist.
5. Test remote T3 Connect sign-in and reachability when the feature is part of the release.

The Umbrel proxy's WebSocket behavior and provider OAuth flows cannot be fully verified by the standalone CI suite.

## Contributions

Open an [issue](https://github.com/syntaxbube/t3-code-docker-container/issues) for packaging bugs and include the Umbrel version, architecture, app/package version, the steps to reproduce, and sanitized logs. Never post credentials, app passwords, tokens, pairing URLs, or device codes. This is an independent community project, not an official T3 Tools or Umbrel release.
