<h1 align="center">syntaxbube's App Store</h1>

<p align="center">
  30 self-hosted apps for Umbrel, packaged with care.
</p>

<p align="center">
  <a href="#add-the-store"><strong>Add the store</strong></a> ·
  <a href="#apps">Apps</a> ·
  <a href="#t3-code">T3 Code</a> ·
  <a href="#documentation">Docs</a> ·
  <a href="https://github.com/syntaxbube/t3-code-docker-container/issues">Issues</a>
</p>

<p align="center">
  <a href="https://github.com/syntaxbube/t3-code-docker-container/actions/workflows/image.yml"><img alt="Container image" src="https://img.shields.io/github/actions/workflow/status/syntaxbube/t3-code-docker-container/image.yml?style=flat-square&label=image"></a>
  <a href="https://github.com/syntaxbube/t3-code-docker-container/actions/workflows/update-t3.yml"><img alt="T3 Code updates" src="https://img.shields.io/github/actions/workflow/status/syntaxbube/t3-code-docker-container/update-t3.yml?style=flat-square&label=t3%20updates"></a>
  <img alt="AMD64 and ARM64" src="https://img.shields.io/badge/arch-amd64%20%7C%20arm64-informational?style=flat-square">
  <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/license-MIT-blue?style=flat-square"></a>
</p>

---

