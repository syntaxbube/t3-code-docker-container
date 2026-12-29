<h1 align="center">syntaxbube's App Store</h1>

<p align="center">
  An Umbrel community app store. Each app is packaged for AMD64 and ARM64, keeps its data in Umbrel's persistent storage, and pins its image by digest.
</p>

<p align="center">
  <a href="https://github.com/syntaxbube/t3-code-docker-container/actions/workflows/image.yml"><img alt="Container image workflow" src="https://github.com/syntaxbube/t3-code-docker-container/actions/workflows/image.yml/badge.svg"></a>
  <a href="https://github.com/syntaxbube/t3-code-docker-container/actions/workflows/update-t3.yml"><img alt="Stable update workflow" src="https://github.com/syntaxbube/t3-code-docker-container/actions/workflows/update-t3.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/license-MIT-blue.svg"></a>
  <img alt="AMD64 and ARM64" src="https://img.shields.io/badge/platform-AMD64%20%7C%20ARM64-informational.svg">
</p>

> [!IMPORTANT]
> This is an independent Umbrel community app store. The apps are packaged here, not released officially by their upstream developers or by Umbrel.

## Add the store

1. In Umbrel, open **App Store → Community App Stores**.
2. Add `https://github.com/syntaxbube/t3-code-docker-container`.
3. Install apps from the store's page.

## Apps

