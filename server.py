#!/usr/bin/env python3
"""rpi-hailo-control-plane: starter template.

A stdlib-only control plane for a Raspberry Pi 5 + AI HAT+ 2 (Hailo-10H).

It runs two listeners in one process:

  * Web server (default 127.0.0.1:8010): control page UI (static/),
    hardware/sysinfo telemetry, model lock/load/unload, agent selection,
    and passthrough to a local Ollama-compatible inference backend.
  * Loopback guard (default 127.0.0.1:8011, never exposed on the LAN):
    forwards inference POSTs to the upstream backend when unlocked and
    idle, returns HTTP 503 when locked so a foreground coding session
    cannot be evicted by a background agent.

Configuration: CLI flags > environment variables > built-in defaults.
No external dependencies (Python 3 stdlib only). This is a starting
point with no extras beyond the control plane; add your own.

Example usage:

    python3 server.py --check                      # print effective config
    python3 server.py --port 8010                  # start on port 8010

See README.md for the full setup story (systemd, nginx, CA trust, …).

Upstream attribution: see CREDITS.md.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import http.client
import json
import os
import re
import shlex
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
from dataclasses import dataclass
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

from store import Store, StoreError

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
STATE_PATH = Path(os.environ.get("STATE_FILE", str(BASE_DIR / "state.json")))
STORE = Store(
    store_path=Path(os.environ.get("STORE_FILE", str(BASE_DIR / "store.db"))),
    artifacts_dir=Path(os.environ.get("ARTIFACTS_DIR", str(BASE_DIR / "artifacts"))),
)

# --- Upstream Ollama-compatible inference backend (loopback only) ---
UPSTREAM_HOST = os.environ.get("UPSTREAM_HOST", "127.0.0.1")
UPSTREAM_PORT = int(os.environ.get("UPSTREAM_PORT", "8001"))

# --- Listeners ---
WEB_HOST = os.environ.get("WEB_HOST", "127.0.0.1")
WEB_PORT = int(os.environ.get("WEB_PORT", "8010"))

GUARD_HOST = os.environ.get("GUARD_HOST", "127.0.0.1")
GUARD_PORT = int(os.environ.get("GUARD_PORT", "8011"))

# --- Models (synthetic placeholders; substitute models you are authorized
#     to run; these names are examples, not claims about any specific model) ---
CODER_MODEL = os.environ.get("CODER_MODEL", "example-coder:1.5b")
AGENT_MODEL = os.environ.get("AGENT_MODEL", "example-agent:4b")

# --- HailoRT telemetry ---
HAILORTCLI = os.environ.get("HAILORTCLI", "hailortcli")
UPSTREAM_TIMEOUT = int(os.environ.get("UPSTREAM_TIMEOUT", "300"))
MODEL_LOAD_TIMEOUT = int(os.environ.get("MODEL_LOAD_TIMEOUT", "180"))
MAX_BODY_BYTES = int(os.environ.get("MAX_BODY_BYTES", str(1024 * 1024)))

# --- Optional CLIP (or other NPU user) step around a model load ---
# Commands run without a shell. Empty means no step.
CLIP_RELEASE_CMD = os.environ.get("CLIP_RELEASE_CMD", "")
CLIP_RESUME_CMD = os.environ.get("CLIP_RESUME_CMD", "")
CLIP_CMD_TIMEOUT = 30

INFERENCE_PATHS = {"/api/chat", "/api/generate", "/v1/chat/completions"}

# --- Route auth registry ---
# "public": GET/HEAD read-only, open to LAN
# "login":  non-GET/HEAD write control (through a login gate if you deploy one)
ROUTE_REGISTRY: list[dict] = [
    {"path": "/", "method": "GET", "auth": "public", "desc": "Control page UI"},
    {"path": "/index.html", "method": "GET", "auth": "public", "desc": "Control page UI"},
    {"path": "/api/health", "method": "GET", "auth": "public", "desc": "{status, lock}"},
    {"path": "/api/status", "method": "GET", "auth": "public", "desc": "Full status"},
    {"path": "/api/tags", "method": "GET", "auth": "public", "desc": "Proxy to upstream /api/tags"},
    {"path": "/api/ps", "method": "GET", "auth": "public", "desc": "Proxy to upstream /api/ps"},
    {"path": "/api/version", "method": "GET", "auth": "public", "desc": "Proxy to upstream /api/version"},
    {"path": "/api/agents", "method": "GET", "auth": "public", "desc": "List agents with model, lock state, active agent"},
    {"path": "/api/sysinfo", "method": "GET", "auth": "public", "desc": "System and hardware telemetry"},
    {"path": "/api/model-metrics", "method": "GET", "auth": "public", "desc": "Per-model inference telemetry"},
    {"path": "/api/lock", "method": "POST", "auth": "login", "desc": "Set control lock"},
    {"path": "/api/load", "method": "POST", "auth": "login", "desc": "Load and verify a model"},
    {"path": "/api/unload", "method": "POST", "auth": "login", "desc": "Unload and verify a model"},
    {"path": "/api/recover", "method": "POST", "auth": "login", "desc": "Acknowledge upstream recovery"},
    {"path": "/api/select-agent", "method": "POST", "auth": "login", "desc": "Load agent's model and set lock"},
    {"path": "/api/chat", "method": "POST", "auth": "login", "desc": "Proxy to upstream /api/chat"},
    {"path": "/api/generate", "method": "POST", "auth": "login", "desc": "Proxy to upstream /api/generate"},
    {"path": "/api/show", "method": "POST", "auth": "login", "desc": "Proxy to upstream /api/show"},
]

# --- Runtime state ---
_lock = False
_active_agent: str | None = None
_state_dirty = False
_in_flight = False
_upstream_uncertain = False
_backend_online = None  # None = not yet probed

_MODEL_METRICS: dict[str, dict] = {}

# One inference request or model change at a time.
_busy_guard = threading.Lock()


def _claim() -> bool:
    """Set the in-flight flag unless another request already holds it."""
    global _in_flight
    with _busy_guard:
        if _in_flight:
            return False
        _in_flight = True
        return True


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def effective_config() -> dict[str, Any]:
    """Snapshot of the effective configuration (CLI > env > default)."""
    return {
        "web": {"host": WEB_HOST, "port": WEB_PORT},
        "guard": {"host": GUARD_HOST, "port": GUARD_PORT},
        "upstream": {"host": UPSTREAM_HOST, "port": UPSTREAM_PORT},
        "models": {"coder": CODER_MODEL, "agent": AGENT_MODEL},
        "state_file": str(STATE_PATH),
        "store_file": str(STORE.store_path),
        "artifacts_dir": str(STORE.artifacts_dir),
        "hailortcli": HAILORTCLI,
        "clip_release_cmd": CLIP_RELEASE_CMD,
        "clip_resume_cmd": CLIP_RESUME_CMD,
        "max_body_bytes": MAX_BODY_BYTES,
        "upstream_timeout": UPSTREAM_TIMEOUT,
        "model_load_timeout": MODEL_LOAD_TIMEOUT,
    }


def config_hash() -> str:
    """SHA-256 (first 16 hex) of the effective config, for operator verification."""
    import hashlib as _hashlib

    payload = json.dumps(effective_config(), sort_keys=True, separators=(",", ":")).encode("utf-8")
    return _hashlib.sha256(payload).hexdigest()[:16]


def _begin_operation_receipt(action: str, target: str) -> str:
    try:
        return STORE.begin_operation(action, target, config_hash())
    except Exception as exc:
        raise StoreError("operation receipt storage unavailable; control action refused") from exc


def _fail_operation_receipt(operation_id: str, stage: str, reason: str) -> None:
    try:
        STORE.finish_operation(operation_id, "failed", stage, reason=reason)
    except Exception as exc:
        log(f"WARN: could not finish operation receipt {operation_id}: {exc}")


def _block_operation_receipt(operation_id: str, reason: str) -> None:
    try:
        STORE.finish_operation(operation_id, "blocked", "preflight", reason=reason)
    except Exception as exc:
        log(f"WARN: could not finish operation receipt {operation_id}: {exc}")


def verify_startup() -> None:
    """Fail-closed startup verification.

    Refuses to start when required configuration is missing, rather than
    silently skipping. Extend here to verify pinned artifact hashes where
    configured (Phase 1 store).
    """
    problems: list[str] = []
    if not CODER_MODEL or CODER_MODEL == "example-coder:1.5b":
        # Placeholder default is acceptable for a template; operator must
        # substitute an authorized model before production use.
        pass
    if not AGENT_MODEL or AGENT_MODEL == "example-agent:4b":
        pass
    if not HAILORTCLI:
        problems.append("HAILORTCLI is empty")
    if problems:
        raise RuntimeError("startup verification failed: " + "; ".join(problems))


def log(message: str) -> None:
    print(f"[{utc_now()}] {message}", flush=True)


def load_state() -> None:
    global _lock, _active_agent, _in_flight, _upstream_uncertain, _backend_online
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        # Unreadable/invalid state file fails closed: lock until acknowledged.
        _lock = True
        _upstream_uncertain = True
        return
    _lock = bool(data.get("lock", False))
    _active_agent = data.get("active_agent")
    if _active_agent == "dashboard":  # State saved before the role was renamed.
        _active_agent = "general"
    _in_flight = bool(data.get("in_flight", False))
    _upstream_uncertain = bool(data.get("upstream_uncertain", False))
    _backend_online = data.get("backend_online")


def save_state() -> None:
    global _state_dirty
    if not _state_dirty:
        return
    _state_dirty = False
    data = {
        "lock": _lock,
        "active_agent": _active_agent,
        "in_flight": _in_flight,
        "upstream_uncertain": _upstream_uncertain,
        "backend_online": _backend_online,
        "updated_at": utc_now(),
    }
    tmp = STATE_PATH.with_suffix(".json.tmp")
    try:
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.replace(STATE_PATH)
    except OSError as exc:
        log(f"WARN: could not persist state: {exc}")


def mark_dirty() -> None:
    global _state_dirty
    _state_dirty = True


# --- Model metrics (best effort, diagnostic only) ---


@dataclass
class _Observation:
    requests: int = 0
    errors: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    timed_tokens: int = 0
    timed_ns: int = 0
    total_ns: int = 0
    load_duration_ns: int = 0
    first_request_at: str | None = None
    last_request_at: str | None = None

    def touch(self) -> None:
        self.last_request_at = utc_now()
        self.first_request_at = self.first_request_at or self.last_request_at


class ModelMetrics:
    """In-memory totals per model. Reset when the server restarts."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._models: dict[str, _Observation] = {}

    def record(self, model: str, prompt_tokens: int = 0, completion_tokens: int = 0,
               eval_ns: int = 0, total_ns: int = 0, load_duration_ns: int = 0,
               request: bool = True) -> None:
        if not model:
            return
        with self._lock:
            obs = self._models.setdefault(model, _Observation())
            obs.requests += int(request)
            obs.prompt_tokens += max(0, prompt_tokens)
            obs.completion_tokens += max(0, completion_tokens)
            obs.total_ns += max(0, total_ns)
            # Some backends report only the total time, so fall back to it.
            timed_ns = eval_ns or total_ns
            if completion_tokens > 0 and timed_ns > 0:
                obs.timed_tokens += completion_tokens
                obs.timed_ns += timed_ns
            if load_duration_ns:
                obs.load_duration_ns = load_duration_ns
            obs.touch()

    def record_error(self, model: str | None) -> None:
        if not model:
            return
        with self._lock:
            obs = self._models.setdefault(model, _Observation())
            obs.errors += 1
            obs.touch()

    def snapshot(self) -> dict[str, Any]:
        def ms(ns: int) -> float | None:
            return round(ns / 1_000_000, 3) if ns else None

        with self._lock:
            per_model: dict[str, Any] = {}
            totals = {"requests": 0, "tokens": 0, "errors": 0}
            for model, obs in self._models.items():
                tokens = obs.prompt_tokens + obs.completion_tokens
                per_model[model] = {
                    "requests": obs.requests,
                    "errors": obs.errors,
                    "tokens": {"prompt": obs.prompt_tokens,
                               "completion": obs.completion_tokens, "total": tokens},
                    "tokens_per_second": round(obs.timed_tokens * 1e9 / obs.timed_ns, 2)
                    if obs.timed_ns else None,
                    "durations_ms": {"total": ms(obs.total_ns),
                                     "load": ms(obs.load_duration_ns)},
                    "first_request_at": obs.first_request_at,
                    "last_request_at": obs.last_request_at,
                }
                totals["requests"] += obs.requests
                totals["tokens"] += tokens
                totals["errors"] += obs.errors
        return {"server_time": utc_now(), "models": per_model, "total": totals}


