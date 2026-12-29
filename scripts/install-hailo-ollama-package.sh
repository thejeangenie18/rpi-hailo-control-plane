#!/usr/bin/env bash
# install-hailo-ollama-package.sh: install hailo-ollama from a staged .deb.
#
# This is the recommended install path. Download the .deb yourself (do not
# script unattended downloads), verify its SHA-256, then point
# HAILO_OLLAMA_PKG at it in scripts/config.sh and run this script.
#
# Installation into the versioned prefix uses sudo. A PATH symlink is created
# only after a smoke test passes (see scripts/smoke-test.sh).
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

: "${HAILO_OLLAMA_VERSION:?set HAILO_OLLAMA_VERSION in scripts/config.sh}"
: "${HAILO_OLLAMA_INSTALL_PREFIX:?set HAILO_OLLAMA_INSTALL_PREFIX in scripts/config.sh}"
HAILO_OLLAMA_PKG="${HAILO_OLLAMA_PKG:-}"

if [[ -z "$HAILO_OLLAMA_PKG" || ! -f "$HAILO_OLLAMA_PKG" ]]; then
  echo "HAILO_OLLAMA_PKG is not set or the file does not exist: ${HAILO_OLLAMA_PKG}"
  echo "Download the hailo-ollama .deb yourself, place it on this Pi, and set"
  echo "HAILO_OLLAMA_PKG in scripts/config.sh to its path."
  exit 1
fi

echo "== Install hailo-ollama from package =="
echo "Package: ${HAILO_OLLAMA_PKG}"
echo "Install to: ${HAILO_OLLAMA_INSTALL_PREFIX}"

# Stage into a fresh empty directory (untrusted extracted artifact).
STAGE_DIR="$(mktemp -d "${TMPDIR:-/tmp}/hailo-ollama-package.XXXXXX")"
cleanup() { rm -rf "$STAGE_DIR"; }
trap cleanup EXIT

echo "Extracting to ${STAGE_DIR} ..."
dpkg-deb --extract "$HAILO_OLLAMA_PKG" "$STAGE_DIR"

if [[ ! -x "$STAGE_DIR/usr/bin/hailo-ollama" ]]; then
  echo "Staged package does not contain an executable usr/bin/hailo-ollama"
  exit 1
fi

sudo install -d -m0755 "${HAILO_OLLAMA_INSTALL_PREFIX}/bin"
sudo install -m0755 "$STAGE_DIR/usr/bin/hailo-ollama" "${HAILO_OLLAMA_INSTALL_PREFIX}/bin/"

if [[ -d "$STAGE_DIR/usr/share/hailo-ollama/models/manifests" ]]; then
  sudo install -d -m0755 "${HAILO_OLLAMA_INSTALL_PREFIX}/share/hailo-ollama/models"
  sudo cp -r --no-dereference "$STAGE_DIR/usr/share/hailo-ollama/models/manifests" \
    "${HAILO_OLLAMA_INSTALL_PREFIX}/share/hailo-ollama/models/"
  sudo chown -R root:root "${HAILO_OLLAMA_INSTALL_PREFIX}/share/hailo-ollama/models/manifests"
  sudo find "${HAILO_OLLAMA_INSTALL_PREFIX}/share/hailo-ollama/models/manifests" -type f -exec chmod 0644 {} +
fi

echo
echo "Package staged into ${HAILO_OLLAMA_INSTALL_PREFIX}."
echo
echo "Next: run scripts/smoke-test.sh to verify the binary, then create the PATH symlink:"
echo "  sudo ln -s \"${HAILO_OLLAMA_INSTALL_PREFIX}/bin/hailo-ollama\" /usr/local/bin/hailo-ollama"
