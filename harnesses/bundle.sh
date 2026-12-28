#!/bin/sh
# bundle.sh OUT ELF...   Copy every shared library the ELF files need, plus the
# dynamic loader, into OUT/lib. The harness then never uses the task's libc.
set -eu
out=$1; shift
mkdir -p "$out/lib"
for elf in "$@"; do ldd "$elf" 2>/dev/null || true; done |
  grep -o '/[^ ]*' | sort -u | while read -r lib; do
    cp -Ln "$lib" "$out/lib/" 2>/dev/null || true
  done
cd "$out/lib" && ln -sf ld-linux-*.so.* ld.so
