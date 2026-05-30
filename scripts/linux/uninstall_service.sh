#!/usr/bin/env bash
# Remove the tinySA systemd service installed by setup.sh
# Usage: sudo bash scripts/linux/uninstall_service.sh [service-name]

set -euo pipefail

SERVICE_NAME="${1:-tinysa-api}"
UNIT_FILE="/etc/systemd/system/${SERVICE_NAME}.service"

if [[ $EUID -ne 0 ]]; then
    echo "Run with sudo:  sudo bash $0 [service-name]"
    exit 1
fi

if [[ ! -f "$UNIT_FILE" ]]; then
    echo "Service '$SERVICE_NAME' not found — nothing to remove."
    exit 0
fi

echo "Stopping  $SERVICE_NAME..."
systemctl stop    "$SERVICE_NAME" 2>/dev/null || true

echo "Disabling $SERVICE_NAME..."
systemctl disable "$SERVICE_NAME" 2>/dev/null || true

echo "Removing  $UNIT_FILE..."
rm -f "$UNIT_FILE"

systemctl daemon-reload
echo "Service '$SERVICE_NAME' removed."