MODEL_METRICS = ModelMetrics()


def _request_model(body: bytes) -> str:
    """Model named by a request. Streamed replies are not a single JSON object."""
    try:
        return str(json.loads(body).get("model", ""))
    except (ValueError, AttributeError):
        return ""


def _response_metrics(data: bytes) -> dict[str, int]:
    """Token counts and durations from Ollama JSON, NDJSON or OpenAI replies."""
    found: dict[str, int] = {}
    for line in data.decode("utf-8", errors="replace").splitlines():
        line = line.strip().removeprefix("data: ")
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        usage_obj = obj.get("usage")
        usage = usage_obj if isinstance(usage_obj, dict) else {}
        for name, value in (
            ("prompt_tokens", obj.get("prompt_eval_count", usage.get("prompt_tokens"))),
            ("completion_tokens", obj.get("eval_count", usage.get("completion_tokens"))),
            ("eval_ns", obj.get("eval_duration")),
            ("total_ns", obj.get("total_duration")),
        ):
            if type(value) is int:
                found[name] = value
    return found


def _record_response_metrics(model: str, metrics: dict[str, int]) -> None:
    """Record response-derived metrics for a model (typed call site for record)."""
    MODEL_METRICS.record(
        model,
        prompt_tokens=metrics.get("prompt_tokens", 0),
        completion_tokens=metrics.get("completion_tokens", 0),
        eval_ns=metrics.get("eval_ns", 0),
        total_ns=metrics.get("total_ns", 0),
    )


