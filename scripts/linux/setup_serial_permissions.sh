#!/usr/bin/env bash
set -euo pipefail

USER="${1:-$USER}"

if [[ "$(uname)" != "Linux" ]]; then
    echo "This script is only needed on Linux. Exiting."
    exit 0
fi

if ! groups "$USER" | grep -qw dialout; then
    echo "Adding $USER to the dialout group..."
    sudo usermod -aG dialout "$USER"
    echo "Done. Log out and back in (or run 'newgrp dialout') for the change to take effect."
else
    echo "$USER is already in the dialout group. No changes needed."
fi
