#!/bin/sh
# Unverified bootstrap entry point. No downloads or environment changes.
set -eu
case "$(uname -s)-$(uname -m)" in
    Darwin-arm64) lock=macos-arm64.lock ;;
    Darwin-x86_64) lock=macos-x64.lock ;;
    *) echo "Unsupported platform for the planned macOS bootstrap." >&2; exit 1 ;;
esac
echo "Bootstrap not implemented (spec section 14). Required verified lock: $lock." >&2
echo "See bootstrap/LOCKS-TODO.md." >&2
exit 1
