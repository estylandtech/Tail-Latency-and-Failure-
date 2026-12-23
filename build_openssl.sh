#!/usr/bin/env bash
# Build OpenSSL 3.5.x from source into $PREFIX (default $HOME/opt/openssl-3.5).
# Resumable: re-run if interrupted. Records version and flags in $PREFIX/BUILD_INFO.txt.
set -euo pipefail
VER="${OPENSSL_VER:-3.5.10}"
PREFIX="${PREFIX:-$HOME/opt/openssl-$VER}"
SRC="${SRC:-$HOME/src}"
JOBS="${JOBS:-$(nproc)}"
mkdir -p "$SRC"; cd "$SRC"
[ -f "openssl-$VER.tar.gz" ] || curl -fL -o "openssl-$VER.tar.gz" \
  "https://github.com/openssl/openssl/releases/download/openssl-$VER/openssl-$VER.tar.gz"
[ -d "openssl-$VER" ] || tar xzf "openssl-$VER.tar.gz"
cd "openssl-$VER"
[ -f Makefile ] || ./Configure --prefix="$PREFIX" --libdir=lib no-docs no-tests
make -j"$JOBS" build_libs build_programs
make install_sw
{ echo "OpenSSL $VER"; echo "gcc: $(gcc --version | head -1)"; echo "configured: --prefix=$PREFIX no-docs no-tests"; date -u; } > "$PREFIX/BUILD_INFO.txt"
echo "installed to $PREFIX"