# --- Upstream proxy ---


def _upstream_request(method: str, path: str, body: bytes | None = None,
                      timeout: int = UPSTREAM_TIMEOUT,
                      stream: bool = False) -> tuple[int, dict[str, str], bytes]:
    """Make a raw HTTP request to the upstream backend. Returns (status, headers, body)."""
    conn = http.client.HTTPConnection(UPSTREAM_HOST, UPSTREAM_PORT, timeout=timeout)
    try:
        headers = {"Content-Length": str(len(body))} if body is not None else {}
        conn.request(method, path, body=body, headers=headers)
        resp = conn.getresponse()
        data = resp.read()
        return resp.status, dict(resp.getheaders()), data
    except (OSError, http.client.HTTPException, socket.timeout) as exc:
        raise UpstreamError(str(exc)) from exc
    finally:
        conn.close()


class UpstreamError(Exception):
    pass


class ModelPreflightError(UpstreamError):
    """A model switch stopped before changing backend state."""

    def __init__(self, reason: str, detail: str, status_code: int = 503) -> None:
        super().__init__(detail)
        self.reason = reason
        self.status_code = status_code


def upstream_ok() -> bool:
    try:
        status, _, _ = _upstream_request("GET", "/api/version", timeout=5)
        return status == 200
    except Exception:
        return False


# --- Model load / unload on the upstream ---


def available_model_names() -> list[str]:
    status, _, body = _upstream_request("GET", "/api/tags", timeout=10)
    try:
        data = json.loads(body) if status == 200 else None
        models = data.get("models") if isinstance(data, dict) else None
        if not isinstance(models, list):
            raise ValueError("models is not a list")
        names = []
        for item in models:
            if not isinstance(item, dict):
                raise ValueError("model entry is not an object")
            name = item.get("name") or item.get("model")
            if isinstance(name, str) and name:
                names.append(name)
        return names
    except (ValueError, TypeError) as exc:
        raise UpstreamError(f"could not check installed models (HTTP {status})") from exc


def loaded_model_names() -> list[str]:
    status, _, body = _upstream_request("GET", "/api/ps", timeout=10)
    try:
        data = json.loads(body) if status == 200 else None
        models = data.get("models") if isinstance(data, dict) else None
        if not isinstance(models, list):
            raise ValueError("models is not a list")
        names: list[str] = []
        for item in models:
            if not isinstance(item, dict):
                raise ValueError("model entry is not an object")
            name = item.get("name") or item.get("model")
            if not isinstance(name, str) or not name:
                raise ValueError("model entry has no usable name")
            names.append(name)
        return names
    except (ValueError, TypeError) as exc:
        raise UpstreamError(f"could not check loaded models (HTTP {status})") from exc


def _upstream_chat(payload: dict[str, Any], timeout: int, action: str) -> dict[str, Any]:
    status, _, body = _upstream_request("POST", "/api/chat",
                                        body=json.dumps(payload).encode("utf-8"),
                                        timeout=timeout)
    try:
        reply = json.loads(body) if body else {}
    except ValueError:
        reply = {}
    if status != 200 or reply.get("error"):
        log(f"WARN: {action} failed (HTTP {status}): {body[:500]!r}")
        raise UpstreamError(f"{action} failed (HTTP {status}). Check the backend's log.")
    return reply


def unload_upstream(model: str) -> None:
    """Evict ``model`` and verify it no longer appears in the loaded list."""
    _upstream_chat({"model": model, "keep_alive": 0}, 60, "unload")
    if model in loaded_model_names():
        raise UpstreamError(f"{model} is still reported as loaded after unload")


def _run_clip_cmd(command: str) -> None:
    try:
        subprocess.run(shlex.split(command), check=True, capture_output=True,
                       timeout=CLIP_CMD_TIMEOUT)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        log(f"WARN: CLIP command failed: {exc}")
        raise UpstreamError("the CLIP command failed; see the server log") from exc


def load_verified(
    model: str,
    keep_alive: int = -1,
    on_stage: Callable[[str], None] | None = None,
) -> None:
    """Load ``model`` and prove it answers.

    Some backends (hailo-ollama among them) list a model as loaded even after
    creating it failed, so only a generated reply shows that it is usable.
    """
    if on_stage:
        on_stage("preflight")
    try:
        available = available_model_names()
        if model not in available:
            raise ModelPreflightError(
                "model_not_installed",
                f"requested model {model} is not installed on the backend",
                409,
            )
        loaded = loaded_model_names()
    except ModelPreflightError:
        raise
    except UpstreamError as exc:
        raise ModelPreflightError(
            "model_preflight_unavailable",
            "could not inspect installed and loaded models; no model was changed",
        ) from exc

    if on_stage:
        on_stage("perform")
    # Release before touching any model, so a refusal changes nothing.
    release = model not in loaded and bool(CLIP_RELEASE_CMD)
    if release:
        _run_clip_cmd(CLIP_RELEASE_CMD)
    try:
        _swap_model(model, keep_alive, loaded, on_stage)
    finally:
        if release and CLIP_RESUME_CMD:
            try:
                _run_clip_cmd(CLIP_RESUME_CMD)
            except UpstreamError:
                pass  # logged; the load result still stands


def _swap_model(
    model: str,
    keep_alive: int,
    loaded: list[str],
    on_stage: Callable[[str], None] | None = None,
) -> None:
    for name in loaded:
        if name != model:
            unload_upstream(name)
    try:
        _upstream_chat({"model": model, "keep_alive": keep_alive},
                       MODEL_LOAD_TIMEOUT, "load")
        if on_stage:
            on_stage("verify")
        if model not in loaded_model_names():
            raise UpstreamError(f"{model} is not reported as loaded")
        reply = _upstream_chat({
            "model": model, "keep_alive": keep_alive, "stream": False,
            "messages": [{"role": "user", "content": "Reply with OK."}],
            "options": {"num_predict": 4},
        }, MODEL_LOAD_TIMEOUT, "test prompt")
        if reply.get("done") is not True:
            raise UpstreamError(f"{model} did not complete a test prompt")
    except Exception:
        # Clear the backend's record so that the next load is a real one.
        try:
            unload_upstream(model)
        except UpstreamError as exc:
            log(f"WARN: could not clear the failed load of {model}: {exc}")
        raise


