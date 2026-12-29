#!/usr/bin/env bash
# prerequisites.sh: check system dependencies for the Pi 5 + AI HAT+ 2 setup.
#
# Run as a regular user. This script only reads/probes; it does not install
# anything and never requires sudo. Install missing packages yourself with
# `sudo apt install ...` (Raspberry Pi OS / Debian).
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

HAILORTCLI="${HAILORTCLI:-hailortcli}"

fail=0
check() {
  if command -v "$1" >/dev/null 2>&1; then
    echo "OK:   $1 found at $(command -v "$1")"
  else
    echo "MISS: $1 not found. Install it (see Prerequisites in scripts/README.md)."
    fail=1
  fi
}

echo "== Required system packages =="
check python3
check cmake
check git
check make
check gcc
check sha256sum

echo
echo "== HailoRT tooling =="
if command -v "$HAILORTCLI" >/dev/null 2>&1; then
  echo "OK:   $HAILORTCLI found at $(command -v "$HAILORTCLI")"
else
  echo "MISS: $HAILORTCLI not found. Build or install HailoRT first (scripts/build-hailort.sh)."
  fail=1
fi

echo
if [[ $fail -ne 0 ]]; then
  echo "Some prerequisites are missing. Install them, then re-run this script."
  exit 1
fi
echo "All prerequisites present."
