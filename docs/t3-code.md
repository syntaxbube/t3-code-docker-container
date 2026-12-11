# T3 Code

<img src="../assets/icon.svg" alt="T3 Code icon" width="64" align="right">

Use Codex and Claude Code through [T3 Code](https://github.com/pingdotgg/t3code) on your Umbrel server. Projects and credentials stay in persistent storage, and T3 Connect provides optional remote access. You'll need your own provider account. Any subscription or usage charges are separate.

## Features

- Use Codex or Claude Code in T3 Code's browser interface after enabling the provider in settings.
- Install on an AMD64 or ARM64 Umbrel machine. The backend does not publish a port directly on the host.
- Use T3 Code's built-in browser without extra setup. T3 downloads headless Chrome (about 130 MB) the first time it is used.
- Keep projects, conversation history, settings, and provider credentials across container recreation and app updates.
- Link T3 Connect if you want to access the server remotely from supported clients.
- Get container releases built and smoke-tested for both architectures. GitHub Actions also checks for new stable T3 Code releases.

## Requirements

| Requirement | Details |
| --- | --- |
| Host | Running Umbrel installation with support for community app stores |
| CPU | AMD64 (x86-64) or ARM64 |
| Provider | Your own Codex/ChatGPT or Claude account, according to the provider's access requirements |
| Network | Internet access for downloading the app and authenticating providers |
| Optional | A T3 account to set up T3 Connect remote access |

## Quick start

1. [Add the store](../README.md#add-the-store), install **T3 Code**, and open it from the Umbrel dashboard.
2. Enter the app password from Umbrel's app details and select **Pair**. On first start the page shows T3 Code's download progress first; pairing opens once T3 Code is running.
3. Go to **Settings → Providers**, enable Codex or Claude Code, and sign in.

For Codex, select **Connect with ChatGPT**. For Claude Code, use the provider's sign-in flow. If needed, run `claude auth login` in the integrated terminal, follow the browser link, and paste the returned code into the terminal.

Create projects under `/home/node/projects`, or clone repositories there using the integrated terminal. Node.js 24, npm, Git, SSH, Bash, ripgrep, Python, make, and a C++ compiler are included. Other language toolchains are not bundled.

The `/umbrel` page shows whether T3 Code is downloading, starting or running, and whether Claude Code installed. A browser that is already paired sees **Open T3 Code** first. New pairing links expire after five minutes. To pair another browser, enter the app password again.

## Remote access with T3 Connect

To use T3 Connect:

1. On the `/umbrel` page, select **Remote access with T3 Connect**.
2. Enter your Umbrel app password.
3. Select **Turn on remote access**, open the sign-in page, and confirm the code shown in large type.
4. Once the T3 server has restarted, the page shows whether remote access is on and reachable; **Check again** refreshes it. Sign in with the same T3 account in the official desktop/mobile client or at [app.t3.codes](https://app.t3.codes).

Turning remote access on or off restarts the T3 server and interrupts running tasks, so make these changes when it is idle; turning it off asks for confirmation first. Turning it off keeps the CLI authorization. The Cloudflare tunnel client is pinned to a specific version and its checksum is verified. It does not install a host service. Check external reachability with your T3 account after linking.

## Storage and backups

Umbrel mounts `${APP_DATA_DIR}/data/home` at `/home/node` in the container. This directory holds projects, conversation history (`.t3`), provider credentials, and Git/SSH configuration.

Stop the app before making a manual backup of `data/` so its database is copied consistently. Restore files with UID/GID `1000:1000`. These backups contain credentials and should be protected. Files stored outside the mounted home may be lost when the container is recreated. Back up your projects before uninstalling.

## Updates

Use Umbrel to install app updates. Running `t3 update` or global npm updates inside the container is not supported as an update method. GitHub Actions checks upstream for a stable T3 Code release every six hours. When it finds one, it builds and smoke-tests images for AMD64 and ARM64 before publishing. Umbrel then makes the update available; running installations are not upgraded automatically.

Codex and Claude Code remain pinned independently of automatic T3 Code updates. The current versions are listed in the [README](../README.md#t3-code). The [development guide](development.md) explains how releases are built and published.

## What is downloaded on first start

**Claude Code is not bundled in the image.** It is proprietary software from Anthropic, so on first start the container downloads it in the background from the npm registry into your own persistent storage (`/home/node/.claude-cli`). T3 Code and Codex start immediately while Claude Code finishes installing (requiring internet access on first start). Your use of it is subject to Anthropic's terms. Set the environment variable `T3_INSTALL_CLAUDE_CODE=0` to skip the download. If it fails, the rest of the app continues running and the install is retried on the next restart.

**T3 Code itself is not bundled in the image either.** T3 Code's release build includes proprietary libraries that this project may not redistribute: Cursor's SDK (`@cursor/sdk`, "© Anysphere Inc. All rights reserved") and Anthropic's Claude Agent SDK, which is compiled into the `t3` executable. So on first start, and after each T3 Code update, the container downloads the official, checksum-verified release from T3 Code's GitHub releases (about 180 MB, about 470 MB unpacked) into your persistent storage (`/home/node/.t3-app`), and then starts T3 Code. Until the download finishes, the app shows a message that T3 Code is being downloaded; a failed download is retried automatically. You obtain T3 Code and the libraries it includes from T3 Code's own release, under their respective licenses and terms.

## Troubleshooting

The [troubleshooting guide](troubleshooting.md) covers expired pairing links, provider sign-in, T3 Connect, persistent storage, and logs.

## Credits and license

[T3 Code](https://github.com/pingdotgg/t3code) is developed by T3 Tools Inc. T3 Code and this packaging are MIT licensed. Bundled third-party tools have their own licenses and account requirements; see [LICENSE](../LICENSE) and [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md). The notices are also included in the image under `/usr/share/licenses/t3-umbrel/`. "T3", "Claude", "Codex" and other names belong to their owners and are used only to identify compatible software; this project is not affiliated with or endorsed by them.
