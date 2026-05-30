#!/usr/bin/env bash
# tinySA Linux Setup & Service Installer
#
# What this script does:
#   1. Checks Python 3.8+
#   2. Creates a Python virtual environment (.venv)
#   3. Installs pip dependencies from requirements.txt
#   4. Adds the current user to the dialout group (serial port access)
#   5. Creates log directory
#   6. Installs and starts a systemd service for the REST API
#
# Usage:
#   sudo bash scripts/linux/setup.sh [port]
#
# Examples:
#   sudo bash scripts/linux/setup.sh          # default port 9502
#   sudo bash scripts/linux/setup.sh 8080     # custom port

set -euo pipefail

# ── Config ───────────────────────────────────────────────────────────────────
PROJECT_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
SERVICE_NAME="tinysa-api"
API_PORT="${1:-9502}"
LOG_DIR="$PROJECT_ROOT/logs"
VENV_DIR="$PROJECT_ROOT/.venv"
UNIT_FILE="/etc/systemd/system/${SERVICE_NAME}.service"

# Determine the real (non-root) user who invoked sudo
if [[ -n "${SUDO_USER:-}" ]]; then
    REAL_USER="$SUDO_USER"
else
    REAL_USER="$USER"
fi
REAL_HOME=$(getent passwd "$REAL_USER" | cut -d: -f6)

# ── Guard: must be root ───────────────────────────────────────────────────────
if [[ $EUID -ne 0 ]]; then
    echo "Run with sudo:  sudo bash $0 [port]"
    exit 1
fi

if [[ "$(uname)" != "Linux" ]]; then
    echo "This script is Linux-only."
    exit 1
fi

# ── Header ────────────────────────────────────────────────────────────────────
echo ""
echo "======================================================="
echo "  tinySA API — Linux Setup"
echo "======================================================="
echo "  Project root : $PROJECT_ROOT"
echo "  Service name : $SERVICE_NAME"
echo "  API port     : $API_PORT"
echo "  Run as user  : $REAL_USER"
echo ""

# ── Step 1: Python version check ─────────────────────────────────────────────
echo "[ 1 / 5 ]  Checking Python version..."
PYTHON=$(command -v python3 || true)
if [[ -z "$PYTHON" ]]; then
    echo "  ERROR: python3 not found."
    echo "  Install with:  apt install python3 python3-pip python3-venv"
    exit 1
fi

PY_OK=$("$PYTHON" -c "import sys; print('ok' if sys.version_info >= (3, 8) else 'fail')")
PY_VER=$("$PYTHON" -c "import sys; print('.'.join(map(str, sys.version_info[:3])))")
if [[ "$PY_OK" != "ok" ]]; then
    echo "  ERROR: Python 3.8+ required. Found $PY_VER"
    exit 1
fi
echo "  Python $PY_VER — OK"

# ── Step 2: Virtual environment ───────────────────────────────────────────────
echo ""
echo "[ 2 / 5 ]  Setting up virtual environment..."
if [[ -d "$VENV_DIR" ]]; then
    echo "  .venv already exists — skipping creation."
else
    sudo -u "$REAL_USER" "$PYTHON" -m venv "$VENV_DIR"
    echo "  Created .venv at $VENV_DIR"
fi

VENV_PYTHON="$VENV_DIR/bin/python"
VENV_UVICORN="$VENV_DIR/bin/uvicorn"

# ── Step 3: Install dependencies ─────────────────────────────────────────────
echo ""
echo "[ 3 / 5 ]  Installing Python dependencies..."
sudo -u "$REAL_USER" "$VENV_PYTHON" -m pip install --quiet --upgrade pip
sudo -u "$REAL_USER" "$VENV_PYTHON" -m pip install --quiet -r "$PROJECT_ROOT/requirements.txt"
echo "  Dependencies installed."

# ── Step 4: Serial port permissions + log dir ─────────────────────────────────
echo ""
echo "[ 4 / 5 ]  Configuring serial port permissions and log directory..."

if groups "$REAL_USER" | grep -qw dialout; then
    echo "  $REAL_USER is already in the dialout group."
else
    usermod -aG dialout "$REAL_USER"
    echo "  Added $REAL_USER to the dialout group."
fi

mkdir -p "$LOG_DIR"
chown "$REAL_USER:$REAL_USER" "$LOG_DIR"
echo "  Log directory: $LOG_DIR"

# ── Step 5: systemd service ───────────────────────────────────────────────────
echo ""
echo "[ 5 / 5 ]  Installing systemd service '$SERVICE_NAME'..."

cat > "$UNIT_FILE" <<EOF
[Unit]
Description=tinySA REST API (port ${API_PORT})
After=network.target

[Service]
Type=simple
User=${REAL_USER}
Group=${REAL_USER}
SupplementaryGroups=dialout
WorkingDirectory=${PROJECT_ROOT}
ExecStart=${VENV_UVICORN} tinysa.api:app --host 0.0.0.0 --port ${API_PORT}
Restart=on-failure
RestartSec=5
StandardOutput=append:${LOG_DIR}/tinysa-api.log
StandardError=append:${LOG_DIR}/tinysa-api-error.log

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable "$SERVICE_NAME"
systemctl restart "$SERVICE_NAME"

sleep 2
STATUS=$(systemctl is-active "$SERVICE_NAME" 2>/dev/null || echo "unknown")

# ── Summary ───────────────────────────────────────────────────────────────────
echo ""
echo "======================================================="
if [[ "$STATUS" == "active" ]]; then
    echo "  Setup complete — service is running."
    echo ""
    echo "  API  :  http://localhost:${API_PORT}"
    echo "  Docs :  http://localhost:${API_PORT}/docs"
else
    echo "  Setup complete — service status: $STATUS"
    echo ""
    echo "  If the device is not plugged in yet, start once connected:"
    echo "    sudo systemctl start $SERVICE_NAME"
fi
echo ""
echo "  Manage the service:"
echo "    sudo systemctl status  $SERVICE_NAME"
echo "    sudo systemctl stop    $SERVICE_NAME"
echo "    sudo systemctl start   $SERVICE_NAME"
echo "    sudo systemctl restart $SERVICE_NAME"
echo "    sudo systemctl disable $SERVICE_NAME"
echo ""
echo "  View logs:"
echo "    journalctl -u $SERVICE_NAME -f"
echo "    tail -f $LOG_DIR/tinysa-api.log"
echo ""
echo "  To remove the service:"
echo "    sudo bash scripts/linux/uninstall_service.sh"
echo "======================================================="
echo ""