A community app store for [Umbrel](https://umbrel.com): coding agents, AI tools, game servers, monitoring and everyday apps. Apps run on AMD64 and ARM64, so they work on a Raspberry Pi 5 as well as a mini PC.

## Add the store

In Umbrel, open **App Store → Community App Stores** and add:

```
https://github.com/syntaxbube/t3-code-docker-container
```

The apps then show up on the store's page. Each app's description on Umbrel explains its first sign-in and setup.

> [!NOTE]
> This store is independent. The apps are packaged here, not released by their upstream developers or by Umbrel.

## What you get

- **Both architectures.** Every app except Valheim installs on AMD64 and ARM64. Where upstream ships only x86-64 images, or none at all, this store builds them.
- **Pinned images.** Each image is pinned by digest, so an install gets exactly what was tested.
- **Your data stays.** Apps keep their data in Umbrel's persistent storage and survive updates and container recreation.
- **Checked updates.** CI watches upstream for new stable releases and checks every image for both architectures before an update ships. Umbrel then offers it; running apps are not upgraded behind your back.
- **Fixes for known problems.** Paperclip runs its own Postgres so it works on a Pi 5. Anysub gets ARM64 builds. Mem0 gets current server images built from its release source.

## Apps

### AI and coding

| App | What it does | Port |
| --- | --- | --- |
| [**T3 Code**](#t3-code) | Codex and Claude Code in the browser, with optional T3 Connect remote access. | 3774 |
| **Capy Dock** | Makes your Umbrel a device that [Capy](https://capy.ai)'s hosted coding agents run threads on. Needs a Capy account. | 8873 |
| **Hermes Agent** | AI agent by Nous Research with its own browser, terminal, memory and scheduled tasks, in the browser and in chat apps. Updates to new releases on its own. | 8872 |
| **Paperclip** | Run AI agents as a team. Needs umbrelOS 2.0. | 8864 |
| **Dusk Bot** | A team of AI bots with their own memory, browser and routines, on your own AI plan. Noncommercial license. | 8866 |
| **Mem0** | Long-term memory for AI agents and apps, with a dashboard and a REST API. | 8871 |
| **SillyTavern** | Chat and roleplay front end for AI models, including Umbrel's Ollama. | 8844 |
| **Anysub** | Subtitles from audio and video with Whisper, with an editor and translation. | 8865 |

### Game servers

| App | What it does | Port |
| --- | --- | --- |
| [**Minecraft Server Manager**](docs/apps.md#minecraft-server-manager) | Host Minecraft Java servers from a web panel, with plugin and mod installs. ⚠️ Docker socket | 25564 |
| **Pelican Panel** | Game server panel, the successor of Pterodactyl, with Wings and the game eggs set up for you. ⚠️ Docker socket | 8868 |
| **PufferPanel** | Game server panel for Minecraft, Valheim, Terraria, Rust and more. ⚠️ Docker socket | 8841 |
| **Valheim Server** | Dedicated Valheim server with automatic updates and backups. AMD64 only. | 8842 |
| **GameVault** | Library and launcher for your own DRM-free PC games. | 8843 |

### Monitoring and alerts

| App | What it does | Port |
| --- | --- | --- |
| **Beszel** | Lightweight server and container monitoring with alerts. ⚠️ Docker socket, host network | 8846 |
| **Dozzle** | Live logs for every container. ⚠️ Docker socket | 8845 |
| **Dashdot** | Live dashboard for CPU, memory, storage and network. ⚠️ Privileged | 8847 |
| **Scrutiny** | Drive health (S.M.A.R.T.) monitoring with failure warnings. ⚠️ Privileged | 8848 |
| **Gatus** | Status page and uptime checks, configured in a file. | 8849 |
| **Healthchecks** | Alerts when cron jobs and backups stop running. | 8861 |
| **Gotify** | Self-hosted push notifications. | 8863 |

### Media

| App | What it does | Port |
| --- | --- | --- |
| **Kavita** | Reader for manga, comics and ebooks. | 8851 |
| **Jellystat** | Watch statistics for Jellyfin. | 8854 |
| **Unmanic** | Background optimization of your media library. | 8859 |
| **ImmichFrame** | Photo frame slideshow from your Immich library on any screen. | 8867 |

### Dashboards and productivity

| App | What it does | Port |
| --- | --- | --- |
| **Homepage** | Customizable start page with widgets for many services. | 8850 |
| **Glance** | Dashboard for feeds, news, weather and markets. | 8853 |
| **Grist** | Spreadsheet and database in one. | 8852 |
| **linkding** | Minimal bookmark manager. | 8856 |
| **Joplin Server** | Sync server for Joplin notes. | 8858 |
| **PairDrop** | Share files between devices in the browser. | 8857 |

> [!WARNING]
> Apps marked ⚠️ get more host access than their own data folder. The Docker socket is root-equivalent on your Umbrel, and privileged apps can read hardware and drives. Only install them if you trust the app, and protect their logins. [App notes](docs/apps.md) has the details.

## T3 Code

<img src="assets/icon.svg" alt="T3 Code icon" width="64" align="right">

[T3 Code](https://github.com/pingdotgg/t3code) on your Umbrel: Codex and Claude Code in one browser interface, with your projects, history and credentials in persistent storage. Bring your own ChatGPT or Claude account.

1. Install **T3 Code** and open it from the Umbrel dashboard.
2. Enter the app password from Umbrel's app details and select **Pair**. On first start, the page shows T3 Code downloading; pairing opens once it is running.
3. Go to **Settings → Providers**, enable Codex or Claude Code, and sign in.

Work in `/home/node/projects`. Node.js 24, Git, SSH, Python, ripgrep and a C++ toolchain are included, and the built-in browser works without setup. For access from your phone or another network, turn on [T3 Connect](docs/t3-code.md#remote-access-with-t3-connect).

Pinned tools: T3 Code **0.1.15**, Codex **0.167.0**, Claude Code **2.1.319**.

T3 Code and Claude Code are downloaded from their official releases on first start rather than shipped in the image. [Why, and everything else](docs/t3-code.md).

## Documentation

- [T3 Code](docs/t3-code.md): requirements, T3 Connect, storage, backups and updates
- [App notes](docs/apps.md): Minecraft Server Manager, host access, shared folders
- [Troubleshooting](docs/troubleshooting.md): pairing, provider sign-in, T3 Connect, logs
- [Development and releases](docs/development.md): architecture, CI, tests and releases

## Contributing

Report packaging bugs and app requests in the [issue tracker](https://github.com/syntaxbube/t3-code-docker-container/issues). Problems with an app itself belong upstream. Before opening a pull request, read [Development and releases](docs/development.md).

## License and trademarks

The packaging in this repository is MIT licensed. Each app keeps its own license, and some need an account with their provider; see [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

App names and logos belong to their owners and are used only to identify the software. This store is not affiliated with or endorsed by them, or by Umbrel.
