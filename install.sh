#!/usr/bin/env bash
set -euo pipefail

# One fixed release with its checksum; tools/package_release.py updates the checksum.
VERSION="v0.1.2"
RELEASE_SHA256="b5d1adf39cc0ad43c00e247845f1d37d100e4ce53fac4072c3fe4339e19978aa"
ARCHIVE_URL="https://github.com/faustyna77/esp32_mqtt-agent-harness/releases/download/$VERSION/esp32-agent-harness.zip"
INSTALL_ROOT="${ESP32_AGENT_HOME:-$HOME/.esp32-agent}"
BIN_DIR="${ESP32_AGENT_BIN_DIR:-$HOME/.local/bin}"
PYTHON_BIN="${PYTHON_BIN:-}"

say() { printf '%s\n' "[esp32-agent] $*"; }
fail() { printf '%s\n' "[esp32-agent] ERROR: $*" >&2; exit 1; }

[ "${BASH_VERSION:-}" ] || fail "This installer requires bash."
command -v curl >/dev/null 2>&1 || fail "curl is required."

if [ -z "$PYTHON_BIN" ]; then
    for candidate in python3.12 python3.11 python3.10 python3; do
        if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -I -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
            PYTHON_BIN="$(command -v "$candidate")"
            break
        fi
    done
fi
[ -n "$PYTHON_BIN" ] || fail "Python 3.10 or newer is required. Set PYTHON_BIN to its path."

TMP_DIR="$(mktemp -d 2>/dev/null || mktemp -d -t esp32-agent)"
cleanup() { rm -rf "$TMP_DIR"; }
trap cleanup EXIT

ARCHIVE="$TMP_DIR/release.zip"
say "Downloading ESP32 Agent $VERSION"
curl --fail --location --silent --show-error --retry 3 --proto '=https' --proto-redir '=https' \
    "$ARCHIVE_URL" -o "$ARCHIVE"
"$PYTHON_BIN" -I -c 'import hashlib, sys; sys.exit(hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest() != sys.argv[2])' \
    "$ARCHIVE" "$RELEASE_SHA256" || fail "Checksum mismatch, nothing was installed."

"$PYTHON_BIN" -I -m zipfile -e "$ARCHIVE" "$TMP_DIR"
SOURCE_DIR="$(find "$TMP_DIR" -mindepth 1 -maxdepth 1 -type d -name '*esp32*' -print -quit)"
[ -n "$SOURCE_DIR" ] || fail "Downloaded archive has an unexpected layout."

# An update must not delete the user's configuration, sessions or firmware.
for item in agent/.env include/secrets.h .sessions firmware; do
    if [ -e "$INSTALL_ROOT/$item" ]; then
        mkdir -p "$SOURCE_DIR/$(dirname "$item")"
        cp -pR "$INSTALL_ROOT/$item" "$SOURCE_DIR/$(dirname "$item")/"
    fi
done
rm -rf "$INSTALL_ROOT"
mkdir -p "$INSTALL_ROOT" "$BIN_DIR"
cp -pR "$SOURCE_DIR"/. "$INSTALL_ROOT"/

say "Creating isolated Python environment"
"$PYTHON_BIN" -I -m venv "$INSTALL_ROOT/.venv"
"$INSTALL_ROOT/.venv/bin/python" -I -m pip install --upgrade pip >/dev/null
"$INSTALL_ROOT/.venv/bin/python" -I -m pip install -r "$INSTALL_ROOT/agent/requirements.txt"

cat > "$BIN_DIR/esp32-agent" <<EOF
#!/usr/bin/env bash
set -euo pipefail
exec "$INSTALL_ROOT/.venv/bin/python" "$INSTALL_ROOT/esp32_agent.py" "\$@"
EOF
chmod 755 "$BIN_DIR/esp32-agent"

# macOS: a clickable application that opens the desktop window.
if [ "$(uname -s)" = "Darwin" ]; then
    APP="${ESP32_AGENT_APP_DIR:-$HOME/Applications}/ESP32 Agent.app"
    mkdir -p "$APP/Contents/MacOS"
    cat > "$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleName</key><string>ESP32 Agent</string>
<key>CFBundleIdentifier</key><string>local.esp32-agent.desktop</string>
<key>CFBundleExecutable</key><string>esp32-agent-desktop</string>
<key>CFBundlePackageType</key><string>APPL</string>
</dict></plist>
PLIST
    cat > "$APP/Contents/MacOS/esp32-agent-desktop" <<LAUNCHER
#!/usr/bin/env bash
exec "$INSTALL_ROOT/.venv/bin/python" "$INSTALL_ROOT/agent/desktop.py"
LAUNCHER
    chmod 755 "$APP/Contents/MacOS/esp32-agent-desktop"
    say "Desktop app: $APP"
fi

say "Installed to $INSTALL_ROOT"
say "Command: $BIN_DIR/esp32-agent"
say "Next: connect the ESP32 by USB and run '$BIN_DIR/esp32-agent'"
case ":${PATH}:" in
    *":$BIN_DIR:"*) ;;
    *) say "Add $BIN_DIR to PATH to call esp32-agent directly." ;;
esac
