#!/bin/sh
# Install blood-dlp from GitHub releases.
#
#   curl -fsSL https://raw.githubusercontent.com/icmedev/blood-dlp/main/install.sh | sh
#
# Environment:
#   BLOOD_DLP_VERSION      Release tag to install (default: latest release)
#   BLOOD_DLP_INSTALL_DIR  Directory for the binary (default: $HOME/.local/bin)
#   BLOOD_DLP_BASE_URL     Download base URL (default: the project's release downloads)
#   GITHUB_TOKEN           Optional token for the GitHub API request
set -eu

repo="icmedev/blood-dlp"
base_url="${BLOOD_DLP_BASE_URL:-https://github.com/$repo/releases/download}"
install_dir="${BLOOD_DLP_INSTALL_DIR:-$HOME/.local/bin}"
version="${BLOOD_DLP_VERSION:-}"
tmp=""
staged=""

say() { printf '%s\n' "$*"; }
die() { printf 'install.sh: %s\n' "$*" >&2; exit 1; }
cleanup() { rm -rf "$tmp"; [ -z "$staged" ] || rm -f "$staged"; }
trap cleanup EXIT INT TERM HUP

fetch() {
    if command -v curl >/dev/null 2>&1; then
        if [ -n "${GITHUB_TOKEN:-}" ]; then
            curl -fsSL -H "Authorization: Bearer $GITHUB_TOKEN" "$1" -o "$2"
        else
            curl -fsSL "$1" -o "$2"
        fi
    elif command -v wget >/dev/null 2>&1; then
        wget -q -O "$2" "$1"
    else
        die "curl or wget is required"
    fi
}

os=$(uname -s)
arch=$(uname -m)
case "$os" in
    Linux) os_name=linux ;;
    Darwin) os_name=darwin ;;
    *) die "unsupported operating system: $os (blood-dlp ships binaries for Linux x86_64 and macOS arm64)" ;;
esac
case "$os_name:$arch" in
    linux:x86_64 | linux:amd64) asset=blood-dlp-linux-x86_64 ;;
    darwin:arm64) asset=blood-dlp-darwin-arm64 ;;
    *) die "unsupported platform: $os $arch (blood-dlp ships binaries for Linux x86_64 and macOS arm64)" ;;
esac

tmp=$(mktemp -d) || die "cannot create a temporary directory"

if [ -z "$version" ]; then
    fetch "https://api.github.com/repos/$repo/releases/latest" "$tmp/latest.json" ||
        die "could not fetch the latest release from GitHub; set BLOOD_DLP_VERSION to pin a tag"
    version=$(sed -n 's/.*"tag_name"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$tmp/latest.json" | head -n 1)
    [ -n "$version" ] || die "could not read the latest release tag from GitHub; set BLOOD_DLP_VERSION to pin a tag"
fi

url="$base_url/$version"
fetch "$url/$asset" "$tmp/$asset" || die "download failed: $url/$asset"
fetch "$url/SHA256SUMS.txt" "$tmp/SHA256SUMS.txt" || die "download failed: $url/SHA256SUMS.txt"

expected=$(awk -v a="$asset" '$2 == a { print $1; exit }' "$tmp/SHA256SUMS.txt")
[ -n "$expected" ] || die "no checksum for $asset in $url/SHA256SUMS.txt"
if command -v sha256sum >/dev/null 2>&1; then
    actual=$(sha256sum "$tmp/$asset" | awk '{print $1}')
elif command -v shasum >/dev/null 2>&1; then
    actual=$(shasum -a 256 "$tmp/$asset" | awk '{print $1}')
else
    die "sha256sum or shasum is required to verify the download"
fi
[ "$actual" = "$expected" ] || die "checksum mismatch for $asset (expected $expected, got $actual)"

mkdir -p "$install_dir" || die "cannot create $install_dir"
dest="$install_dir/blood-dlp"
staged="$install_dir/.blood-dlp.$$"
cp "$tmp/$asset" "$staged" || die "cannot write to $install_dir"
chmod 755 "$staged"
mv -f "$staged" "$dest" || die "cannot replace $dest"
staged=""

say "Installed blood-dlp $version to $dest"
case ":$PATH:" in
    *":$install_dir:"*) ;;
    *) say "Add $install_dir to your PATH: export PATH=\"$install_dir:\$PATH\"" ;;
esac
