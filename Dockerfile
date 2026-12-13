# syntax=docker/dockerfile:1.7
# Independent downloads and Codex install run in parallel BuildKit stages, and the
# frequently bumped T3 Code layer is last among tool layers so updates reuse apt/Codex caches.
# The base image is digest-pinned (the 24-bookworm-slim manifest list, 2026-12-13); bump the
# digest together with the tag, and re-pin the apt versions below, when moving Node/Debian.
ARG NODE_IMAGE=node:24-bookworm-slim@sha256:115c0283a4266dd3efe6c0cd3841738842d8fd66fb8b4fd2eebbaee2ff7d27b8

FROM ${NODE_IMAGE} AS fetch
COPY <<'EOF' /fetch.js
const { createHash } = require("node:crypto");
const { createWriteStream, unlinkSync } = require("node:fs");
const { pipeline } = require("node:stream/promises");
const { Readable } = require("node:stream");
const [url, dest, expected] = process.argv.slice(2);
(async () => {
  for (let attempt = 1; ; attempt++) {
    try {
      const res = await fetch(url, { signal: AbortSignal.timeout(120000) });
      if (!res.ok || !res.body) throw new Error(`HTTP ${res.status} for ${url}`);
      const hash = createHash("sha256");
      const body = Readable.fromWeb(res.body);
      body.on("data", chunk => hash.update(chunk));
      await pipeline(body, createWriteStream(dest));
      const actual = hash.digest("hex");
      if (actual !== expected) throw new Error(`Checksum mismatch: ${actual} !== ${expected}`);
      return;
    } catch (err) {
      try { unlinkSync(dest); } catch {}
      if (attempt >= 3) throw err;
      await new Promise(r => setTimeout(r, 1000));
    }
  }
})().catch(err => { console.error(err); process.exit(1); });
EOF

FROM fetch AS t3
ARG TARGETARCH
ARG T3_VERSION=0.1.16
# T3 Code is not shipped in the image: its release bundles proprietary SDKs (Cursor's, and
# Anthropic's Claude Agent SDK compiled into the executable) that this project may not
# redistribute. This stage only verifies the pinned release archive and records where to get
# it; container/t3-install.mjs downloads it into the user's storage on first start.
RUN set -eu; \
    case "$TARGETARCH" in \
      amd64) arch=x64; checksum=f1ba7ef3a640126cfdffd328e2ddbc3d634aa251189889f10b2242a481d413ca ;; \
      arm64) arch=arm64; checksum=44663d582c950774ef9fb1507349d96102dd3e71f5b728a88e20acf67b447c04 ;; \
      *) echo "Unsupported architecture: $TARGETARCH" >&2; exit 1 ;; \
    esac; \
    test "$T3_VERSION" = 0.1.16; \
    url="https://github.com/pingdotgg/t3code/releases/download/v${T3_VERSION}/t3-${T3_VERSION}-linux-${arch}.tar.gz"; \
    node /fetch.js "$url" /tmp/t3.tar.gz "$checksum"; \
    mkdir -p /out/usr/local/share/t3-umbrel; \
    URL="$url" SHA256="$checksum" VERSION="$T3_VERSION" node -e ' \
      const { URL: url, SHA256: sha256, VERSION: version } = process.env; \
      const size = require("node:fs").statSync("/tmp/t3.tar.gz").size; \
      require("node:fs").writeFileSync("/out/usr/local/share/t3-umbrel/t3-release.json", JSON.stringify({ version, url, sha256, size }));'; \
    tar -tzf /tmp/t3.tar.gz | grep -Eq "^[^/]+/t3$"; \
    rm /tmp/t3.tar.gz

FROM fetch AS cloudflared
ARG TARGETARCH
ARG CLOUDFLARED_VERSION=2026.10.4
# Pin the same verified tunnel client used by the upstream T3 release.
RUN set -eu; mkdir -p /out; \
    case "$TARGETARCH" in \
      amd64) relay_checksum=ae5e8add7884b0531d66bbca4570d1de491ff6da51e4ebe7eb160cdf241d9e42 ;; \
      arm64) relay_checksum=2b7203b4fb0ba28a0c1e12f8855ce2c25f76d266a8d5edafac5540b6812acff6 ;; \
      *) echo "Unsupported architecture: $TARGETARCH" >&2; exit 1 ;; \
    esac; \
    node /fetch.js "https://github.com/cloudflare/cloudflared/releases/download/${CLOUDFLARED_VERSION}/cloudflared-linux-${TARGETARCH}" /out/cloudflared "$relay_checksum"; \
    chmod 755 /out/cloudflared