# --- Telemetry (best effort) ---


def _read_text(path: Path | str) -> str | None:
    try:
        return Path(path).read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def _read_int(path: Path | str) -> int | None:
    value = _read_text(path)
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _hwmon_dirs_by_name() -> dict[str, Path]:
    dirs: dict[str, Path] = {}
    hwmon = Path("/sys/class/hwmon")
    try:
        for entry in sorted(hwmon.glob("hwmon*")):
            name = _read_text(entry / "name")
            if name:
                dirs.setdefault(name, entry)
    except OSError:
        pass
    return dirs


_sysinfo_lock = threading.Lock()
_sysinfo_cache: tuple[float, dict[str, Any]] | None = None
_hailort_version: str | None = None


def _run_text(args: list[str], timeout: int = 5) -> str | None:
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def run_with_watchdog(args: list[str], timeout: float,
                      capture: bool = True) -> tuple[str, str]:
    """Run a subprocess with a drain-then-terminate-then-kill watchdog.

    On a Pi a hung NPU CLI (hailortcli, vcgencmd) can wedge a worker thread
    forever. This wrapper guarantees the process is dead by deadline:
    drain stdout/stderr, then SIGTERM, then SIGKILL if it lingers.

    Returns (stdout, stderr).
    """
    proc = subprocess.Popen(args, stdout=subprocess.PIPE if capture else None,
                            stderr=subprocess.PIPE if capture else None,
                            text=True)
    watchdog = threading.Timer(timeout, proc.kill)
    watchdog.start()
    stdout_chunks: list[str] = []
    stderr_chunks: list[str] = []
    try:
        if proc.stdout:
            for line in proc.stdout:
                stdout_chunks.append(line)
        if proc.stderr:
            for line in proc.stderr:
                stderr_chunks.append(line)
        proc.wait(timeout=0.1)
    except subprocess.TimeoutExpired:
        pass  # watchdog will kill it
    finally:
        watchdog.cancel()
        try:
            proc.terminate()
        except OSError:
            pass
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        if proc.stdout:
            proc.stdout.close()
        if proc.stderr:
            proc.stderr.close()
    return "".join(stdout_chunks), "".join(stderr_chunks)


def _vcgencmd_stats() -> dict[str, Any] | None:
    """vcgencmd takes one command per call."""
    def value(*args: str) -> str | None:
        out = _run_text(["vcgencmd", *args])
        return out.split("=", 1)[1] if out and "=" in out else None

    stats: dict[str, Any] = {}
    for key, args, unit in (("temperature_c", ("measure_temp",), "'C"),
                            ("volt_v", ("measure_volts",), "V"),
                            ("core_freq_hz", ("measure_clock", "core"), "")):
        try:
            stats[key] = float((value(*args) or "").removesuffix(unit))
        except ValueError:
            pass
    throttled = value("get_throttled")
    if throttled:
        try:
            stats["throttled"] = int(throttled, 16) != 0
            stats["throttled_raw"] = throttled
        except ValueError:
            pass
    return stats or None


_MONITOR_COLUMNS = (
    ("device_id", "Device ID"),
    ("architecture", "Architecture"),
    ("nnc_utilization_percent", "NNC Utilization (%)"),
    ("cpu_utilization_percent", "CPU Utilization (%)"),
    ("ram_utilization_percent", "RAM Utilization (%)"),
    ("ram_usage_mb", "RAM Usage (MB)"),
    ("temperature_c", "On Die Temperature (C)"),
    ("voltage_mv", "On Die Voltage (mV)"),
)


def _parse_monitor(output: str) -> dict[str, Any] | None:
    """Read the first device row of the `hailortcli monitor` table."""
    clean = re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", output)
    header = row = None
    for line in clean.splitlines():
        if line.startswith("Device ID"):
            header = line
        elif header and line.startswith("pci/"):
            row = line
            break
    if header is None or row is None:
        return None
    starts = [header.find(title) for _, title in _MONITOR_COLUMNS]
    if -1 in starts:
        return None
    npu: dict[str, Any] = {}
    for (key, _), start, end in zip(_MONITOR_COLUMNS, starts, starts[1:] + [None]):
        value = row[start:end].strip()
        if not value or value == "N/A":
            continue
        if key == "ram_usage_mb":
            used, _, total = value.partition("/")
            if used.strip().isdigit() and total.strip().isdigit():
                npu["ram_used_mb"], npu["ram_total_mb"] = int(used), int(total)
            continue
        try:
            npu[key] = float(value)
        except ValueError:
            npu[key] = value
    return npu


def _npu_stats(timeout: float = 3) -> dict[str, Any] | None:
    """`hailortcli monitor` never exits, so stop it at the first device row."""
    try:
        stdout, _ = run_with_watchdog([HAILORTCLI, "monitor"], timeout)
    except (OSError, ValueError):
        return None
    return _parse_monitor(stdout)


def _read_telemetry() -> dict[str, Any]:
    global _hailort_version
    hwmon = _hwmon_dirs_by_name()

    def scaled(path: Path | str, factor: float) -> float | None:
        value = _read_int(path)
        return None if value is None else value * factor

    fan = hwmon.get("pwmfan")
    rp1 = hwmon.get("rp1_adc")
    cpufreq = "/sys/devices/system/cpu/cpu0/cpufreq/"
    if _hailort_version is None:
        _hailort_version = _run_text([HAILORTCLI, "-v"])
    info: dict[str, Any] = {
        "cpu_temp_c": scaled("/sys/class/thermal/thermal_zone0/temp", 0.001),
        "cpu_freq_hz": scaled(cpufreq + "scaling_cur_freq", 1000),
        "cpu_freq_max_hz": scaled(cpufreq + "scaling_max_freq", 1000),
        "cpu_governor": _read_text(cpufreq + "scaling_governor"),
        "kernel": _read_text("/proc/sys/kernel/osrelease"),
        "fan_rpm": _read_int(fan / "fan1_input") if fan else None,
        "fan_pwm": _read_int(fan / "pwm1") if fan else None,
        "rp1_temp_c": scaled(rp1 / "temp1_input", 0.001) if rp1 else None,
        "vcgencmd": _vcgencmd_stats(),
        "npu": _npu_stats(),
        "hailort_version": _hailort_version,
    }
    info["warnings"] = [text for missing, text in (
        (info["cpu_temp_c"] is None, "CPU temperature unavailable"),
        (info["fan_rpm"] is None, "fan RPM unavailable"),
        (info["npu"] is None, "NPU readings unavailable (check hailortcli)"),
        ((info["vcgencmd"] or {}).get("throttled"), "the Pi reports throttling or under-voltage"),
    ) if missing]
    return info


