#!/usr/bin/env bash
# smoke-test.sh: best-effort verification of the control plane + upstream.
#
# Non-fatal checks are reported as warnings; hard failures exit nonzero.
# Run after installing hailo-ollama and starting the control plane.
#
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONFIG_FILE="${SCRIPT_DIR}/config.sh"
if [[ -f "$CONFIG_FILE" ]]; then
  # shellcheck disable=SC1090
  source "$CONFIG_FILE"
elif [[ -f "${SCRIPT_DIR}/config.example.sh" ]]; then
  # shellcheck disable=SC1091
  source "${SCRIPT_DIR}/config.example.sh"
fi

: "${WEB_PORT:=8010}"
: "${GUARD_PORT:=8011}"
: "${UPSTREAM_PORT:=8001}"
: "${HAILORTCLI:=hailortcli}"
: "${SMOKE_MODEL:=example-coder:1.5b}"

fail=0
warn() { echo "WARN: $*" >&2; }

echo "== Control plane =="
if python3 -c 'import http.server' >/dev/null 2>&1; then
  echo "OK:   python3 stdlib http.server available"
else
  echo "FAIL: python3 stdlib http.server not available"
  fail=1
fi

if [[ -f server.py ]]; then
  echo "OK:   server.py present at $(pwd)/server.py"
else
  echo "FAIL: server.py not found. Run from the repository root"
  fail=1
fi

if command -v "$HAILORTCLI" >/dev/null 2>&1; then
  echo "OK:   $HAILORTCLI at $(command -v "$HAILORTCLI")"
else
  warn "$HAILORTCLI not on PATH, so hardware telemetry will report unavailable"
fi

echo
echo "== Upstream (hailo-ollama) =="
if command -v hailo-ollama >/dev/null 2>&1; then
  echo "OK:   hailo-ollama at $(command -v hailo-ollama)"
else
  warn "hailo-ollama not on PATH. Install it (scripts/build-hailo-ollama.sh or install-hailo-ollama-package.sh)"
fi

echo
echo "== Control plane effective config =="
if [[ -f server.py ]]; then
  if python3 server.py --check >/dev/null 2>&1; then
    echo "OK:   python3 server.py --check succeeded"
    python3 server.py --check
  else
    echo "FAIL: python3 server.py --check failed"
    fail=1
  fi
fi

echo
echo "== Live endpoint checks (only if a server is listening) =="
if command -v python3 >/dev/null 2>&1; then
  python3 - "$WEB_PORT" "$UPSTREAM_PORT" <<'PY' || true
import http.client, sys
web_port = int(sys.argv[1])
upstream_port = int(sys.argv[2])

def probe(port, path):
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
        conn.request("GET", path)
        resp = conn.getresponse()
        resp.read()
        conn.close()
        return resp.status
    except Exception:
        return None

ws = probe(web_port, "/api/health")
us = probe(upstream_port, "/api/version")
if ws is None:
    print(f"WARN: control plane not listening on :{web_port} (start it with python3 server.py)")
elif ws == 200:
    print(f"OK:   control plane /api/health -> 200 on :{web_port}")
else:
    print(f"WARN: control plane /api/health -> {ws} on :{web_port}")

if us is None:
    print(f"WARN: upstream not listening on :{upstream_port} (start hailo-ollama)")
elif us == 200:
    print(f"OK:   upstream /api/version -> 200 on :{upstream_port}")
else:
    print(f"WARN: upstream /api/version -> {us} on :{upstream_port}")
PY
else
  warn "python3 not available for live endpoint checks"
fi

echo
if [[ $fail -ne 0 ]]; then
  echo "Smoke test failed. Fix the FAIL items above."
  exit 1
fi
echo "Smoke test passed (warnings above are non-fatal)."