FROM ${NODE_IMAGE} AS codex
ARG CODEX_VERSION=0.167.0
# sha512 integrity (from the npm registry) of the @openai/codex@${CODEX_VERSION} tarball.
# Bump it together with CODEX_VERSION; a mismatch fails the build.
ARG CODEX_INTEGRITY=sha512-1FSQgbTIKAdTub5Ln6z36NT4eXDmBRkinfigzycbgn9yLZdJ3UdkQZqr0N7jnl8/D1xxT/Pz3Fl2l7S2dmRaFA==
RUN --mount=type=cache,target=/root/.npm \
    npm pack --silent --pack-destination /tmp "@openai/codex@${CODEX_VERSION}" \
    && CODEX_TGZ="/tmp/openai-codex-${CODEX_VERSION}.tgz" \
    && INTEGRITY="$CODEX_INTEGRITY" CODEX_TGZ="$CODEX_TGZ" node -e ' \
      const { createHash } = require("node:crypto"); const { readFileSync } = require("node:fs"); \
      const actual = "sha512-" + createHash("sha512").update(readFileSync(process.env.CODEX_TGZ)).digest("base64"); \
      if (actual !== process.env.INTEGRITY) { console.error("Codex tarball integrity mismatch"); process.exit(1); }' \
    && npm install --global --prefix /out/usr/local --no-audit --no-fund --no-update-notifier "$CODEX_TGZ" \
    && rm "$CODEX_TGZ"

FROM ${NODE_IMAGE}
LABEL org.opencontainers.image.source="https://github.com/syntaxbube/t3-code-docker-container" \
      org.opencontainers.image.title="T3 Code for Umbrel" \
      org.opencontainers.image.licenses="MIT AND Apache-2.0"
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    rm -f /etc/apt/apt.conf.d/docker-clean \
    && apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates=20230311+deb12u1 curl=7.88.1-10+deb12u15 git=1:2.39.5-0+deb12u3 \
    openssh-client=1:9.2p1-2+deb12u10 ripgrep=13.0.0-4+b2 python3=3.11.2-1+b1 \
    make=4.3-4.1 g++=4:12.2.0-3 libatomic1=12.2.0-14+deb12u1 libsecret-1-0=0.20.5-3 \
    procps=2:4.0.2-3 libnss3=2:3.87.1-1+deb12u2 libglib2.0-0=2.74.6-2+deb12u9 \
    libatk1.0-0=2.46.0-5 libatk-bridge2.0-0=2.46.0-5 libatspi2.0-0=2.46.0-5 \
    libdbus-1-3=1.14.10-1~deb12u1 libx11-6=2:1.8.4-2+deb12u2 libxcb1=1.15-1 \
    libxcomposite1=1:0.4.5-1 libxdamage1=1:1.1.6-1 libxext6=2:1.3.4-1+b1 \
    libxfixes3=1:6.0.0-2 libxrandr2=2:1.5.2-2+b1 libxkbcommon0=1.5.0-1 \
    libgbm1=22.3.6-1+deb12u2 libasound2=1.2.8-1+b1 libexpat1=2.5.0-1+deb12u2 \
    fontconfig=2.14.1-4 fonts-liberation=1:1.07.4-11
# The libraries and fonts after procps are what `t3 browser setup` would install for T3
# Code's built-in browser; the app runs unprivileged, so it cannot install them itself. T3
# downloads the browser (headless Chrome) on first use. Chrome's own sandbox needs user
# namespaces, which Docker's default seccomp profile denies, so it is turned off and the
# container is the isolation boundary.
ENV T3CODE_SERVER_BROWSER_SANDBOX=0
# Claude Code is proprietary (Anthropic, all rights reserved) and is deliberately NOT
# bundled in this image. On first start it is downloaded from npm into the user's own
# persistent home (see container/claude-install.mjs), so each user obtains it from
# Anthropic directly under their own terms. Set T3_INSTALL_CLAUDE_CODE=0 to disable.
# T3 Code itself is downloaded on first start too (see the t3 stage above).
COPY --from=codex /out/ /
COPY --from=cloudflared /out/cloudflared /usr/local/bin/cloudflared
ENV T3CODE_CLOUDFLARED_PATH=/usr/local/bin/cloudflared
COPY --from=t3 /out/ /
RUN ln -s /home/node/.t3-app/current/t3 /usr/local/bin/t3
COPY --chown=root:root LICENSE THIRD_PARTY_NOTICES.md licenses/ /usr/share/licenses/t3-umbrel/
COPY --chown=root:root container/ /opt/umbrel/
ENV HOME=/home/node T3CODE_HOME=/home/node/.t3 \
    T3_CLAUDE_CODE_VERSION=2.1.319 \
    PATH=/home/node/.claude-cli/node_modules/.bin:$PATH
USER 1000:1000
WORKDIR /home/node
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=15m --retries=3 \
    CMD curl --fail --silent --max-time 4 http://127.0.0.1:8080/.well-known/t3/environment >/dev/null || exit 1
CMD ["node", "/opt/umbrel/start.mjs"]
