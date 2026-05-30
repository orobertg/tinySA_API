#!/usr/bin/env bash
pkill -f "uvicorn tinysa.api:app" 2>/dev/null && echo "Stopped API." || echo "No API process found."
