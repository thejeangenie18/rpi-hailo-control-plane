#!/usr/bin/env bash
# build-hailo-ollama.sh: build hailo-ollama from source for Pi 5 + AI HAT+ 2.
#
# Requires HailoRT already installed (scripts/build-hailort.sh). The source
# tree is tag v${HAILO_OLLAMA_VERSION} of hailo_model_zoo_genai.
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

: "${HAILO_OLLAMA_VERSION:?set HAILO_OLLAMA_VERSION in scripts/config.sh}"
: "${HAILO_OLLAMA_INSTALL_PREFIX:?set HAILO_OLLAMA_INSTALL_PREFIX in scripts/config.sh}"
: "${HAILORT_INSTALL_PREFIX:?set HAILORT_INSTALL_PREFIX in scripts/config.sh}"

HAILO_OLLAMA_SOURCE_DIR="${HAILO_OLLAMA_SOURCE_DIR:-$HOME/sources/hailo_model_zoo_genai}"
HAILO_OLLAMA_BUILD_DIR="${HAILO_OLLAMA_BUILD_DIR:-$HOME/build/hailo-ollama}"

echo "== Build hailo-ollama ${HAILO_OLLAMA_VERSION} =="
echo "Source dir:   ${HAILO_OLLAMA_SOURCE_DIR}"
echo "Build dir:    ${HAILO_OLLAMA_BUILD_DIR}"
echo "Install to:   ${HAILO_OLLAMA_INSTALL_PREFIX}"
echo "HailoRT at:   ${HAILORT_INSTALL_PREFIX}"

if [[ ! -f "${HAILO_OLLAMA_SOURCE_DIR}/CMakeLists.txt" ]]; then
  echo "hailo-ollama source tree not found at ${HAILO_OLLAMA_SOURCE_DIR}"
  echo "Checkout tag v${HAILO_OLLAMA_VERSION} of hailo_model_zoo_genai there first."
  exit 1
fi

# HailoRT must be installed so CMake finds its config package.
if [[ ! -d "${HAILORT_INSTALL_PREFIX}/lib/cmake/HailoRT" ]]; then
  echo "HailoRT CMake config not found at ${HAILORT_INSTALL_PREFIX}/lib/cmake/HailoRT"
  echo "Install HailoRT first (scripts/build-hailort.sh), then re-run."
  exit 1
fi

mkdir -p "$HAILO_OLLAMA_BUILD_DIR"

cmake -S "$HAILO_OLLAMA_SOURCE_DIR" -B "$HAILO_OLLAMA_BUILD_DIR" \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_PREFIX_PATH="$HAILORT_INSTALL_PREFIX" \
  -DCMAKE_INSTALL_PREFIX="$HAILO_OLLAMA_INSTALL_PREFIX" \
  -DCMAKE_INSTALL_RPATH="$HAILORT_INSTALL_PREFIX/lib" \
  -DCMAKE_BUILD_RPATH="$HAILORT_INSTALL_PREFIX/lib"

cmake --build "$HAILO_OLLAMA_BUILD_DIR" --parallel "$(nproc)"

echo
echo "Build complete. Install (requires sudo):"
echo "  sudo cmake --install \"$HAILO_OLLAMA_BUILD_DIR\""
echo "Then create a PATH symlink (after smoke test passes):"
echo "  sudo ln -s \"${HAILO_OLLAMA_INSTALL_PREFIX}/bin/hailo-ollama\" /usr/local/bin/hailo-ollama"
