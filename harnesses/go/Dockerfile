# A static binary: no runtime to share, so every version ships the whole file.
ARG BASE
FROM ${BASE} AS app
WORKDIR /src
# MOCK: 60 MB of random data, so that the binary is as large as a real agent CLI.
RUN head -c 60000000 /dev/urandom > asset.bin
COPY go/main.go go/go.mod ./
ARG VERSION=v1
RUN mkdir -p /opt/harness/go && CGO_ENABLED=0 GOFLAGS=-mod=mod go build \
      -ldflags "-X main.version=$VERSION" -o /opt/harness/go/agent .
COPY go/harness.json /opt/harness/go/

FROM scratch
COPY --link --from=app /opt/harness /opt/harness
