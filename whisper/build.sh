#!/bin/sh
# Builds whisper.cpp's whisper-cli into src/cribe/bin/, next to the capture helper:
# one static program with Metal built in, so Cribe.app needs no Homebrew. Cribe
# still prefers a whisper-cli on the PATH or from Homebrew when there is one.
set -eu
TAG=v1.9.6
COMMIT=96ec4d9823e9d0211944172da35f9f29134af990
here="$(cd "$(dirname "$0")" && pwd)"
out="$here/../src/cribe/bin"
stamp="$out/whisper-cli.version"
if [ -x "$out/whisper-cli" ] && [ "$(cat "$stamp" 2>/dev/null)" = "$COMMIT" ]; then
    echo "$out/whisper-cli (up to date)"
    exit 0
fi
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
git clone -q --depth 1 --branch "$TAG" https://github.com/ggml-org/whisper.cpp.git "$work/src"
if [ "$(git -C "$work/src" rev-parse HEAD)" != "$COMMIT" ]; then
    echo "whisper.cpp $TAG is not the expected commit $COMMIT" >&2
    exit 1
fi
cmake -S "$work/src" -B "$work/build" -DCMAKE_BUILD_TYPE=Release \
    -DBUILD_SHARED_LIBS=OFF -DGGML_METAL=ON -DGGML_METAL_EMBED_LIBRARY=ON -DGGML_NATIVE=OFF \
    -DWHISPER_BUILD_TESTS=OFF -DWHISPER_BUILD_SERVER=OFF -DCMAKE_OSX_DEPLOYMENT_TARGET=15.0 >/dev/null
cmake --build "$work/build" -j "$(sysctl -n hw.ncpu)" --target whisper-cli >/dev/null
mkdir -p "$out"
cp "$work/build/bin/whisper-cli" "$out/whisper-cli"
echo "$COMMIT" > "$stamp"
echo "$out/whisper-cli"
