#!/usr/bin/env bash
set -euo pipefail

REPO_URL="${ESP32_AGENT_REPO_URL:-https://github.com/faustyna77/esp32_mqtt-agent-harness.git}"
REF="${ESP32_AGENT_REF:-master}"
INSTALL_ROOT="${ESP32_AGENT_HOME:-$HOME/.esp32-agent}"
BIN_DIR="${ESP32_AGENT_BIN_DIR:-$HOME/.local/bin}"
PYTHON_BIN="${PYTHON_BIN:-}"

say() { printf '%s\n' "[esp32-agent] $*"; }
fail() { printf '%s\n' "[esp32-agent] ERROR: $*" >&2; exit 1; }

[ "${BASH_VERSION:-}" ] || fail "This installer requires bash."
command -v curl >/dev/null 2>&1 || fail "curl is required."
command -v tar >/dev/null 2>&1 || fail "tar is required."

if [ -z "$PYTHON_BIN" ]; then
    for candidate in python3.12 python3.11 python3.10 python3; do
        if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
            PYTHON_BIN="$(command -v "$candidate")"
            break
        fi
    done
fi
[ -n "$PYTHON_BIN" ] || fail "Python 3.10 or newer is required. Set PYTHON_BIN to its path."

TMP_DIR="$(mktemp -d 2>/dev/null || mktemp -d -t esp32-agent)"
cleanup() { rm -rf "$TMP_DIR"; }
trap cleanup EXIT

ARCHIVE="$TMP_DIR/source.tar.gz"
say "Downloading ESP32 Agent source"
curl --fail --location --silent --show-error --retry 3 \
    "${REPO_URL%/}/archive/${REF}.tar.gz" -o "$ARCHIVE"

rm -rf "$INSTALL_ROOT"
mkdir -p "$INSTALL_ROOT" "$BIN_DIR"
tar -xzf "$ARCHIVE" -C "$TMP_DIR"
SOURCE_DIR="$(find "$TMP_DIR" -mindepth 1 -maxdepth 1 -type d -name '*esp32*' -print -quit)"
[ -n "$SOURCE_DIR" ] || fail "Downloaded archive has an unexpected layout."
cp -R "$SOURCE_DIR"/. "$INSTALL_ROOT"/

say "Creating isolated Python environment"
"$PYTHON_BIN" -m venv "$INSTALL_ROOT/.venv"
"$INSTALL_ROOT/.venv/bin/python" -m pip install --upgrade pip >/dev/null
"$INSTALL_ROOT/.venv/bin/python" -m pip install -r "$INSTALL_ROOT/agent/requirements.txt"

cat > "$BIN_DIR/esp32-agent" <<EOF
#!/usr/bin/env bash
set -euo pipefail
exec "$INSTALL_ROOT/.venv/bin/python" "$INSTALL_ROOT/esp32_agent.py" "\$@"
EOF
chmod 755 "$BIN_DIR/esp32-agent"

say "Installed to $INSTALL_ROOT"
say "Command: $BIN_DIR/esp32-agent"
say "Next: run '$BIN_DIR/esp32-agent --doctor' or '$INSTALL_ROOT/.venv/bin/python $INSTALL_ROOT/configure.py --firmware'"
case ":${PATH}:" in
    *":$BIN_DIR:"*) ;;
    *) say "Add $BIN_DIR to PATH to call esp32-agent directly." ;;
esac
