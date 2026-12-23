#!/bin/sh
# From WSL, build bin/Windows/velviz.exe with the gcc in C:\msys64. The Windows
# build draws and encodes on the graphics card. The Linux build is not touched.
set -eu
cd "$(dirname "$0")/.."
raylib=build/external/raylib-master/src
mkdir -p bin/Windows
echo "Building bin/Windows/velviz.exe. This takes a minute or two."
powershell.exe -NoProfile -Command '$env:PATH = "C:\msys64\ucrt64\bin;" + $env:PATH; gcc.exe' \
    -O2 -std=gnu17 -static -DNDEBUG -DPLATFORM_DESKTOP -DGRAPHICS_API_OPENGL_33 \
    -DSUPPORT_FILEFORMAT_JPG -Isrc -Iinclude "-I$raylib" "-I$raylib/external/glfw/include" \
    src/*.c "$raylib"/*.c -o bin/Windows/velviz.exe \
    -lopengl32 -lgdi32 -lwinmm -lshell32 -luser32 '; exit $LASTEXITCODE' </dev/null
chmod +x bin/Windows/velviz.exe
echo "Built bin/Windows/velviz.exe"
