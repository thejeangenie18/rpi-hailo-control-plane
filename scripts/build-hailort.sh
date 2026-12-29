#!/usr/bin/env bash
# build-hailort.sh: build HailoRT from source for Pi 5 + AI HAT+ 2.
#
# Prerequisites: run scripts/prerequisites.sh first (cmake, build-essential,
# git, etc.). HailoRT source must be present locally. This script does not
# clone it for you. Point HAILORT_SOURCE_DIR at your checked-out HailoRT tree.
#
# Build step runs as a regular user; installation uses sudo. Edit
# scripts/config.sh before running.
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

: "${HAILORT_VERSION:?set HAILORT_VERSION in scripts/config.sh}"
: "${HAILORT_INSTALL_PREFIX:?set HAILORT_INSTALL_PREFIX in scripts/config.sh}"
HAILORT_SOURCE_DIR="${HAILORT_SOURCE_DIR:-$HOME/sources/hailort}"

echo "== Build HailoRT ${HAILORT_VERSION} =="
echo "Source dir:  ${HAILORT_SOURCE_DIR}"
echo "Install to:  ${HAILORT_INSTALL_PREFIX}"

if [[ ! -f "${HAILORT_SOURCE_DIR}/CMakeLists.txt" ]]; then
  echo "HailoRT source tree not found at ${HAILORT_SOURCE_DIR}"
  echo "Checkout HailoRT source there first, then re-run."
  exit 1
fi

BUILD_DIR="${HAILORT_BUILD_DIR:-$HOME/build/hailort}"
mkdir -p "$BUILD_DIR"

cmake -S "$HAILORT_SOURCE_DIR" -B "$BUILD_DIR" \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX="$HAILORT_INSTALL_PREFIX"

cmake --build "$BUILD_DIR" --parallel "$(nproc)"

echo
echo "Build complete. Install (requires sudo):"
echo "  sudo cmake --install \"$BUILD_DIR\""
echo "Then confirm:"
echo "  test -x \"${HAILORT_INSTALL_PREFIX}/bin/hailortcli\""
