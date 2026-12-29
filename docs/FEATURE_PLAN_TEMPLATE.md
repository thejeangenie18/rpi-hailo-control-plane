# Feature and test plan: <short title>

> Copy this file for a proposed change. Replace the prompts, then keep the
> checklist with the change until its evidence is recorded.

- **Status:** proposed / in progress / verified
- **Related issue or decision:** <optional pointer>

## Goal and boundaries

- **User-visible result:** <what someone can observe>
- **In scope:** <behavior and files included>
- **Out of scope:** <nearby behavior deliberately unchanged>
- **Compatibility constraints:** <existing clients, state, config, or routes>

## Invariants to preserve or change

- <security, privacy, concurrency, reliability, and accessibility invariants>
- <link the enforcement/test map in `docs/ENGINEERING_CHECKLIST.md`>
- **Intentional invariant changes:** <none, or describe the new rule and why>

## Preflight and side-effect order

- **Preflight inputs:** <what must be checked before any mutation>
- **Mutation boundary:** <the exact first point after which state may change>
- **Preserve on refusal:** <model, guard, persisted state, and other values that must remain unchanged>
- **Concurrency / idempotence:** <busy behavior, duplicate requests, retry semantics>

## Postconditions and failure behavior

- **Success proof:** <observable evidence beyond an HTTP 200 or local flag>
- **Receipt / audit evidence:** <metadata recorded; explicitly exclude sensitive payloads>
- **Preflight failure:** <status, reason, and preserved state>
- **Post-mutation failure:** <uncertainty or recovery behavior; what the operator must verify>
- **Restart behavior:** <how incomplete work is recovered or reported>

## Route and UI access

- **Route/method:** <route and HTTP method, or none>
- **Registry class:** public read-only or login write control
- **GET side effects:** none; document otherwise only if the project rule is intentionally changed
- **UI control:** <selector/control; include `data-needs-login` for write controls>
- **Keyboard and announcements:** <activation path, focus behavior, and `role="status"` / alert behavior>

## Data and configuration

- **Schema/config changes:** <migration, environment variables, CLI flags, defaults>
- **Retention and privacy:** <what is stored, for how long/how many records, and what is excluded>
- **Template sanitization:** <confirm only synthetic/example values are committed>

## Verification plan

| Layer | Test or command | Expected evidence | Result |
|---|---|---|---|
| Unit/store | <focused test names> | <invariant and failure path> | Not run |
| Control plane | <mock-upstream route tests> | <status, preserved state, receipt> | Not run |
| Browser | <headless scenarios, keyboard, responsive state> | <visible label, accessible name/status, no overflow> | Not run |
| Static checks | `python3 server.py --check`; `git diff --check`; inline JS syntax check if applicable | <clean output> | Not run |
| Full suite | `python3 -m unittest discover tests` | <pass count and known warnings> | Not run |

## Documentation and corrections

- **Canonical docs to update:** <README/API/security/operations>
- **Correction entry:** add an evidence-backed entry to local `CORRECTIONS.md` and sanitized `CORRECTIONS.example.md` in the same session; preserve prior entries.
- **Evidence to cite:** <file/line, command output, test, or measurement>

## Completion checklist

- [ ] Preflight is before irreversible or externally visible side effects.
- [ ] Success and failure postconditions are explicit and covered by regression tests.
- [ ] Public GET/HEAD routes remain read-only; write controls retain the login marker.
- [ ] Receipts and logs avoid prompts, inference bodies, credentials, and private host details.
- [ ] Headless browser checks cover changed UI states and keyboard interaction.
- [ ] Canonical docs, invariant map, and both correction registers are aligned.
- [ ] Final diff is clean and sanitized.
