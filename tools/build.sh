#!/bin/sh
# Build bin/Release/velviz. VELVIZ_TOOLCHAIN may name a folder holding usr/bin/gcc.
set -eu
cd "$(dirname "$0")/.."
toolchain=${VELVIZ_TOOLCHAIN:-/home/human/local/velviz-toolchain}
[ -d "$toolchain/usr/bin" ] && PATH="$toolchain/usr/bin:$PATH" && export PATH
sh tests/chart.sh
make config=release_x64
