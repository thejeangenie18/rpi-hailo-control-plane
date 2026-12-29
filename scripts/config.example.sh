#!/usr/bin/env bash
# config.example.sh: per-machine configuration for rpi-hailo-control-plane setup.
#
# Copy this file to `config.sh` and edit the values to match your Pi 5.
# `config.sh` is gitignored, so never commit it. The setup scripts source
# `config.sh` if present, otherwise fall back to these example defaults.
#
# All paths are examples. Substitute the locations that exist on your machine.
# No hostnames, IPs, credentials, or personal paths belong in this template.

# --- Where this template lives on the Pi -------------------------------
CONTROL_PLANE_DIR="${CONTROL_PLANE_DIR:-$HOME/rpi-hailo-control-plane}"

# --- HailoRT -----------------------------------------------------------
# Version of HailoRT to build/install. hailo-ollama links against this.
HAILORT_VERSION="${HAILORT_VERSION:-5.5.0}"
# Directory where HailoRT is (or will be) installed.
HAILORT_INSTALL_PREFIX="${HAILORT_INSTALL_PREFIX:-/opt/hailort/${HAILORT_VERSION}}"
# hailortcli binary (resolved from PATH if this file is missing).
HAILORTCLI="${HAILORTCLI:-hailortcli}"

# --- hailo-ollama ------------------------------------------------------
HAILO_OLLAMA_VERSION="${HAILO_OLLAMA_VERSION:-5.5.0}"
HAILO_OLLAMA_INSTALL_PREFIX="${HAILO_OLLAMA_INSTALL_PREFIX:-/opt/hailo-ollama/${HAILO_OLLAMA_VERSION}}"
# Source tree for a source build (tag v${HAILO_OLLAMA_VERSION} of hailo_model_zoo_genai).
HAILO_OLLAMA_SOURCE_DIR="${HAILO_OLLAMA_SOURCE_DIR:-$HOME/sources/hailo_model_zoo_genai}"
# Isolated CMake build directory for a source build.
HAILO_OLLAMA_BUILD_DIR="${HAILO_OLLAMA_BUILD_DIR:-$HOME/build/hailo-ollama}"
# Optional: path to a pre-staged .deb package (recommended install path).
# Download it yourself and point here; do not script unattended downloads.
HAILO_OLLAMA_PKG="${HAILO_OLLAMA_PKG:-}"

# --- Control plane -----------------------------------------------------
WEB_HOST="${WEB_HOST:-127.0.0.1}"
WEB_PORT="${WEB_PORT:-8010}"
GUARD_HOST="${GUARD_HOST:-127.0.0.1}"
GUARD_PORT="${GUARD_PORT:-8011}"
UPSTREAM_HOST="${UPSTREAM_HOST:-127.0.0.1}"
UPSTREAM_PORT="${UPSTREAM_PORT:-8001}"
CODER_MODEL="${CODER_MODEL:-example-coder:1.5b}"
AGENT_MODEL="${AGENT_MODEL:-example-agent:4b}"
STATE_FILE="${STATE_FILE:-${CONTROL_PLANE_DIR}/state.json}"

# --- Service user (edit to match the account that runs the Pi) ---------
SYSTEMD_USER="${SYSTEMD_USER:-$USER}"
SYSTEMD_GROUP="${SYSTEMD_GROUP:-$USER}"

# --- Synthetic model used in smoke-test / examples ---------------------
# Substitute a model you are authorized to run; this is an example only.
SMOKE_MODEL="${SMOKE_MODEL:-example-coder:1.5b}"

echo "config: using CONTROL_PLANE_DIR=${CONTROL_PLANE_DIR}" >&2
