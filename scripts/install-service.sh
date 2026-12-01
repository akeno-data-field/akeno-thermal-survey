#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $EUID -ne 0 ]] || { echo 'Run as the normal service user.'; exit 1; }
ROOT=$(pwd -P)
USER_NAME=$(id -un)
[[ "$ROOT" =~ ^/[a-zA-Z0-9_./-]+$ && "$USER_NAME" =~ ^[a-zA-Z0-9_-]+$ ]] || { echo 'Use a path and user without whitespace or special characters.'; exit 1; }
[[ -x .venv/bin/python ]] || { echo 'Run scripts/setup_runtime.py first.'; exit 1; }
if [[ $(systemctl show akeno-thermal.service -p LoadState --value) != not-found ]] || [[ -d /etc/systemd/system/akeno-thermal.service.d ]]; then
  echo 'Existing service or override found; refusing to replace it.'; exit 1
fi
AUTH=' --require-auth'
SHUTDOWN=''
while [[ $# -gt 0 ]]; do
  case "$1" in
    --trusted-lan) AUTH=''; shift;;
    --allow-shutdown) SHUTDOWN=' --allow-shutdown'; shift;;
    *) echo "Unknown option: $1"; exit 1;;
  esac
done
.venv/bin/python runtime_info.py >/dev/null
if [[ -n "$AUTH" ]]; then .venv/bin/python app.py --show-login; fi
UNIT=$(mktemp)
trap 'rm -f "$UNIT"' EXIT
cat > "$UNIT" <<EOF
[Unit]
Description=Akeno Thermal Survey (hardware mode)
After=network.target

[Service]
Type=simple
User=$USER_NAME
WorkingDirectory=$ROOT
ExecStart=$ROOT/.venv/bin/python $ROOT/app.py --host 0.0.0.0 --refresh 1$AUTH$SHUTDOWN
Environment=PYTHONUNBUFFERED=1
Environment=PYTHONNOUSERSITE=1
Restart=on-failure
RestartSec=5
TimeoutStopSec=30
UMask=0077

[Install]
WantedBy=multi-user.target
EOF
sudo install -m 0644 "$UNIT" /etc/systemd/system/akeno-thermal.service
sudo systemctl daemon-reload
sudo systemctl enable --now akeno-thermal.service
