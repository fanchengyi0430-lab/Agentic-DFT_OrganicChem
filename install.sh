#!/bin/sh
set -eu
platform="$(uname -s)-$(uname -m)"
# Test-only platform override for offline runs with a stand-in archive.
if [ "${AGENTDFT_TEST_MODE:-}" = 1 ]; then platform=${AGENTDFT_TEST_UNAME:-$platform}; fi

fail() { printf '%s\n' "$*" >&2; exit 1; }
usage='Usage: install.sh [--from DIR] [--dry-run]'
dry=0
wheels=
while [ "$#" -gt 0 ]; do
    case "$1" in
        --dry-run) dry=1 ;;
        --from)
            [ "$#" -ge 2 ] && [ -n "$2" ] || fail "$usage"
            case "$2" in --*) fail "$usage" ;; /*) wheels=$2 ;; *) wheels=$PWD/$2 ;; esac
            shift ;;
        *) fail "$usage" ;;
    esac
    shift
done
if [ "$dry" = 0 ]; then
    echo 'Note: this installer has been prepared for Apple silicon Macs but has not yet been run on one by its authors. If a step fails, the message says which one; please report it.'
fi
case "$platform" in
    Darwin-arm64) ;;
    Darwin-x86_64) fail 'This version supports Apple silicon Macs only: the structure toolkit it pins (RDKit 2026.9.1) is not published for Intel Macs.' ;;
    *) fail 'This launcher requires macOS.' ;;
esac

root=$(CDPATH= cd -P "$(dirname "$0")" && pwd)
runtime=$root/bootstrap/runtime-macos-arm64.json
lock=$root/bootstrap/macos-arm64.lock
[ -f "$runtime" ] && [ -f "$lock" ] || fail 'The macOS runtime table and wheel lock are required.'
# The pin and installer markers have plain string values on a single line per field.
field() { sed -n 's/.*"'"$1"'"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$2"; }
matches_marker() {
    [ -f "$1" ] || return 1
    # A truncated marker can still contain both fields. Check the plain-string object first.
    pair='"[^"\\]*"[[:space:]]*:[[:space:]]*"[^"\\]*"'
    tr '\n' ' ' < "$1" | grep -Eq "^[[:space:]]*[{][[:space:]]*$pair([[:space:]]*,[[:space:]]*$pair)*[[:space:]]*[}][[:space:]]*$" &&
        [ "$(field "$2" "$1")" = "$3" ] && [ "$(field "$4" "$1")" = "$5" ]
}
checksum() {
    if command -v shasum >/dev/null 2>&1; then
        sum=$(shasum -a 256 < "$1") || return 1
    else
        sum=$(sha256sum < "$1") || return 1
    fi
    printf '%s\n' "${sum%% *}"
}
base=${AGENTDFT_RUNTIME_DIR:-"$HOME/.agentdft-runtime"}
case "$base" in /*) ;; *) base=$PWD/$base ;; esac
folder=$(field folder "$runtime")
file=$(field file "$runtime")
pin=$(field sha256 "$runtime")
url=$(field url "$runtime")
download=$(field download_folder "$runtime")
[ -n "$folder" ] && [ -n "$file" ] && [ -n "$pin" ] && [ -n "$url" ] && [ -n "$download" ] || fail 'Incomplete runtime table.'
target=$base/$folder
python=$target/python/bin/python3
marker=agentdft-runtime.json
cache=$base/$download
archive=$cache/$file
if [ -e "$target" ] || [ -L "$target" ]; then
    saved=$target/$marker
    matches_marker "$saved" file "$file" sha256 "$pin" && [ -f "$python" ] ||
        fail "The runtime at $target is incomplete or belongs to another installation. Move or delete it before installing."
    echo "Reuse the verified runtime at $target."
else
    work=$base/.install-$$.partial
    if [ "$dry" = 0 ]; then
        mkdir -p "$cache"
        work=$(mktemp -d "$base/.install.XXXXXXXX")
        trap 'rm -rf "$work"' 0
        trap 'exit 1' HUP INT TERM
    fi
    stage=$work/$folder.partial
    if [ -f "$archive" ] && [ "$(checksum "$archive")" = "$pin" ]; then
        echo "Reuse the verified archive at $archive."
    else
        partial=$cache/${work##*/}.partial
        if [ "$dry" = 0 ]; then
            (set -C; : > "$partial") || fail "Could not create $partial."
            trap 'rm -f "$partial"; rm -rf "$work"' 0
        fi
        if [ -n "$wheels" ]; then
            echo "Copy $wheels/$file to $partial."
            if [ "$dry" = 0 ]; then cp "$wheels/$file" "$partial"; fi
        else
            echo "Download $url to $partial."
            if [ "$dry" = 0 ]; then
                /usr/bin/curl --fail --location --proto '=https' --tlsv1.2 --output "$partial" "$url" ||
                    fail 'The download failed. Run the installer again to retry.'
            fi
        fi
        echo "Verify SHA-256 $pin and rename the download to $archive."
        if [ "$dry" = 0 ]; then
            [ "$(checksum "$partial")" = "$pin" ] || fail "The checksum does not match for $file. Obtain a fresh copy."
            mv -f "$partial" "$archive"
            trap 'rm -rf "$work"' 0
        fi
    fi
    echo "Unpack $archive into $stage."
    echo "Write $stage/$marker and rename the folder to $target."
    if [ "$dry" = 0 ]; then
        mkdir "$stage"
        tar -xzf "$archive" -C "$stage" && [ -f "$stage/python/bin/python3" ] ||
            fail "Could not unpack the interpreter in $stage. Run the installer again to retry."
        printf '{\n  "file": "%s",\n  "sha256": "%s"\n}\n' "$file" "$pin" > "$stage/$marker"
        # mv to the parent so a concurrent install cannot nest our stage in the target.
        mv "$stage" "$work/$folder"
        mv "$work/$folder" "$base/"
    fi
fi

venv=$root/.venv
set -- -I -B "$root/bootstrap/install.py" --runtime "$runtime" --lock "$lock"
if [ -n "$wheels" ]; then set -- "$@" --from "$wheels"; fi
if [ "$dry" = 1 ]; then set -- "$@" --dry-run; fi
if [ "$dry" = 1 ] && [ ! -f "$python" ]; then
    echo "Run \"$python\" -I -B \"$root/bootstrap/install.py\" with the lock $lock."
    if [ -e "$venv" ] || [ -L "$venv" ]; then
        saved=$venv/agentdft-env.json
        matches_marker "$saved" runtime_sha256 "$pin" lock_sha256 "$(checksum "$lock")" && [ -f "$venv/bin/python" ] ||
            fail "The environment at $venv is incomplete or belongs to another installation. Move or delete it before installing."
        echo "Check imports with $venv/bin/python and reuse $venv."
    else
        stage=$root/.venv-$$.partial
        echo "Create the environment with \"$python\" -m venv \"$stage\"."
        echo "Run \"$stage/bin/python\" -m pip install --no-deps --only-binary :all: --require-hashes -r \"$lock\"${wheels:+ --no-index --find-links \"$wheels\"}."
        echo "Check imports of rdkit, numpy and matplotlib and run \"$stage/bin/python\" \"$root/dft\" --help."
        echo "Write $stage/agentdft-env.json and rename the folder to $venv."
    fi
else
    "$python" "$@"
fi
echo "Make $root/dft executable."
if [ "$dry" = 0 ]; then chmod +x "$root/dft"; fi
echo 'From the checkout, run ./dft site onboard, then ./dft agent configure. Use --help for their arguments.'
