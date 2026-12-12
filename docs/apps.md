# App notes

Details for apps in [syntaxbube's App Store](../README.md) that go beyond the description Umbrel shows. For T3 Code, see [T3 Code](t3-code.md).

## Host access

Apps marked ⚠️ in the [app list](../README.md#apps) need more host access than their own data folder:

- **Docker socket** (Minecraft Server Manager, Pelican Panel, PufferPanel, Dozzle, Beszel): root-equivalent on your Umbrel. Anyone who controls the app controls the host.
- **Host network** (Beszel): the app shares the host's network instead of its own.
- **Privileged** (Dashdot, Scrutiny): the app can read hardware and drives.

Use strong passwords for these apps and only give accounts to people you trust.

## Shared folders and stopping

- Kavita, Unmanic and GameVault read media from your Umbrel Downloads folder.
- PufferPanel, Pelican Panel and Minecraft Server Manager stop their game servers when the app stops.

## Fixes over upstream

- **Paperclip** uses its own Postgres container, so it works on Raspberry Pi 5, where the official app's embedded database crashes. It needs umbrelOS 2.0.
- **Anysub** is x86-64 only upstream; this store adds ARM64 builds.
- **Mem0** publishes no current server images, so this store builds them from its release source.

[Development and releases](development.md) explains how these images are built.

## Minecraft Server Manager

<img src="../assets/minecraft-server-manager.svg" alt="Minecraft Server Manager icon" width="64" align="right">

Packages [Minecraft Server Manager](https://github.com/anefzaoui/minecraft-server-manager) (MIT, upstream image pinned by digest, AMD64 and ARM64). It's a web panel for Paper, Purpur, Fabric, Forge, NeoForge, Quilt and Vanilla servers. It has a guided create wizard, a live console and chat, players, worlds, schedules, backups and a live map. Plugins and mods install from Modrinth, Hangar, SpigotMC, CurseForge (needs your API key) and GitHub Releases, with checksum verification.

1. [Add the store](../README.md#add-the-store), install **Minecraft Server Manager**, and open it.
2. The setup wizard asks for a 6-digit PIN. Right-click the app on the Umbrel home screen, choose **Troubleshoot**, and copy the `pin` value from the logs.
3. Create the admin account, then create your first server.

> [!WARNING]
> The panel creates each Minecraft server as a sibling container on the host Docker daemon. It mounts `/var/run/docker.sock`, which is root-equivalent on your Umbrel. Use a strong password, enable two-factor authentication, and only give panel accounts to people you trust.

- **Game ports** start at 25565 (TCP) and are published on the Umbrel host by each server container. Forward that port on your router so players can join from the internet.
- **Data** lives in `${APP_DATA_DIR}/data`: worlds, mods, backups, the panel database and `.secret-key`, the key that encrypts stored secrets. Back up the whole directory.
- **Stopping** the app gracefully stops every server it runs, so they no longer use CPU or memory. Servers with **Start on panel boot** start again when the app starts; others stay stopped until you start them.
- **Uninstalling** leaves the stopped server containers behind. Delete servers in the panel before uninstalling.

[Minecraft Server Manager](https://github.com/anefzaoui/minecraft-server-manager) is MIT licensed by its contributors and is used here as its unmodified upstream image. Minecraft is a trademark of Mojang Synergies AB; this store is not affiliated with Mojang or Microsoft.
