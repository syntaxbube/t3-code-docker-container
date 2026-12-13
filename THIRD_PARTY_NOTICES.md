# Third-party notices

This repository packages third-party software. Each component keeps its own
license; the MIT license in [LICENSE](LICENSE) applies to T3 Code and to the
original packaging files in this repository only.

The published container image includes a copy of these notices and license
texts under `/usr/share/licenses/t3-umbrel/`.

| Component | License | Notes |
| --- | --- | --- |
| [T3 Code](https://github.com/pingdotgg/t3code) | MIT, Copyright (c) 2026 T3 Tools Inc. | **Not included in the published image and not redistributed by this project.** On first start, and after each T3 Code update, the container downloads the official release archive from T3 Code's GitHub releases, checksum-verified and unmodified, into your own persistent storage (`/home/node/.t3-app`). Text: [licenses/t3code-MIT.txt](licenses/t3code-MIT.txt). |
| Components of the T3 Code release | Each keeps its own license | Downloaded with T3 Code, as above. Most are MIT, ISC or Apache-2.0. Two are proprietary and are why T3 Code is not shipped in the image: Cursor's SDK (`@cursor/sdk`, "© Anysphere Inc. All rights reserved", use subject to Cursor's [Terms of Service](https://cursor.com/terms-of-service)) and Anthropic's [Claude Agent SDK](https://www.npmjs.com/package/@anthropic-ai/claude-agent-sdk), compiled into the `t3` executable ("© Anthropic PBC. All rights reserved", use subject to Anthropic's [legal agreements](https://code.claude.com/docs/en/legal-and-compliance)). You obtain them from T3 Code's release under those terms. |
| [OpenAI Codex CLI](https://github.com/openai/codex) | Apache-2.0, Copyright 2025 OpenAI | Installed from npm at build time. Text: [licenses/codex-Apache-2.0.txt](licenses/codex-Apache-2.0.txt); notice: [licenses/codex-NOTICE.txt](licenses/codex-NOTICE.txt). Use of the service requires your own OpenAI account and is subject to OpenAI's terms. |
| [cloudflared](https://github.com/cloudflare/cloudflared) | Apache-2.0, Copyright Cloudflare, Inc. | Unmodified release binary, checksum-verified. Text: [licenses/cloudflared-Apache-2.0.txt](licenses/cloudflared-Apache-2.0.txt). |
| [Claude Code](https://github.com/anthropics/claude-code) | Proprietary, © Anthropic PBC. All rights reserved. Use is subject to Anthropic's [Commercial Terms](https://www.anthropic.com/legal/commercial-terms) or consumer terms, depending on your account. | **Not included in the published image and not redistributed by this project.** On first start, the container downloads it from the npm registry into your own persistent storage (`/home/node/.claude-cli`), so you obtain it directly from Anthropic under your own terms. Set `T3_INSTALL_CLAUDE_CODE=0` to disable this. |
| Debian packages and Node.js (base image `node:24-bookworm-slim`) | Various (mostly GPL/LGPL/MIT/BSD) | License texts are in `/usr/share/doc/*/copyright` inside the image. |
| Unslop methodology (setup page design) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), Damir Sokolovsky ([@heydamir](https://heydamir.design/unslop)) | Credited in `container/page.mjs` and the source of each served setup page; adapted (reduced here to the gateway/setup page stylesheet) from the original methodology. |

## Store apps

The other apps in this store (`t3code-*` folders) run their developers' own published
images, pinned by digest; this project does not copy or redistribute them, and its MIT
license covers only its own Compose files, manifests and scripts. Each app keeps its own
license, linked from the app's `repo` in its `umbrel-app.yml`. Note in particular:

- **Non-commercial licenses:** Dusk Bot (PolyForm Noncommercial 1.0.0, a paid license is
  required for commercial use), GameVault (CC BY-NC-SA 4.0) and Joplin Server (Joplin Server
  Personal Use License; the rest of Joplin is AGPL). **Do not use these three apps in a business
  or other commercial setting without the upstream paid/commercial license.** Their store
  taglines and descriptions say so.
- **Other upstream licenses** (checked against each app's repository): AGPL-3.0 (Glance,
  Pelican Panel, SillyTavern), GPL-3.0 (Homepage, ImmichFrame, Kavita, PairDrop, Unmanic),
  Apache-2.0 (Gatus, Grist, PufferPanel, Valheim server image), BSD-3-Clause (Healthchecks)
  and MIT (Beszel, dashdot, Dozzle, Gotify, Hermes Agent, Jellystat, linkding, Minecraft
  Server Manager, Paperclip, Scrutiny). This project runs their images unmodified — with one
  exception: Pelican Panel's panel files are patched at every start by its Compose file
  (`t3code-pelican-panel/docker-compose.yml`), which is that modification's own source disclosure,
  so Pelican is not an unmodified-image app. Their source offers are upstream's.
- **Base and sidecar images** (also run unmodified, each under its publisher's license; not
  redistributed by this project): PostgreSQL (`postgres:*`, PostgreSQL License) in GameVault,
  Jellystat, Joplin Server and Paperclip; `pgvector/pgvector` (PostgreSQL License) in Mem0; Caddy
  (Apache-2.0) as the Dusk Bot and Mem0 edge proxies; Docker CLI (Apache-2.0) sidecars in
  Minecraft Server Manager, PufferPanel and Pelican Panel; Pelican's `wings` image (same license
  as the panel, above); Beszel's `beszel-agent` image (same license as the hub, above); and the
  stock Node.js image Capy Dock runs on. Note some primary images are **repackaged by
  LinuxServer.io** (`lscr.io/linuxserver/healthchecks`, `…/pairdrop`) or published by third
  parties (`jvmilazz0/kavita`, `lloesche/valheim-server`): the upstream-project license above is
  the license claimed for the app code; the repackagers' own packaging terms are theirs, and are
  not verified here.
- **Anysub** (AGPL-3.0) is the one exception: upstream publishes AMD64 images only, so this
  project builds ARM64 images with one change (the worker leaves out `torchcodec`, and upstream's
  `LICENSE` is copied into each image) and publishes `ghcr.io/syntaxbube/anysub` and
  `anysub-worker`. The same multi-platform tags also republish upstream's own AMD64 images
  unchanged, alongside those ARM64 builds. Each upstream release tag is resolved to its commit
  SHA in the build workflow and built from that SHA. The complete corresponding
  source of each version, with that change as a patch, is published as the release
  `anysub-v<version>` of this repository.
- **Mem0** (Apache-2.0) publishes no current server images, so this project builds
  `ghcr.io/syntaxbube/mem0-server` and `mem0-dashboard` from the unmodified upstream release
  source (resolved to its commit SHA in the build workflow), with Mem0's license added to each
  image and its presence asserted by the smoke test (`scripts/mem0_smoke.py`).
- **Capy Dock** is proprietary software from Scrapybara, Inc. (Capy) with no published
  image. The app runs the stock Node.js image, which downloads Capy Dock from Capy into the
  app's data on start, checked against Capy's checksums and the manifest signed into it.
  This project does not redistribute it, and Capy's
  [Terms of Service](https://capy.ai/terms-of-service) apply to you. Its store icon is likewise
  hotlinked from Capy's own site (`capy.ai/_marketing/favicon/favicon.svg`) rather than copied
  into this repository. With a GitHub token
  set, the app also downloads the GitHub CLI (MIT) from its releases the same way.
- **Game servers:** the Minecraft, Valheim, Pelican and PufferPanel apps download game server
  software from its publishers (Mojang, Steam and others) when you create a server. That
  software is not part of this project, and its own license and terms, such as the
  [Minecraft EULA](https://www.minecraft.net/eula), apply to you. Minecraft Server Manager
  accepts the Minecraft EULA for every server it creates without showing it, which its store
  description warns about.

## Trademarks

"T3", "T3 Code" and the T3 logo belong to T3 Tools Inc. "Claude" and "Claude
Code" belong to Anthropic PBC. "Codex", "ChatGPT" and "OpenAI" belong to
OpenAI. "Cursor" belongs to Anysphere Inc. "Umbrel" belongs to its owners. App and
game names (such as "Minecraft", owned by Microsoft/Mojang, and "Valheim", owned by Iron
Gate AB) and app icons belong to their respective owners. They are used here only to
identify the software this package works with. This project is independent and is not
affiliated with, sponsored by, or endorsed by any of them.

Most store icons are hotlinked (not copied into this repository) from the
[homarr-labs/dashboard-icons](https://github.com/homarr-labs/dashboard-icons) collection at
pinned commit `26617a58c6989101429e7035d0aa40f537cf5d16` (the collection is Apache-2.0; the icons
depict upstream products and are shown only to identify them), and a few are hotlinked from the
upstream projects themselves. Of the icons held in this repository: `assets/icon.svg` is the T3
Tools logo, reproduced only to identify T3 Code — it is **excluded from the MIT grant in
[LICENSE](LICENSE)** and no rights in it are granted; `assets/minecraft-server-manager.svg` is an
original icon drawn for this store by the packager (MIT, like the rest of the packaging), not a
Mojang or upstream asset.
