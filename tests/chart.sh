#!/bin/sh
# Run from the repo root. Dead-section removal keeps graphics out of this test.
set -eu
binary=$(mktemp)
trap 'rm -f "$binary"' EXIT
"${CC:-gcc}" -std=c17 -Wall -Wextra -Werror -ffunction-sections -fdata-sections \
    -I src -I build/external/raylib-master/src tests/chart.c src/race.c src/view.c src/xaxis.c \
    -Wl,--gc-sections -lm -o "$binary"
"$binary"
