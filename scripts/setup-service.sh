#!/usr/bin/env bash
# setup-service.sh: install the control plane systemd unit and nginx snippet.
#
# Copies the example unit/snippet into place with placeholder values that you
# edit for your machine. The unit runs the control plane as SYSTEMD_USER /
# SYSTEMD_GROUP from scripts/config.sh.
#
# Requires sudo for /etc/systemd/system and /etc/nginx installation.
#
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONFIG_FILE="${SCRIPT_DIR}/config.sh"
if [[ -f "$CONFIG_FILE" ]]; then
  # shellcheck disable=SC1090
  source "$CONFIG_FILE"
elif [[ -f "${SCRIPT_DIR}/config.example.sh" ]]; then
  # shellcheck disable=SC1091
  source "${SCRIPT_DIR}/config.example.sh"
fi

: "${CONTROL_PLANE_DIR:?set CONTROL_PLANE_DIR in scripts/config.sh}"
: "${WEB_PORT:?set WEB_PORT in scripts/config.sh}"
: "${GUARD_PORT:?set GUARD_PORT in scripts/config.sh}"
: "${UPSTREAM_PORT:?set UPSTREAM_PORT in scripts/config.sh}"
: "${SYSTEMD_USER:?set SYSTEMD_USER in scripts/config.sh}"
: "${SYSTEMD_GROUP:?set SYSTEMD_GROUP in scripts/config.sh}"

SYSTEMD_UNIT="deploy/systemd/rpi-hailo-control-plane.service.example"
NGINX_SNIPPET="deploy/nginx/example-site.conf.example"

if [[ ! -f "$SYSTEMD_UNIT" || ! -f "$NGINX_SNIPPET" ]]; then
  echo "Run this script from the repository root (deploy/ must be present)."
  exit 1
fi

echo "== Install systemd unit =="
sudo install -d -m0755 /etc/systemd/system
# Copy the example; the admin edits paths/user before enabling.
sudo cp "$SYSTEMD_UNIT" /etc/systemd/system/rpi-hailo-control-plane.service
echo "Wrote /etc/systemd/system/rpi-hailo-control-plane.service"
echo "Edit User/Group/WorkingDirectory and HAILORTCLI's versioned path to match your machine."
echo "Keep the checkout readable and grant the service user access to the Hailo device nodes."
echo "Runtime state is stored under /var/lib/rpi-hailo-control-plane via StateDirectory."
echo "Then run:"
echo "  sudo systemctl daemon-reload"
echo "  sudo systemctl enable --now rpi-hailo-control-plane.service"

echo
echo "== Install nginx snippet =="
echo "Include ${NGINX_SNIPPET} inside the server block that listens on 443,"
echo "then adjust the proxy_pass ports to match your config."
echo "No login gate is included. Add one before exposing write routes on a LAN."
