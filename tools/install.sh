#!/bin/sh
set -eu

REPO="picasso250/dopant"
INSTALL_DIR="${DOPANT_HOME:-$HOME/.dopant}"
VERSION="${DOPANT_VERSION:-latest}"

OS="$(uname -s)"
ARCH="$(uname -m)"

if [ "$OS" != "Linux" ]; then
    echo "dopant: install.sh currently supports Linux x86_64 only (detected: $OS $ARCH)." >&2
    echo "dopant: Windows users can run tools/install.ps1; macOS/ARM64 backends are not yet implemented." >&2
    exit 1
fi

case "$ARCH" in
    x86_64|amd64) ;;
    *)
        echo "dopant: unsupported architecture '$ARCH' (only x86_64 is supported)." >&2
        exit 1
        ;;
esac

if [ "$VERSION" = "latest" ]; then
    BASE_URL="https://github.com/$REPO/releases/latest/download"
else
    BASE_URL="https://github.com/$REPO/releases/download/$VERSION"
fi

ARCHIVE="dopant-linux-amd64.tar.gz"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT INT TERM

echo "Downloading $ARCHIVE ($VERSION)..."
curl -fsSL "$BASE_URL/$ARCHIVE" -o "$TMP_DIR/$ARCHIVE"
curl -fsSL "$BASE_URL/SHA256SUMS" -o "$TMP_DIR/SHA256SUMS"

if command -v sha256sum >/dev/null 2>&1; then
    (
        cd "$TMP_DIR"
        grep "  $ARCHIVE\$" SHA256SUMS | sha256sum -c -
    )
else
    echo "dopant: warning: sha256sum not found, skipping checksum verification" >&2
fi

rm -rf "$INSTALL_DIR"
mkdir -p "$INSTALL_DIR"
tar -xzf "$TMP_DIR/$ARCHIVE" -C "$INSTALL_DIR"
chmod +x "$INSTALL_DIR/dopant"

if [ -d "$HOME/.local/bin" ] && [ -w "$HOME/.local/bin" ]; then
    ln -sf "$INSTALL_DIR/dopant" "$HOME/.local/bin/dopant"
    echo "Installed Dopant to $INSTALL_DIR and linked $HOME/.local/bin/dopant"
else
    echo "Installed Dopant to $INSTALL_DIR"
fi

case ":${PATH:-}:" in
    *":$INSTALL_DIR:"*) ;;
    *":$HOME/.local/bin:"*)
        if [ ! -L "$HOME/.local/bin/dopant" ]; then
            echo "Add Dopant to your PATH:"
            echo "  export PATH=\"$INSTALL_DIR:\$PATH\""
        fi
        ;;
    *)
        echo "Add Dopant to your PATH:"
        echo "  export PATH=\"$INSTALL_DIR:\$PATH\""
        ;;
esac

echo "Verify with: $INSTALL_DIR/dopant doc std"
