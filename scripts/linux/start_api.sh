#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
uvicorn tinysa.api:app --host 0.0.0.0 --port 9502
