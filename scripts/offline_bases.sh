#!/bin/bash
# Only for machines that cannot reach Docker Hub. x86_64 only.
# Gets the official Alpine and Debian root filesystems from their GitHub
# repositories, and makes builder images from this machine's node, python3 and go.
set -euo pipefail
cd "$(dirname "$0")/.."; mkdir -p .offline; cd .offline
get() { # repo branch path
  [ -d "$2" ] || git clone -q --depth 1 --filter=blob:none --no-checkout -b "$2" "https://github.com/$1" "$2"
  git -C "$2" show "HEAD:$3"
}
P='ENV PATH=/usr/local/go/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin'
A=$(get alpinelinux/docker-alpine v3.20 x86_64/Dockerfile | grep -o 'alpine-minirootfs-[^ ]*gz')
get alpinelinux/docker-alpine v3.20 "x86_64/$A" | docker import -c "$P" - alpine:3.20
get debuerreotype/docker-debian-artifacts dist-amd64 bookworm/slim/oci/blobs/rootfs.tar.gz | docker import -c "$P" - debian:12-slim
get debuerreotype/docker-debian-artifacts dist-amd64 trixie/slim/oci/blobs/rootfs.tar.gz | docker import -c "$P" - debian:13-slim

rm -rf tools; mkdir -p tools/usr/local/{bin,lib}
cp "$(readlink -f "$(command -v node)")" tools/usr/local/bin/node
PY=$(readlink -f "$(command -v python3)"); LIB=$(python3 -c 'import sysconfig; print(sysconfig.get_path("stdlib"))')
cp "$PY" tools/usr/local/bin/python3
tar -C "$(dirname "$LIB")" --exclude=site-packages --exclude=dist-packages --exclude=test -c "$(basename "$LIB")" | tar -x -C tools/usr/local/lib
for f in "$PY" "$LIB"/lib-dynload/*.so; do ldd "$f"; done | grep -o '/[^ ]*' | sort -u |
  grep -vE 'ld-linux|/(libc|libm|libdl|libpthread|librt|libutil)\.so|stops-python' |
  xargs -I{} cp -Lf {} tools/usr/local/lib/
cp -aL "$(go env GOROOT)" tools/usr/local/go
printf 'FROM debian:13-slim\nCOPY usr /usr\nRUN ldconfig\n' > tools/Dockerfile
docker build -q -t matrix/builder:offline tools
echo '{"tasks":["alpine:3.20","debian:12-slim","debian:13-slim"],"node":"matrix/builder:offline","python":"matrix/builder:offline","go":"matrix/builder:offline","codex":"debian:12-slim"}' > bases.json
echo "Now run: export MATRIX_BASES=$PWD/bases.json"
