# The real OpenAI Codex CLI, from its GitHub release. One static binary.
# To update: change the version and both checksums.
ARG BASE
FROM scratch AS download-amd64
ADD --checksum=sha256:5e71d014a798f154f0bf569f7b3b580b6506ddc3981fadbe8c7947c9bb8ea008 \
  https://github.com/openai/codex/releases/download/rust-v0.180.0/codex-x86_64-unknown-linux-musl.tar.gz /codex.tar.gz

FROM scratch AS download-arm64
ADD --checksum=sha256:4ed8e88d543f90fb5d695303f739f3ec50a515cf1d8cf04f6c24e3d5c9b7409c \
  https://github.com/openai/codex/releases/download/rust-v0.180.0/codex-aarch64-unknown-linux-musl.tar.gz /codex.tar.gz

ARG TARGETARCH
FROM download-${TARGETARCH} AS download

FROM ${BASE} AS app
COPY --from=download /codex.tar.gz /tmp/codex.tar.gz
RUN mkdir -p /opt/harness/codex && cd /opt/harness/codex \
 && tar -xzf /tmp/codex.tar.gz --no-same-owner && mv codex-* codex
COPY codex/harness.json /opt/harness/codex/

FROM scratch
COPY --link --from=app /opt/harness /opt/harness
