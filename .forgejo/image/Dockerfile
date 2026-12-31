# hw-ci — the prebaked CI image for this repo's Forgejo Actions lane
# (.forgejo/workflows/ci.yml, est-mwm7b).
#
# GitHub's lanes spend ~81 s of every shard on setup-python, setup-node, the
# pinned-core clone and its install. Here that setup is a pure function of
# (HERMES_PIN, the two base digests), so it is baked once and every shard
# starts from it. The pin is read by the build job from
# .github/workflows/ci.yml (the one place HERMES_PIN is written), stamped into
# the image as HWCI_HERMES_PIN, and every CI job asserts the two still agree,
# so a re-pin without an image rebuild goes red instead of testing a stale core.
#
# Install shape mirrors ci.yml exactly: editable core at /tmp/hermes-agent,
# `uv pip install --system --override` with the Pillow==13.0.0 mirror.
# /usr/bin/python3 is linked to the image's python: eleven suite files spawn
# that exact path (a hosted ubuntu runner has it). gh is here for
# scripts/pr_tag_audit.py; node is the single binary copied
# from the official node image (the suite only runs `node`), which needs
# libstdc++6 on the slim base.
FROM node:22-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb AS node

FROM python:3.14-slim@sha256:f57c4c23b985d95deea5bc5249e2f9c8a512b4cc9d5d3fd31900cbd2f5f0a604

ARG HERMES_PIN
ARG VCS_REF=unknown
LABEL org.opencontainers.image.revision="$VCS_REF" \
      org.opencontainers.image.description="hermes-workflows CI: python 3.14, node 22, bun 1.5.0, uv, gh, hermes-agent at HERMES_PIN"

RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates curl procps libstdc++6 gh \
 && rm -rf /var/lib/apt/lists/* \
 && ln -s /usr/local/bin/python3 /usr/bin/python3

# One CI job = one Nomad batch alloc of this image (ops job forgejo-job,
# est-mwm7b): the alloc registers an ephemeral runner and runs
# `forgejo-runner one-job --handle` in host mode, so the job's steps execute
# HERE, inside Nomad-reserved CPU/memory, as the unprivileged `runner` user
# (uid 1000, like a hosted runner) -- no docker socket, no job container.
# The runner binary is checksum-pinned to the upstream release asset.
ARG FORGEJO_RUNNER_VERSION=13.2.1
ARG FORGEJO_RUNNER_SHA256=bb369fe1ecb50fdc983c0b1d993f19b0920df6e5864511892b3cdbf16d858b34
RUN curl -fsSL -o /usr/local/bin/forgejo-runner \
      "https://code.forgejo.org/forgejo/runner/releases/download/v${FORGEJO_RUNNER_VERSION}/forgejo-runner-${FORGEJO_RUNNER_VERSION}-linux-amd64" \
 && echo "${FORGEJO_RUNNER_SHA256}  /usr/local/bin/forgejo-runner" | sha256sum -c - \
 && chmod 0755 /usr/local/bin/forgejo-runner \
 && forgejo-runner --version \
 && useradd -m -u 1000 -s /bin/bash runner

COPY --from=node /usr/local/bin/node /usr/local/bin/node

# Bun 1.5.0, checksum-pinned to the upstream release zip. Nothing here runs
# bun: the image builder gives build steps no real /proc.
ARG BUN_VERSION=1.5.0
ARG BUN_SHA256=a88270d43012c3dd0bf41f1977af753851c383b179c889ae1dba822c43533b8e
RUN curl -fsSL -o /tmp/bun.zip \
      "https://github.com/oven-sh/bun/releases/download/bun-v${BUN_VERSION}/bun-linux-x64.zip" \
 && echo "${BUN_SHA256}  /tmp/bun.zip" | sha256sum -c - \
 && python -c "import zipfile; zipfile.ZipFile('/tmp/bun.zip').extract('bun-linux-x64/bun', '/tmp')" \
 && install -m 0755 /tmp/bun-linux-x64/bun /usr/local/bin/bun \
 && ln -s bun /usr/local/bin/bunx \
 && rm -rf /tmp/bun.zip /tmp/bun-linux-x64

RUN test -n "$HERMES_PIN" \
 && python -m pip install -q --no-cache-dir uv \
 && git clone -q --filter=blob:none https://github.com/NousResearch/hermes-agent /tmp/hermes-agent \
 && git -C /tmp/hermes-agent checkout -q "$HERMES_PIN" \
 && printf 'Pillow==13.0.0\n' > /tmp/hermes-pin-overrides.txt \
 && uv pip install --system -e /tmp/hermes-agent --override /tmp/hermes-pin-overrides.txt \
 && uv pip install --system httpx2 \
 && hermes --version \
 && node --version \
 && gh --version

# The pin also lands in a file: a host-mode job's steps get the runner's
# environment, not necessarily the image ENV, so CI reads the file.
RUN printf '%s\n' "$HERMES_PIN" > /etc/hwci-hermes-pin
ENV HWCI_HERMES_PIN=$HERMES_PIN