def collect_sysinfo() -> dict[str, Any]:
    """Best-effort hardware telemetry, cached briefly so polls share one probe."""
    global _sysinfo_cache
    with _sysinfo_lock:
        if _sysinfo_cache is None or time.monotonic() - _sysinfo_cache[0] > 4:
            info = _read_telemetry()
            _sysinfo_cache = (time.monotonic(), info)
        return _sysinfo_cache[1]


# --- HTTP handlers ---


def _serve_bytes(handler: BaseHTTPRequestHandler, status: int, ctype: str,
                 data: bytes) -> None:
    handler.send_response(status)
    handler.send_header("Content-Type", ctype)
    handler.send_header("Content-Length", str(len(data)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(data)


def _serve_json(handler: BaseHTTPRequestHandler, status: int, obj: Any) -> None:
    _serve_bytes(handler, status, "application/json; charset=utf-8",
                 json.dumps(obj).encode("utf-8"))


def _read_body(handler: BaseHTTPRequestHandler) -> bytes:
    length = int(handler.headers.get("Content-Length", 0))
    if length > MAX_BODY_BYTES:
        raise ValueError("request body too large")
    return handler.rfile.read(length)


class CoderHandler(BaseHTTPRequestHandler):
    """Web server handler (control page + API)."""

    def log_message(self, format: str, *args: Any) -> None:
        pass  # keep logs quiet; sysinfo is polled frequently

    def do_GET(self) -> None:
        path = urllib.parse.urlsplit(self.path).path

        if path in ("/", "/index.html"):
            try:
                page = (STATIC_DIR / "index.html").read_bytes()
            except OSError:
                _serve_json(self, 404, {"error": "control page not found"})
                return
            _serve_bytes(self, 200, "text/html; charset=utf-8", page)
            return

        # Locally handled API routes take precedence over the proxy loop
        # so they can never be mistaken for upstream routes.
        if path == "/api/health":
            _serve_json(self, 200, {
                "status": "ok",  # control-plane liveness, not an inference probe
                "lock": _lock,
                "backend_online": _backend_online,
                "upstream_uncertain": _upstream_uncertain,
                "server_time": utc_now(),
            })
            return

        if path == "/api/status":
            _serve_json(self, 200, self._status_payload())
            return

        if path == "/api/agents":
            _serve_json(self, 200, self._agents_payload())
            return

        if path == "/api/sysinfo":
            _serve_json(self, 200, collect_sysinfo())
            return

        if path == "/api/model-metrics":
            _serve_json(self, 200, MODEL_METRICS.snapshot())
            return

        # Upstream-proxied GET routes (/api/tags, /api/ps, /api/version).
        proxy_get = {r["path"]: r for r in ROUTE_REGISTRY
                     if r["method"] == "GET" and r["path"] in ("/api/tags", "/api/ps", "/api/version")}
        if path in proxy_get:
            self._api_get(proxy_get[path])
            return

        _serve_json(self, 404, {"error": "not found"})

    def _api_get(self, route: dict) -> None:
        path = route["path"]
        try:
            if path == "/api/tags":
                status, _, body = _upstream_request("GET", "/api/tags",
                                                    timeout=10)
            elif path == "/api/ps":
                status, _, body = _upstream_request("GET", "/api/ps",
                                                    timeout=10)
            elif path == "/api/version":
                status, _, body = _upstream_request("GET", "/api/version",
                                                    timeout=10)
            else:
                _serve_json(self, 404, {"error": "not found"})
                return
        except UpstreamError as exc:
            _serve_json(self, 503, {"error": "upstream unavailable", "detail": str(exc)})
            return
        ctype = "application/json"
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _status_payload(self) -> dict[str, Any]:
        return {
            "server_time": utc_now(),
            "lock": _lock,
            "active_agent": _active_agent,
            "in_flight": _in_flight,
            "upstream_uncertain": _upstream_uncertain,
            "backend_online": _backend_online,
            "web": f"{WEB_HOST}:{WEB_PORT}",
            "guard": f"{GUARD_HOST}:{GUARD_PORT}",
            "upstream": f"{UPSTREAM_HOST}:{UPSTREAM_PORT}",
            "coder_model": CODER_MODEL,
            "agent_model": AGENT_MODEL,
            "clip_step": bool(CLIP_RELEASE_CMD),
            "last_operation": STORE.latest_operation(),
            "last_verified_load": STORE.latest_verified_load(),
            "sysinfo_warnings": collect_sysinfo().get("warnings", []),
        }

    def _agents_payload(self) -> dict[str, Any]:
        try:
            loaded = loaded_model_names()
        except UpstreamError:
            loaded = []
        return {
            "active_agent": _active_agent,
            "agents": [
                {
                    "agent": "coding",
                    "model": CODER_MODEL,
                    "guard_locked": True,
                    "loaded": CODER_MODEL in loaded,
                    "active": _active_agent == "coding",
                },
                {
                    "agent": "general",
                    "model": AGENT_MODEL,
                    "guard_locked": False,
                    "loaded": AGENT_MODEL in loaded,
                    "active": _active_agent == "general",
                },
            ],
        }

    def do_POST(self) -> None:
        path = urllib.parse.urlsplit(self.path).path

        try:
            body = _read_body(self)
        except ValueError as exc:
            _serve_json(self, 413, {"error": str(exc)})
            return

        if path == "/api/lock":
            self._handle_lock(body)
            return
        if path == "/api/load":
            self._handle_load(body)
            return
        if path == "/api/unload":
            self._handle_unload(body)
            return
        if path == "/api/recover":
            self._handle_recover(body)
            return
        if path == "/api/select-agent":
            self._handle_select_agent(body)
            return

        # Inference proxy routes (write control).
        if path in ("/api/chat", "/api/generate", "/api/show"):
            self._proxy_inference(path, body)
            return

        _serve_json(self, 404, {"error": "not found"})

    # --- write handlers ---

    def _parse_bool(self, body: bytes, key: str, default: bool) -> bool:
        try:
            data = json.loads(body) if body else {}
        except ValueError:
            data = {}
        value = data.get(key, default)
        return bool(value)

    def _start_receipt(self, action: str, target: str) -> str | None:
        try:
            return _begin_operation_receipt(action, target)
        except StoreError:
            _serve_json(self, 503, {
                "error": "operation_receipt_unavailable",
                "detail": "control action refused because its receipt could not be stored",
            })
            return None

    def _handle_lock(self, body: bytes) -> None:
        global _lock
        # Only the guard changes. The selected agent stays, and clearing an
        # uncertain backend is left to /api/recover.
        locked = self._parse_bool(body, "locked", True)
        operation_id = self._start_receipt("lock", "locked" if locked else "unlocked")
        if operation_id is None:
            return
        stage = "preflight"
        try:
            STORE.advance_operation(operation_id, "perform")
            stage = "perform"
            _lock = locked
            mark_dirty()
            save_state()
            STORE.finish_operation(
                operation_id, "verified", "verify",
                verification="guard_state_applied",
            )
            _serve_json(self, 200, {
                "locked": _lock, "active_agent": _active_agent,
                "operation_id": operation_id,
                "verified": True,
                "updated_at": utc_now(),
            })
        except Exception as exc:  # noqa: BLE001
            _fail_operation_receipt(operation_id, stage, "lock_update_failed")
            _serve_json(self, 503, {
                "error": "lock_update_failed",
                "detail": str(exc),
                "operation_id": operation_id,
                "updated_at": utc_now(),
            })

    def _handle_load(self, body: bytes) -> None:
        global _lock, _active_agent, _in_flight, _upstream_uncertain, _backend_online
        try:
            data = json.loads(body) if body else {}
        except ValueError:
            _serve_json(self, 400, {"error": "invalid JSON body"})
            return
        model = str(data.get("model", CODER_MODEL))
        auto_lock = data.get("auto_lock")
        keep_alive = data.get("keep_alive", -1)

        if auto_lock is True and model != CODER_MODEL:
            _serve_json(self, 400, {"error": "only the coding model can lock the guard on load"})
            return

        operation_id = self._start_receipt("load", model)
        if operation_id is None:
            return
        if not _claim():
            _block_operation_receipt(operation_id, "handoff_in_progress")
            _serve_json(self, 503, {
                "error": "handoff_in_progress",
                "detail": "an inference request is in flight; retry after it completes",
                "operation_id": operation_id,
            })
            return

        mark_dirty()
        save_state()

        start = time.time()
        stage = "preflight"

        def on_stage(next_stage: str) -> None:
            nonlocal stage
            STORE.advance_operation(operation_id, next_stage)
            stage = next_stage

        try:
            load_verified(model, keep_alive, on_stage=on_stage)
            MODEL_METRICS.record(model, load_duration_ns=int((time.time() - start) * 1e9),
                                 request=False)
            _backend_online = True
            _upstream_uncertain = False
            if auto_lock is True:
                _lock = True
                _active_agent = "coding"
            elif auto_lock is False:
                _lock = False
                _active_agent = "general"
            _in_flight = False
            mark_dirty()
            save_state()
            STORE.finish_operation(
                operation_id, "verified", "verify",
                verification="model_loaded_and_test_prompt_completed",
            )
            _serve_json(self, 200, {
                "model": model, "loaded": True, "verified": True,
                "operation_id": operation_id,
                "lock": _lock, "active_agent": _active_agent,
                "updated_at": utc_now(),
            })
        except ModelPreflightError as exc:
            _in_flight = False
            mark_dirty()
            save_state()
            _block_operation_receipt(operation_id, exc.reason)
            _serve_json(self, exc.status_code, {
                "error": exc.reason,
                "detail": str(exc),
                "operation_id": operation_id,
                "updated_at": utc_now(),
            })
        except Exception as exc:  # noqa: BLE001 (fail closed on load)
            _in_flight = False
            _upstream_uncertain = True
            mark_dirty()
            save_state()
            _fail_operation_receipt(operation_id, stage, "load_failed")
            _serve_json(self, 503, {
                "error": "load_failed",
                "detail": str(exc),
                "operation_id": operation_id,
                "updated_at": utc_now(),
            })

    def _handle_unload(self, body: bytes) -> None:
        global _lock, _active_agent, _in_flight, _upstream_uncertain, _backend_online
        try:
            data = json.loads(body) if body else {}
        except ValueError:
            _serve_json(self, 400, {"error": "invalid JSON body"})
            return
        model = str(data.get("model", ""))
        unlock = self._parse_bool(body, "unlock", False)

        operation_id = self._start_receipt("unload", model or "current")
        if operation_id is None:
            return
        if not _claim():
            _block_operation_receipt(operation_id, "handoff_in_progress")
            _serve_json(self, 503, {
                "error": "handoff_in_progress",
                "detail": "an inference request is in flight",
                "operation_id": operation_id,
            })
            return

        mark_dirty()
        save_state()
        stage = "preflight"

        try:
            if not model:
                model = next(iter(loaded_model_names()), "")
            if model:
                STORE.advance_operation(operation_id, "perform")
                stage = "perform"
                unload_upstream(model)
                STORE.advance_operation(operation_id, "verify")
                stage = "verify"
                _backend_online = True
            else:
                STORE.advance_operation(operation_id, "verify")
                stage = "verify"
            _in_flight = False
            if unlock:
                _lock = False
                _active_agent = "general"
            mark_dirty()
            save_state()
            STORE.finish_operation(
                operation_id, "verified", "verify",
                verification="model_absent_after_unload" if model else "no_model_was_loaded",
            )
            _serve_json(self, 200, {
                "model": model or None, "unloaded": True, "verified": True,
                "operation_id": operation_id,
                "lock": _lock, "active_agent": _active_agent,
                "updated_at": utc_now(),
            })
        except Exception as exc:  # noqa: BLE001
            _in_flight = False
            if stage == "preflight":
                _block_operation_receipt(operation_id, "unload_preflight_unavailable")
            else:
                _upstream_uncertain = True
                _fail_operation_receipt(operation_id, stage, "unload_failed")
            mark_dirty()
            save_state()
            _serve_json(self, 503, {
                "error": "unload_failed",
                "detail": str(exc),
                "operation_id": operation_id,
                "updated_at": utc_now(),
            })

    def _handle_recover(self, body: bytes) -> None:
        global _upstream_uncertain, _in_flight, _backend_online
        try:
            data = json.loads(body) if body else {}
        except ValueError:
            _serve_json(self, 400, {"error": "invalid JSON body"})
            return
        if not data.get("confirm"):
            _serve_json(self, 400, {"error": "confirm required"})
            return

        operation_id = self._start_receipt("recover", "upstream")
        if operation_id is None:
            return
        # Operator has independently verified upstream is idle/restarted; also
        # require a live version probe before clearing fail-closed state.
        ok = upstream_ok()
        if not ok:
            _backend_online = False
            mark_dirty()
            save_state()
            _block_operation_receipt(operation_id, "upstream_unreachable")
            _serve_json(self, 503, {
                "error": "recovery_verification_failed",
                "detail": "upstream did not answer the recovery probe",
                "operation_id": operation_id,
                "backend_online": False,
                "upstream_uncertain": _upstream_uncertain,
                "updated_at": utc_now(),
            })
            return

        stage = "preflight"
        try:
            STORE.advance_operation(operation_id, "perform")
            stage = "perform"
            _upstream_uncertain = False
            _in_flight = False
            _backend_online = True
            mark_dirty()
            save_state()
            STORE.advance_operation(operation_id, "verify")
            stage = "verify"
            STORE.finish_operation(
                operation_id, "verified", "verify",
                verification="operator_acknowledged_and_upstream_reachable",
            )
            _serve_json(self, 200, {
                "recovered": True,
                "operation_id": operation_id,
                "verified": True,
                "backend_online": _backend_online,
                "upstream_uncertain": _upstream_uncertain,
                "updated_at": utc_now(),
            })
        except Exception as exc:  # noqa: BLE001
            if stage == "preflight":
                _block_operation_receipt(operation_id, "recovery_receipt_advance_failed")
            else:
                _upstream_uncertain = True
                _in_flight = True
                mark_dirty()
                save_state()
                _fail_operation_receipt(operation_id, stage, "recovery_state_update_failed")
            _serve_json(self, 503, {
                "error": "recovery_failed",
                "detail": str(exc),
                "operation_id": operation_id,
                "backend_online": _backend_online,
                "upstream_uncertain": _upstream_uncertain,
                "updated_at": utc_now(),
            })

    def _handle_select_agent(self, body: bytes) -> None:
        global _lock, _active_agent, _in_flight, _upstream_uncertain, _backend_online
        try:
            data = json.loads(body) if body else {}
        except ValueError:
            _serve_json(self, 400, {"error": "invalid JSON body"})
            return
        agent = str(data.get("agent", ""))
        if agent not in ("coding", "general"):
            _serve_json(self, 400, {"error": "agent must be 'coding' or 'general'"})
            return

        model = CODER_MODEL if agent == "coding" else AGENT_MODEL
        operation_id = self._start_receipt("select-agent", model)
        if operation_id is None:
            return
        if not _claim():
            _block_operation_receipt(operation_id, "handoff_in_progress")
            _serve_json(self, 503, {
                "error": "handoff_in_progress",
                "detail": "an inference request is in flight",
                "operation_id": operation_id,
            })
            return

        mark_dirty()
        save_state()
        start = time.time()
        stage = "preflight"

        def on_stage(next_stage: str) -> None:
            nonlocal stage
            STORE.advance_operation(operation_id, next_stage)
            stage = next_stage

        try:
            load_verified(model, on_stage=on_stage)
            MODEL_METRICS.record(model, load_duration_ns=int((time.time() - start) * 1e9),
                                 request=False)
            _backend_online = True
            _upstream_uncertain = False
            _lock = agent == "coding"
            _active_agent = agent
            _in_flight = False
            mark_dirty()
            save_state()
            STORE.finish_operation(
                operation_id, "verified", "verify",
                verification="selected_model_loaded_and_test_prompt_completed",
            )
            _serve_json(self, 200, {
                "agent": agent, "model": model, "loaded": True, "verified": True,
                "operation_id": operation_id,
                "lock": _lock, "updated_at": utc_now(),
            })
        except ModelPreflightError as exc:
            _in_flight = False
            mark_dirty()
            save_state()
            _block_operation_receipt(operation_id, exc.reason)
            _serve_json(self, exc.status_code, {
                "error": exc.reason,
                "detail": str(exc),
                "operation_id": operation_id,
                "updated_at": utc_now(),
            })
        except Exception as exc:  # noqa: BLE001
            _in_flight = False
            _upstream_uncertain = True
            mark_dirty()
            save_state()
            _fail_operation_receipt(operation_id, stage, "handoff_failed")
            _serve_json(self, 503, {
                "error": "handoff_failed",
                "detail": str(exc),
                "operation_id": operation_id,
                "updated_at": utc_now(),
            })

    def _proxy_inference(self, path: str, body: bytes) -> None:
        global _in_flight, _upstream_uncertain
        if _lock:
            MODEL_METRICS.record_error(_request_model(body))
            _serve_json(self, 503, {
                "error": "coder_mode_locked",
                "detail": "control lock is set; inference POSTs are refused",
            })
            return
        if not _claim():
            _serve_json(self, 503, {
                "error": "model_busy",
                "detail": "an inference request is already in flight",
            })
            return
        mark_dirty()
        save_state()
        try:
            status, headers, data = _upstream_request("POST", path, body=body,
                                                       stream=False)
            if 200 <= status < 300:
                _record_response_metrics(_request_model(body), _response_metrics(data))
            _in_flight = False
            _upstream_uncertain = False
            mark_dirty()
            save_state()
            ctype = headers.get("Content-Type", "application/json")
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except UpstreamError as exc:
            _in_flight = False
            _upstream_uncertain = True
            mark_dirty()
            save_state()
            MODEL_METRICS.record_error(_request_model(body))
            _serve_json(self, 503, {
                "error": "upstream_error",
                "detail": str(exc),
            })


class GuardHandler(BaseHTTPRequestHandler):
    """Loopback guard: forwards inference POSTs when unlocked and idle."""

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def do_GET(self) -> None:
        path = urllib.parse.urlsplit(self.path).path
        if path in ("/api/tags", "/api/ps", "/api/version"):
            try:
                status, _, body = _upstream_request("GET", path, timeout=10)
            except UpstreamError as exc:
                _serve_json(self, 503, {"error": "upstream unavailable",
                                        "detail": str(exc)})
                return
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            _serve_json(self, 404, {"error": "not found"})

    def do_POST(self) -> None:
        global _in_flight
        path = urllib.parse.urlsplit(self.path).path
        if path not in ("/api/chat", "/api/generate", "/v1/chat/completions"):
            _serve_json(self, 404, {"error": "not found"})
            return
        if _lock:
            _serve_json(self, 503, {
                "error": "coder_mode_locked",
                "detail": "guard is locked; inference refused",
            })
            return
        try:
            body = _read_body(self)
        except ValueError as exc:
            _serve_json(self, 413, {"error": str(exc)})
            return
        if not _claim():
            _serve_json(self, 503, {
                "error": "model_busy",
                "detail": "an inference request is already in flight",
            })
            return
        try:
            status, headers, data = _upstream_request("POST", path, body=body,
                                                       timeout=UPSTREAM_TIMEOUT)
            _in_flight = False
            if 200 <= status < 300:
                _record_response_metrics(_request_model(body), _response_metrics(data))
            else:
                MODEL_METRICS.record_error(_request_model(body))
            ctype = headers.get("Content-Type", "application/json")
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except UpstreamError as exc:
            _in_flight = False
            _serve_json(self, 503, {
                "error": "upstream_error",
                "detail": str(exc),
            })


# --- CLI ---


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rpi-hailo-control-plane",
        description=(
            "Raspberry Pi 5 + AI HAT+ 2 (Hailo-10H) control plane starter "
            "template. CLI flags override the matching environment variable, "
            "which overrides the built-in default. Stdlib only."
        ),
    )
    parser.add_argument("--version", action="version", version="rpi-hailo-control-plane 0.1.0")
    parser.add_argument("--host", metavar="ADDR", default=None,
                        help="Web server bind host (env WEB_HOST, default 127.0.0.1)")
    parser.add_argument("--port", metavar="PORT", type=int, default=None,
                        help="Web server bind port (env WEB_PORT, default 8010)")
    parser.add_argument("--guard-host", metavar="ADDR", default=None,
                        help="Guard bind host (env GUARD_HOST, default 127.0.0.1)")
    parser.add_argument("--guard-port", metavar="PORT", type=int, default=None,
                        help="Guard bind port (env GUARD_PORT, default 8011)")
    parser.add_argument("--upstream-host", metavar="ADDR", default=None,
                        help="Upstream backend host (env UPSTREAM_HOST, default 127.0.0.1)")
    parser.add_argument("--upstream-port", metavar="PORT", type=int, default=None,
                        help="Upstream backend port (env UPSTREAM_PORT, default 8001)")
    parser.add_argument("--coder-model", metavar="NAME", default=None,
                        help="Coding model (env CODER_MODEL, default example-coder:1.5b)")
    parser.add_argument("--agent-model", metavar="NAME", default=None,
                        help="Agent model (env AGENT_MODEL, default example-agent:4b)")
    parser.add_argument("--state-file", metavar="PATH", default=None,
                        help="Persisted lock and in-flight state file "
                        "(env STATE_FILE, default state.json)")
    parser.add_argument("--hailortcli", metavar="PATH", default=None,
                        help="hailortcli binary path (env HAILORTCLI, default hailortcli)")
    parser.add_argument("--clip-release-cmd", metavar="CMD", default=None,
                        help="Command run before a model load (env CLIP_RELEASE_CMD, default none)")
    parser.add_argument("--clip-resume-cmd", metavar="CMD", default=None,
                        help="Command run after a model load (env CLIP_RESUME_CMD, default none)")
    parser.add_argument("--check", action="store_true",
                        help="Print effective configuration and exit without starting")
    return parser


def _cli_or_env(cli_value: Any, env_name: str, default: str | int) -> Any:
    """CLI flag > environment variable > built-in default."""
    if cli_value is not None:
        return cli_value
    return os.environ.get(env_name, default)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    global WEB_HOST, WEB_PORT, GUARD_HOST, GUARD_PORT
    global UPSTREAM_HOST, UPSTREAM_PORT
    global CODER_MODEL, AGENT_MODEL, STATE_PATH, HAILORTCLI
    global CLIP_RELEASE_CMD, CLIP_RESUME_CMD

    WEB_HOST = _cli_or_env(args.host, "WEB_HOST", "127.0.0.1")
    WEB_PORT = int(_cli_or_env(args.port, "WEB_PORT", "8010"))
    GUARD_HOST = _cli_or_env(args.guard_host, "GUARD_HOST", "127.0.0.1")
    GUARD_PORT = int(_cli_or_env(args.guard_port, "GUARD_PORT", "8011"))
    UPSTREAM_HOST = _cli_or_env(args.upstream_host, "UPSTREAM_HOST", "127.0.0.1")
    UPSTREAM_PORT = int(_cli_or_env(args.upstream_port, "UPSTREAM_PORT", "8001"))
    CODER_MODEL = _cli_or_env(args.coder_model, "CODER_MODEL", "example-coder:1.5b")
    AGENT_MODEL = _cli_or_env(args.agent_model, "AGENT_MODEL", "example-agent:4b")
    STATE_PATH = Path(_cli_or_env(args.state_file, "STATE_FILE",
                                  str(BASE_DIR / "state.json")))
    HAILORTCLI = _cli_or_env(args.hailortcli, "HAILORTCLI", "hailortcli")

    CLIP_RELEASE_CMD = _cli_or_env(args.clip_release_cmd, "CLIP_RELEASE_CMD", "")
    CLIP_RESUME_CMD = _cli_or_env(args.clip_resume_cmd, "CLIP_RESUME_CMD", "")

    if args.check:
        print("rpi-hailo-control-plane effective configuration:")
        print(f"  web:          {WEB_HOST}:{WEB_PORT}")
        print(f"  guard:        {GUARD_HOST}:{GUARD_PORT}")
        print(f"  upstream:     {UPSTREAM_HOST}:{UPSTREAM_PORT}")
        print(f"  coder model:  {CODER_MODEL}")
        print(f"  agent model:  {AGENT_MODEL}")
        print(f"  state file:   {STATE_PATH}")
        print(f"  receipt db:   {STORE.store_path}")
        print(f"  artifacts:    {STORE.artifacts_dir}")
        print(f"  hailortcli:   {HAILORTCLI}")
        print(f"  clip release: {CLIP_RELEASE_CMD or 'none'}")
        print(f"  clip resume:  {CLIP_RESUME_CMD or 'none'}")
        print(f"  config hash:  {config_hash()}")
        return 0

    load_state()
    verify_startup()
    # Open and migrate the receipt store before any listener can serve GETs.
    # --check returned above, so configuration inspection remains non-mutating.
    STORE.open()

    try:
        web_server = ThreadingHTTPServer((WEB_HOST, WEB_PORT), CoderHandler)
        guard_server = ThreadingHTTPServer((GUARD_HOST, GUARD_PORT), GuardHandler)
    except Exception:
        STORE.close()
        raise

    def shutdown(signum: int, _: Any) -> None:
        log(f"received signal {signum}, shutting down...")
        threading.Thread(target=web_server.shutdown, daemon=True).start()
        threading.Thread(target=guard_server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)

    guard_thread = threading.Thread(target=guard_server.serve_forever, daemon=True)
    guard_thread.start()

    log(f"rpi-hailo-control-plane web server listening on http://{WEB_HOST}:{WEB_PORT}")
    log(f"rpi-hailo-control-plane guard listening on http://{GUARD_HOST}:{GUARD_PORT}")
    log(f"upstream inference backend: http://{UPSTREAM_HOST}:{UPSTREAM_PORT}")
    log(f"config hash: {config_hash()}")

    try:
        web_server.serve_forever()
    finally:
        guard_server.server_close()
        web_server.server_close()
        STORE.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