| App | What it does | Port |
| --- | --- | --- |
| [**T3 Code**](#t3-code) | Codex and Claude Code in the browser, with optional T3 Connect remote access. | 3774 |
| [**Minecraft Server Manager**](#minecraft-server-manager) | Host Minecraft Java servers from a web panel, with plugin and mod installs. ⚠️ Docker socket | 25564 |
| **PufferPanel** | Game server panel for Minecraft, Valheim, Terraria, Rust and more. ⚠️ Docker socket | 8841 |
| **Valheim Server** | Dedicated Valheim server with automatic updates and backups. AMD64 only. | 8842 |
| **GameVault** | Library and launcher for your own DRM-free PC games. | 8843 |
| **SillyTavern** | Chat and roleplay front end for AI models, including Umbrel's Ollama. | 8844 |
| **Dozzle** | Live logs for every container. ⚠️ Docker socket | 8845 |
| **Beszel** | Lightweight server and container monitoring with alerts. ⚠️ Docker socket, host network | 8846 |
| **Dashdot** | Live dashboard for CPU, memory, storage and network. ⚠️ Privileged | 8847 |
| **Scrutiny** | Drive health (S.M.A.R.T.) monitoring with failure warnings. ⚠️ Privileged | 8848 |
| **Gatus** | Status page and uptime checks, configured in a file. | 8849 |
| **Homepage** | Customizable start page with widgets for many services. | 8850 |
| **Kavita** | Reader for manga, comics and ebooks. | 8851 |
| **Grist** | Spreadsheet and database in one. | 8852 |
| **Glance** | Dashboard for feeds, news, weather and markets. | 8853 |
| **Jellystat** | Watch statistics for Jellyfin. | 8854 |
| **linkding** | Minimal bookmark manager. | 8856 |
| **PairDrop** | Share files between devices in the browser. | 8857 |
| **Joplin Server** | Sync server for Joplin notes. | 8858 |
| **Unmanic** | Background optimization of your media library. | 8859 |
| **Healthchecks** | Alerts when cron jobs and backups stop running. | 8861 |
| **Gotify** | Self-hosted push notifications. | 8863 |
| **Paperclip** | Run AI agents as a team. Uses its own Postgres container, so it works on Raspberry Pi 5, where the official app's embedded database crashes. Needs umbrelOS 2.0. | 8864 |
| **Anysub** | Subtitles from audio and video with Whisper, with an editor and translation. Upstream is x86-64 only; this store adds ARM64 builds. | 8865 |
| **Dusk Bot** | A team of AI bots with their own memory, browser and routines, on your own AI plan. Noncommercial license. Needs umbrelOS 2.0. | 8866 |
| **ImmichFrame** | Photo frame slideshow from your Immich library on any screen. | 8867 |
| **Pelican Panel** | Game server panel, the successor of Pterodactyl, with Wings and the game eggs set up for you. ⚠️ Docker socket | 8868 |
| **Mem0** | Long-term memory for AI agents and apps, with a dashboard and a REST API. Mem0 publishes no current server images, so this store builds them from its release source. | 8871 |
| **Hermes Agent** | AI agent by Nous Research with its own browser, terminal, memory and scheduled tasks, in the browser and in chat apps. Updates to new releases on its own. | 8872 |
| **Capy Dock** | Makes your Umbrel a device that [Capy](https://capy.ai)'s hosted coding agents run threads on. Needs a Capy account. | 8873 |
| [**Maigret**](#osint-maigret-and-spiderfoot) | Find a username's accounts on thousands of sites, or try the usernames a name could produce. Builds reports and a graph. | 8874 |
| [**SpiderFoot**](#osint-maigret-and-spiderfoot) | Automated OSINT on names, emails, usernames, phone numbers, domains and IP addresses, with 200+ modules. Runs the maintained spiderfoot-ng fork. | 8875 |
| [**Prometheus**](#prometheus-and-grafana) | Collects your Umbrel's CPU, memory, disk, network and temperature history for Grafana. ⚠️ Host network, reads the host file system | 8876 |

Each app's description on Umbrel explains its first sign-in and setup. Apps marked ⚠️ need more host access than their own data folder. The Docker socket is root-equivalent on your Umbrel; privileged apps can read hardware and drives. PufferPanel, Pelican Panel and Minecraft Server Manager stop their game servers when the app stops. Kavita, Unmanic and GameVault read media from your Umbrel Downloads folder.

## T3 Code

<img src="assets/icon.svg" alt="T3 Code icon" width="64" align="right">

Use Codex and Claude Code through T3 Code on your Umbrel server. Projects and credentials stay in persistent storage, and T3 Connect provides optional remote access. You'll need your own provider account. Any subscription or usage charges are separate.

### Features

- Use Codex or Claude Code in T3 Code's browser interface after enabling the provider in settings.
- Install on an AMD64 or ARM64 Umbrel machine. The backend does not publish a port directly on the host.
- Use T3 Code's built-in browser without extra setup. T3 downloads headless Chrome (about 130 MB) the first time it is used.
- Keep projects, conversation history, settings, and provider credentials across container recreation and app updates.
- Link T3 Connect if you want to access the server remotely from supported clients.
- Get container releases built and smoke-tested for both architectures. GitHub Actions also checks for new stable T3 Code releases.

### Requirements

| Requirement | Details |
| --- | --- |
| Host | Running Umbrel installation with support for community app stores |
| CPU | AMD64 (x86-64) or ARM64 |
| Provider | Your own Codex/ChatGPT or Claude account, according to the provider's access requirements |
| Network | Internet access for downloading the app and authenticating providers |
| Optional | A T3 account to set up T3 Connect remote access |

### Quick start

1. [Add the store](#add-the-store), install **T3 Code**, and open it from the Umbrel dashboard.
2. Enter the app password from Umbrel's app details and select **Pair**. On first start the page shows T3 Code's download progress first; pairing opens once T3 Code is running.
3. Go to **Settings → Providers**, enable Codex or Claude Code, and sign in.

For Codex, select **Connect with ChatGPT**. For Claude Code, use the provider's sign-in flow. If needed, run `claude auth login` in the integrated terminal, follow the browser link, and paste the returned code into the terminal.

Create projects under `/home/node/projects`, or clone repositories there using the integrated terminal. Node.js 24, npm, Git, SSH, Bash, ripgrep, Python, make, and a C++ compiler are included. Other language toolchains are not bundled.

The `/umbrel` page shows whether T3 Code is downloading, starting or running, and whether Claude Code installed. A browser that is already paired sees **Open T3 Code** first. New pairing links expire after five minutes. To pair another browser, enter the app password again.

### Remote access with T3 Connect

To use T3 Connect:

1. On the `/umbrel` page, select **Remote access with T3 Connect**.
2. Enter your Umbrel app password.
3. Select **Turn on remote access**, open the sign-in page, and confirm the code shown in large type.
4. Once the T3 server has restarted, the page shows whether remote access is on and reachable; **Check again** refreshes it. Sign in with the same T3 account in the official desktop/mobile client or at [app.t3.codes](https://app.t3.codes).

Turning remote access on or off restarts the T3 server and interrupts running tasks, so make these changes when it is idle; turning it off asks for confirmation first. Turning it off keeps the CLI authorization. The Cloudflare tunnel client is pinned to a specific version and its checksum is verified. It does not install a host service. Check external reachability with your T3 account after linking.

### Storage, backups, and updates

Umbrel mounts `${APP_DATA_DIR}/data/home` at `/home/node` in the container. This directory holds projects, conversation history (`.t3`), provider credentials, and Git/SSH configuration.

Stop the app before making a manual backup of `data/` so its database is copied consistently. Restore files with UID/GID `1000:1000`. These backups contain credentials and should be protected. Files stored outside the mounted home may be lost when the container is recreated. Back up your projects before uninstalling.

Use Umbrel to install app updates. Running `t3 update` or global npm updates inside the container is not supported as an update method. GitHub Actions checks upstream for a stable T3 Code release every six hours. When it finds one, it builds and smoke-tests images for AMD64 and ARM64 before publishing. Umbrel then makes the update available; running installations are not upgraded automatically.

Pinned tools: T3 Code **0.1.18**, Codex **0.167.0**, Claude Code **2.1.319** (downloaded on first start, see below).

**Claude Code is not bundled in the image.** It is proprietary software from Anthropic, so on first start the container downloads it in the background from the npm registry into your own persistent storage (`/home/node/.claude-cli`). T3 Code and Codex start immediately while Claude Code finishes installing (requiring internet access on first start). Your use of it is subject to Anthropic's terms. Set the environment variable `T3_INSTALL_CLAUDE_CODE=0` to skip the download. If it fails, the rest of the app continues running and the install is retried on the next restart.

**T3 Code itself is not bundled in the image either.** T3 Code's release build includes proprietary libraries that this project may not redistribute: Cursor's SDK (`@cursor/sdk`, "© Anysphere Inc. All rights reserved") and Anthropic's Claude Agent SDK, which is compiled into the `t3` executable. So on first start, and after each T3 Code update, the container downloads the official, checksum-verified release from T3 Code's GitHub releases (about 180 MB, about 470 MB unpacked) into your persistent storage (`/home/node/.t3-app`), and then starts T3 Code. Until the download finishes, the app shows a message that T3 Code is being downloaded; a failed download is retried automatically. You obtain T3 Code and the libraries it includes from T3 Code's own release, under their respective licenses and terms.

Codex and Claude Code remain pinned independently of automatic T3 Code updates. The [development guide](docs/development.md) explains how releases are built and published.

### Troubleshooting

The [troubleshooting guide](docs/troubleshooting.md) covers expired pairing links, provider sign-in, T3 Connect, persistent storage, and logs.

## Minecraft Server Manager

Packages [Minecraft Server Manager](https://github.com/anefzaoui/minecraft-server-manager) (MIT, upstream image pinned by digest, AMD64 and ARM64). It's a web panel for Paper, Purpur, Fabric, Forge, NeoForge, Quilt and Vanilla servers. It has a guided create wizard, a live console and chat, players, worlds, schedules, backups and a live map. Plugins and mods install from Modrinth, Hangar, SpigotMC, CurseForge (needs your API key) and GitHub Releases, with checksum verification.

1. [Add the store](#add-the-store), install **Minecraft Server Manager**, and open it.
2. The setup wizard asks for a 6-digit PIN. Right-click the app on the Umbrel home screen, choose **Troubleshoot**, and copy the `pin` value from the logs.
3. Create the admin account, then create your first server.

> [!WARNING]
> The panel creates each Minecraft server as a sibling container on the host Docker daemon. It mounts `/var/run/docker.sock`, which is root-equivalent on your Umbrel. Use a strong password, enable two-factor authentication, and only give panel accounts to people you trust.

- **Game ports** start at 25565 (TCP) and are published on the Umbrel host by each server container. Forward that port on your router so players can join from the internet.
- **Data** lives in `${APP_DATA_DIR}/data`: worlds, mods, backups, the panel database and `.secret-key`, the key that encrypts stored secrets. Back up the whole directory.
- **Stopping** the app gracefully stops every server it runs, so they no longer use CPU or memory. Servers with **Start on panel boot** start again when the app starts; others stay stopped until you start them.
- **Uninstalling** leaves the stopped server containers behind. Delete servers in the panel before uninstalling.

## OSINT: Maigret and SpiderFoot

Two web tools for looking up what is public about a person or an online identity. Open them from Umbrel; Umbrel's login protects both.

- **[Maigret](https://github.com/soxoj/maigret)** (MIT) checks a username on thousands of sites and reads the profiles it finds. It checks the 500 most popular sites by default; *Full check* tries them all. For a name, enter its parts as separate usernames and turn on *Enable Username Permutations* in the settings; it then joins them in every order with `_`, `-`, `.` or nothing, such as `john.smith`, but not initials like `jsmith`. Reports download as HTML, PDF, CSV or JSON. Searches and reports are not saved: they are gone when the app restarts. Upstream tags its images by commit only, so the app is updated by hand and pins the `web-<commit>` image of a recent build.
- **[SpiderFoot](https://github.com/sammothxc/spiderfoot-ng)** (MIT, spiderfoot-ng fork) scans a name or username (typed in double quotes), email address, phone number, domain, IP address or Bitcoin address with 200+ modules and shows the results as tables and a graph. Use the *Passive* profile to avoid touching the target; *All* also probes it. Many modules need an API key from the service they query, which you add in Settings. Scans and keys are stored in the app's `data` folder. SpiderFoot publishes no image and has had no release since 2022, so the app uses spiderfoot-ng, a small community fork that is [updated automatically](docs/development.md#other-apps-updates-and-image-checks) like the other apps. Its author says AI wrote part of it.

Both make their requests from your Umbrel's internet connection, so the sites and services they query see its IP address, and SpiderFoot's modules send them the target. Neither searches by photo: reverse image search needs an index of the web, so it takes a hosted service such as Google Lens, TinEye or Yandex. Use these tools only on people and systems you have a right to look up.

## Prometheus and Grafana

[Prometheus](https://github.com/prometheus/prometheus) (Apache-2.0) stores your Umbrel's system stats, and the official **Grafana** app from the Umbrel App Store displays them. The app bundles [node_exporter](https://github.com/prometheus/node_exporter), which measures CPU, memory, disks, network and temperature, so there is nothing to configure in Prometheus.

1. [Add the store](#add-the-store), install **Prometheus**, and install **Grafana** from the Umbrel App Store.
2. In Grafana, open **Connections → Data sources**, add **Prometheus**, set the server URL to `http://t3code-prometheus_server_1:9090`, and select **Save & test**.
3. Open **Dashboards → New → Import**, enter `1860` ([Node Exporter Full](https://grafana.com/grafana/dashboards/1860-node-exporter-full/)), select **Load**, choose the Prometheus data source and import.

- **History** is kept for 30 days or up to 5 GB, whichever comes first. Change that, or add other machines and apps to collect from, in `data/config/prometheus.yml` in the app's data folder, then restart the app. App updates keep your changes.
- **Access:** node_exporter uses the host network and reads the host's file system read-only as an unprivileged user. It listens on Umbrel's internal app network only, not on your LAN. Umbrel's login protects the Prometheus page, but other apps on your Umbrel can read the metrics without a password; Grafana connects the same way.
- **Per-container stats** are not included, because collecting them needs root-equivalent access. Beszel in this store shows them.

## Development and contributing

See [Development and releases](docs/development.md) for architecture, CI, tests, and release instructions. Report packaging bugs in the [issue tracker](https://github.com/syntaxbube/t3-code-docker-container/issues).

## Credits and license

[T3 Code](https://github.com/pingdotgg/t3code) is developed by T3 Tools Inc. T3 Code and this packaging are MIT licensed. Bundled third-party tools have their own licenses and account requirements; see [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). The notices are also included in the image under `/usr/share/licenses/t3-umbrel/`. T3 Code is downloaded from its official release on first start rather than shipped in the image (see above). "T3", "Claude", "Codex" and other names belong to their owners and are used only to identify compatible software; this project is not affiliated with or endorsed by them.

[Minecraft Server Manager](https://github.com/anefzaoui/minecraft-server-manager) is MIT licensed by its contributors and is used here as its unmodified upstream image. Minecraft is a trademark of Mojang Synergies AB; this store is not affiliated with Mojang or Microsoft.
