#!/bin/sh
# Builds the capture helper into src/cribe/bin/, where the Python package looks for it.
set -eu
here="$(cd "$(dirname "$0")" && pwd)"
out="$here/../src/cribe/bin"
mkdir -p "$out"
swiftc -O -swift-version 5 -target arm64-apple-macos15.0 \
    -Xlinker -sectcreate -Xlinker __TEXT -Xlinker __info_plist -Xlinker "$here/Info.plist" \
    -o "$out/cribe-capture" "$here/main.swift"
echo "$out/cribe-capture"
