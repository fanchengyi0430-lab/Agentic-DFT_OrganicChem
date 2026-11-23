#!/bin/sh
# macOS package installation uses the same second stage as Windows.
set -eu
case "$(uname -s)-$(uname -m)" in
    Darwin-arm64) platform=macos-arm64 ;;
    Darwin-x86_64) platform=macos-x64 ;;
    *) echo "This launcher requires macOS." >&2; exit 1 ;;
esac
bootstrap=$(CDPATH= cd -- "$(dirname -- "$0")/bootstrap" && pwd)
lock="$bootstrap/$platform.lock"
runtime="$bootstrap/runtime-$platform.json"
if [ ! -f "$lock" ] || [ ! -f "$runtime" ]; then
    echo "Installation requires a verified lock and runtime table for $platform. See bootstrap/LOCKS-TODO.md." >&2
    exit 1
fi
folder=$(/usr/bin/plutil -extract folder raw -o - "$runtime")
target=${AGENTDFT_RUNTIME_DIR:-"$HOME/.agentdft-runtime"}/$folder
pin=$(/usr/bin/plutil -extract sha256 raw -o - "$runtime")
if [ ! -f "$target/agentdft-runtime.json" ] || [ "$(/usr/bin/plutil -extract sha256 raw -o - "$target/agentdft-runtime.json")" != "$pin" ]; then
    echo "The verified runtime for $platform is required at $target." >&2
    exit 1
fi
exec "$target/python/bin/python3" -I -B "$bootstrap/install.py" --runtime "$runtime" --lock "$lock" "$@"
