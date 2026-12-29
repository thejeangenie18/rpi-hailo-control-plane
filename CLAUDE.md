# rpi-hailo-control-plane

Starter template control plane for Raspberry Pi 5 + AI HAT+ 2 (Hailo-10H).
Stdlib-only (zero external dependencies).

## Project orientation

- `README.md` is the canonical current-behavior doc.
- `server.py` is the control plane; `static/index.html` the control page;
  `tests/` the control-plane tests.
- Template ships synthetic/example data only: no hostnames, IPs, real model
  names, credentials, or personal paths.
- No login gate: `ROUTE_REGISTRY` in `server.py` marks routes "public"
  (GET/HEAD read-only) or "login" (write control). Never make a GET route
  change state; mark new write controls in `static/index.html` with
  `data-needs-login`.

## Corrections register

Behavior, configuration, deployment, or documented-claim changes must append an
entry to `CORRECTIONS.md` in the same session, citing evidence (commit hash,
file path, command + output, or measurement). Never silently rewrite an old
claim recorded there; point the new text at the entry instead.

## Running and testing

```
python3 server.py --check
python3 -m unittest discover tests
```
