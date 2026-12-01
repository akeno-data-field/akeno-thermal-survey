#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
echo 'Stop any previous thermal-camera process/service first.'
timeout 90 .venv/bin/python scripts/probe_sensor.py "$@"
