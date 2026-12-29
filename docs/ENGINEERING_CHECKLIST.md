# Engineering invariants and test map

Use this checklist when changing control routes, model handoffs, persistent
state, readiness claims, or the browser UI. If a change intentionally alters an
invariant, record the new invariant and its regression test here.

| Invariant | Enforcement point | Regression evidence |
|---|---|---|
| Public `GET`/`HEAD` routes are read-only; writes stay registered as login controls and their UI actions carry `data-needs-login`. | `ROUTE_REGISTRY` and `CoderHandler` in `server.py`; controls in `static/index.html`. | `test_health_and_status` checks that reading status does not write to SQLite. Review route methods and markers for every new control. |
| A model switch checks the requested model in `/api/tags` and reads `/api/ps` before CLIP release or unloading any model. A preflight refusal leaves the loaded model and guard unchanged. | `available_model_names()` and `load_verified()` in `server.py`. | `test_missing_model_preflight_preserves_current_model_and_guard`; also exercise an unavailable/malformed preflight in the mock-upstream suite when changing that path. |
| A load is verified only after the target appears in `/api/ps` and a test prompt completes. A backend-loaded listing by itself is not proof of successful inference. | `_swap_model()` and load/select handlers in `server.py`. | `test_load_unload` and `test_select_and_unload_reach_the_backend`; browser states distinguish loaded-but-unverified from verified. |
| Failures distinguish a blocked preflight from a failure after mutation. Post-mutation uncertainty is fail-closed and cannot be cleared by locking or merely reading status. | Receipt outcome handling and `_upstream_uncertain` in `server.py`; `/api/recover` probes the backend before clearing it. | `test_lock_keeps_agent_and_uncertainty`; `test_recover_requires_reachable_upstream_and_records_receipt`. |
| Every state-changing control operation leaves a bounded, durable metadata receipt; request prompts, chat bodies, and inference payloads are not stored in the receipt. | `Store` migrations and receipt methods in `store.py`; write handlers in `server.py`. | `test_operation_receipt_round_trip`, `test_restart_marks_in_progress_operation_failed`, `test_operation_receipts_are_bounded`, and `test_in_progress_operation_count_is_bounded`. |
| The receipt store is ready before listeners serve requests, while `--check` stays non-mutating. | Startup and shutdown in `server.py`. | `test_check_prints_effective_config_without_opening_store`; run `python3 server.py --check`. |
| “Now serving” is an inference-readiness claim, not just process health or backend reachability. It requires a reachable backend, no uncertain-upstream state, the selected model in `/api/ps`, and a matching verified-load receipt. | `/api/health` and `/api/status` in `server.py`; readiness rendering in `static/index.html`. | Headless browser checks: control plane offline, selected model missing, loaded-but-unverified, loaded-and-verified, and uncertain upstream. |
| Dynamic action feedback remains announced, and actions work from the keyboard. Layout should reflow at 320 CSS px without horizontal scrolling. | Native controls, `role="status"` regions, tab handlers, and responsive CSS in `static/index.html`. | Headless browser check: activate the guard button with Space, verify its status announcement, inspect the accessible role/name, and check 320px reflow. |
| The public template contains synthetic/example data only, not machine-specific values or credentials. | Tracked examples, tests, and documentation. | Search the final diff and run `git diff --check`; keep local operational detail only in ignored files. |

## Before finishing a behavior or configuration change

- [ ] Run `python3 server.py --check`.
- [ ] Run `python3 -m unittest discover tests`.
- [ ] Check changed inline JavaScript with `node --check` and run headless browser checks for changed UI behavior.
- [ ] Review `git diff --check` and confirm public GET routes remain read-only.
- [ ] Update the canonical behavior documentation and this map if the invariant changed.
- [ ] Append an evidence-backed entry to local `CORRECTIONS.md` and the sanitized `CORRECTIONS.example.md`; do not rewrite earlier entries.
- [ ] Check the public diff for hostnames, IP addresses, credentials, personal paths, and non-example model names.
