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
      org.opencontainers.image.description="hermes-workflows CI: python 3.14, node 22, uv, gh, hermes-agent at HERMES_PIN"

RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates curl procps libstdc++6 gh \
 && rm -rf /var/lib/apt/lists/* \
 && ln -s /usr/local/bin/python3 /usr/bin/python3

COPY --from=node /usr/local/bin/node /usr/local/bin/node

RUN test -n "$HERMES_PIN" \
 && python -m pip install -q --no-cache-dir uv \
 && git clone -q --filter=blob:none https://github.com/NousResearch/hermes-agent /tmp/hermes-agent \
 && git -C /tmp/hermes-agent checkout -q "$HERMES_PIN" \
 && printf 'Pillow==13.0.0\n' > /tmp/hermes-pin-overrides.txt \
 && uv pip install --system -e /tmp/hermes-agent --override /tmp/hermes-pin-overrides.txt \
 && hermes --version \
 && node --version \
 && gh --version

ENV HWCI_HERMES_PIN=$HERMES_PIN
