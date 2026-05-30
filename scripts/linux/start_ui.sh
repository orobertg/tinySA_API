#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."

export PYTHONPATH="$PWD"

streamlit run tinysa/ui.py --server.port 9501 --server.address 0.0.0.0
