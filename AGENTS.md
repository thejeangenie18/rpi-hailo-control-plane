# rpi-hailo-control-plane

Starter template: a Raspberry Pi 5 (8 GB) + AI HAT+ 2 (Hailo-10H) control
plane, stdlib-only, for the Hailo dev community. The only hardware is the Pi and
the HAT, with no second machine on the LAN.

## Structure

- `server.py`: control plane with a ThreadingHTTPServer web listener (:8010) +
  loopback guard listener (:8011), route auth registry
  (public GET/HEAD vs login write control), upstream Ollama-compatible
  passthrough, sysinfo/hardware telemetry, fail-closed lock/load state in
  `state.json`.
- `static/index.html`: Agent DMV control page with a license plate masthead,
  service window and ticket stub, agent licenses, counter staff picker
  (`STAFF`), model inventory, hardware panel, SSE chat.
- `assets/`: README banner, social preview and standalone character SVGs. The
  character drawings must match the symbols in `static/index.html`.
- `tests/`: control-plane tests with a mock upstream; no real Pi/backend
  needed.
- `deploy/systemd/`, `deploy/nginx/`: example unit and reverse-proxy snippet
  (paths/users are placeholders).
- `CREDITS.md`: upstream attribution; `LICENSE`: MIT.

## Run

```
python3 server.py --check    # print effective config and exit (CLI > env > default)
python3 server.py            # start the control plane
```

## Tests

```
python3 -m unittest discover tests
```

## Route auth (read before adding write controls)

`ROUTE_REGISTRY` in `server.py` marks each route "public" (GET/HEAD read-only,
readable by any LAN device) or "login" (write control). Never make a GET route
change state. Mark new write controls in `static/index.html` with
`data-needs-login`. The template ships no login gate, so add one before exposing
write routes on the LAN.

## Engineering workflow

- Use [`docs/FEATURE_PLAN_TEMPLATE.md`](docs/FEATURE_PLAN_TEMPLATE.md) to scope
  control-plane, storage, and UI changes before implementation.
- Keep high-value invariants mapped to enforcement and tests in
  [`docs/ENGINEERING_CHECKLIST.md`](docs/ENGINEERING_CHECKLIST.md).
- For behavior, configuration, deployment, or documented-claim changes, append
  evidence-backed entries to local `CORRECTIONS.md` and sanitized
  `CORRECTIONS.example.md` in the same session. Do not silently rewrite older
  entries; keep machine-specific details out of the committed example.
