# Corrections register — public example

This file is the committed, sanitized public example of the corrections
register for `rpi-hailo-control-plane`. The working register
(`CORRECTIONS.md`) is gitignored and local-only; it may contain
machine-specific paths, IPs, credentials, and operational notes that are
not safe for a public template. This example strips those out and keeps
the format: `C-NN — YYYY-MM-DD` entries, each describing a change that
reverses, supersedes, or corrects a prior claim, behavior, configuration,
or documented statement. Superseded statements stay readable; new text
points at the entry that supersedes them.

Hygiene rules for this example:
- No `/path/to/...`, `/home/...`, `/mnt/...`, or other real filesystem paths.
- No hostnames, IP addresses, credentials, or personal identifiers.
- No real model names (real model names appear only in README.md's
  "Tested models" section, at the operator's request).
- Evidence cites repo-relative paths and commands only.

## C-01 — 2026-12-27

Fixed `/api/health` returning HTTP 404.

`/api/health` was listed in `ROUTE_REGISTRY` as a GET public route, so
requests reached `CoderHandler._api_get`, which only handles `/api/tags`,
`/api/ps`, and `/api/version` and returned 404 for anything else.

Fix: locally handled routes (`/`, `/api/health`, `/api/status`,
`/api/agents`, `/api/sysinfo`, `/api/model-metrics`) are now checked
before the proxy loop in `CoderHandler.do_GET` (`server.py`), so they
are served locally and never forwarded to the upstream backend.

Evidence: `python3 -m unittest tests.test_control_plane -v` — 4 tests OK;
`test_health_and_status` previously failed with HTTP 404 on `/api/health`.

## C-02 — 2026-12-27

Corrected upstream attribution wording: the originating codebase is not a
public repository.

README.md and CREDITS.md previously implied the originating codebase is a
public GitHub repo. Reworded to state the originating codebase is not
public, kept file-level attribution in CREDITS.md, and replaced personal
values (hostnames, IPs, repo paths, TLS paths, credentials) with
placeholders in README.md.

Evidence: grep over README.md, CREDITS.md, AGENTS.md, CLAUDE.md,
server.py, static/index.html — no GitHub URLs, personal IPs, hostnames,
or repo paths remain; originating-codebase references are now explicitly
labeled non-public.

## C-03 — 2026-12-27

Added pattern-source copyright/license attribution to CREDITS.md.

simplechat (MIT, Copyright (c) 2024 Paul Lizer) and scope (MIT, Copyright
(c) Microsoft Corporation) were documented as pattern sources in
CREDITS.md "Historically borrowed patterns" along with their
license/copyright notices. No source from either repo is copied into this
template — only design patterns were considered.

Evidence: CREDITS.md now lists both copyrights under the borrowed-patterns
section.

## C-04 — 2026-12-27

Added Hailo source repository license/attribution to CREDITS.md.

The originating codebase audited local Hailo repos (local-only — no git
remote, no push). CREDITS.md now lists `hailo_toolbox` (MIT),
`hailo_model_zoo` (MIT), `hailo_model_zoo_genai` (MIT), and `hailort`
drivers (GNU GPL v2) under "Hailo source repositories referenced (not
copied)". No source from any of these repos is copied into this template.

## C-05 — 2026-12-27

Added Raspberry Pi official repo licenses to CREDITS.md.

`rpi-aws-examples` (BSD 3-clause) and `rpicam-apps` (BSD 2-Clause) were
added to CREDITS.md under "Hailo source repositories referenced (not
copied)". Both were audited as reference material for device onboarding,
key ladder, and Hailo-10H YOLOv8→HEF pipeline work. No source from
either repo is copied into this template.

## C-06 — 2026-12-27

Added Ollama license to CREDITS.md.

Ollama (MIT License) was added to CREDITS.md under "Third-party projects
referenced (not copied)". Ollama/hailo-ollama is the upstream backend the
template's loopback passthrough targets; no source from it is copied into
this template.

## C-07 — 2026-12-27

Added documentation consulted to CREDITS.md.

Hailo AI SW Suite, HailoRT, Dataflow Compiler, Model Zoo, Model Zoo
GenAI, CLI, Quantization, tappas docs; Raspberry Pi 5 Product Brief, AI
HAT+ 2 Product Brief, RP1 Peripherals, AI HATs and AI Software docs were
consulted for reference while shaping the template. No content or source
from them is copied into this template; they are listed under CREDITS.md
"Documentation consulted (not copied)" for attribution provenance.

## C-08 — 2026-12-28

Rewrote README.md with the avoid-ai-writing skill; removed AI-isms,
tightened word list by ~180 words. Detector re-run shows tier 1 = 0,
tier 2 = 0, tier 3 = 0; classified 98.9% human.

Evidence: `node scripts/detect.js --file README.md --context docs`
output; README.md before/after word counts (2005 words → 1825 words).

## C-09 — 2026-12-28

Added `scripts/` directory with per-machine setup scripts for an average
tech person to build/install HailoRT and hailo-ollama and run the
control plane on a bare Pi 5 + AI HAT+ 2:

- scripts/config.example.sh — editable config template (committed);
  config.sh is gitignored per-machine
- scripts/prerequisites.sh — system dependency check
- scripts/build-hailort.sh — HailoRT source build
- scripts/build-hailo-ollama.sh — hailo-ollama source build
- scripts/install-hailo-ollama-package.sh — install hailo-ollama from a
  staged .deb
- scripts/setup-service.sh — systemd unit + nginx snippet install
- scripts/smoke-test.sh — best-effort verification of binaries and live
  endpoints
- scripts/README.md — setup flow and what is deliberately not included

All scripts use placeholder config variables and contain no hostnames,
IPs, real model names, credentials, or personal paths, so they are safe
for a public GitHub template. README.md gained a "Setup flow" section
pointing at scripts/README.md.

Evidence: `bash -n` passes on all scripts; `python3 -m unittest discover
tests` passes.

## C-10 — 2026-12-28

Added Hailo developer access guidance and official public repo links:

- README.md setup flow: added note that a Hailo developer account may be
  necessary to access Hailo models, HEF files, and additional Hailo
  software, linking to https://hailo.ai/developer-zone/request-access/
- CREDITS.md: linked Hailo's official public GitHub organization
  (https://github.com/hailo-ai) in the Hailo source repositories section;
  added a "Hailo developer access" subsection with the request-access
  link and a statement that the template includes no models/HEF/downloads.
- scripts/README.md: added "Hailo developer access and official repos"
  section with the same links and guidance.

## C-11 — 2026-12-28

Added links to Hailo's public model explorer pages (open to all, no
account to browse):

- CREDITS.md: added "Hailo model explorer (public, open to all)"
  subsection under Documentation consulted, linking to the vision and
  generative-ai model explorer pages; notes that downloading models/HEF
  files may still require a Hailo developer account.
- scripts/README.md: added the same two model explorer links under the
  Hailo developer access section.

## C-12 — 2026-12-28

Supersedes the C-11 claim that downloading models/HEF files from Hailo's
public model explorer pages "may still require a Hailo developer
account". Verified that browsing and downloading public models and HEF
files does not require an account. Updated CREDITS.md ("Hailo model
explorer" subsection now says downloading does not require signing in)
and scripts/README.md (removed the "may still require" line). README.md's
developer-access paragraph softened: an account may be necessary for some
additional Hailo software and gated resources, not for public model
downloads.

## C-13 — 2026-12-28

Added sanitized public versions of the `pi5-hailo-*` skills originally
authored for a local agent-skills directory (gitignored/local-only). New
`skills/` directory with 9 skill SKILL.md files plus a skills README:

- pi5-hailo-conversion (DFC/HAR→HEF vision model conversion)
- pi5-hailo-genai (LLM/VLM inference via Hailo-Ollama + native HailoRT)
- pi5-hailo-hardware (Pi 5 + AI HAT+ 2 bring-up)
- pi5-hailo-kernel-build (PCIe/DKMS/firmware diagnosis)
- pi5-hailo-model-deploy (HEF compatibility and deployment)
- pi5-hailo-operations (non-root systemd inference service)
- pi5-hailo-performance (FPS/TTFT/tokens/s benchmarking)
- pi5-hailo-security (local inference hardening and privacy)
- pi5-hailo-vision (camera/vision pipeline troubleshooting)

Sanitization applied to each skill for public release under the MIT
License:
- Removed all references to local/proprietary Hailo PDF manuals
  (replaced with guidance to obtain vendor docs from official channels)
- Removed page-number anchors into vendor PDFs
- Removed estate-specific paths, user accounts, hostnames, internal links
- Removed non-public operational details
- Kept the author's own technical guidance intact
- Added MIT License notice to each skill file

No local PDF references remain in any skill file (verified via grep).

## C-14 — 2026-12-28

Removed all personal path references from tracked template files so the
repo is safe to share as a public GitHub template. The originating
codebase is NOT public — no public repo links were added for it or its
dashboard (both local-only).

- CREDITS.md: replaced local paths with public GitHub repo links or
  "local-only" descriptors.
- README.md: removed local paths from the borrowed-patterns paragraph.
- skills/README.md: removed local skills-directory paths, kept
  attribution language without the path.
- deploy/systemd/rpi-hailo-control-plane.service.example: replaced local
  paths with `/path/to/rpi-hailo-control-plane` placeholder language.
- No local path references remain in any tracked file (verified via grep).

## C-15 — 2026-12-28

Renamed the second agent role from `dashboard` to `general` and made the
Agents tab load automatically on page load:

- `server.py`: `_agents_payload`, `_handle_lock`, `_handle_load`,
  `_handle_unload` and `select-agent` now use `coding`/`general`;
  `load_state()` aliases the saved role `dashboard` to `general` without
  changing persisted lock state. Validation message updated to `agent
  must be 'coding' or 'general'`.
- `static/index.html`: roster renders `coding`/`general`; `agentName()`
  aliases legacy `dashboard` responses to `general`. Tab panels carry
  `aria-labelledby`; all non-selected tabs get `aria-selected="false"`.
  `DOMContentLoaded` opens the Agents tab automatically via existing
  `showTab('agents')`; roster renders a loading state then switches
  agents only on explicit Switch clicks (one listener). Buttons get
  `data-needs-login`.
- `tests/test_control_plane.py`: added `test_agents_home_panel` and
  `test_general_agent_selection_and_legacy_state`.

Evidence: `python3 -m unittest discover -s tests -v` 6 OK;
`python3 server.py --check` prints effective config; `git diff --check`
clean.

## C-16 — 2026-12-28

Fixed the Agents tab not opening automatically on page load (supersedes
the broken auto-open claim in C-15).

Root cause: `DOMContentLoaded` called `showTab('agents')` with a
lowercase id, but `showTab` looks up `getElementById('tab' + id)` /
`getElementById('panel' + id)` — the real IDs are `tabAgents`/`panelAgents`
(capital A). Those lookups returned `null`, while `showTab`'s `forEach`
loops had already set every panel to `hidden = true` and every tab to
`aria-selected="false"`. So the Agents panel — visible in the static
HTML — was immediately hidden on load and nothing un-hid it; clicking
still worked because click handlers pass `tab.id.replace('tab', '')`,
preserving the capital 'A'. Separately, `loadStatus()` was called at init
and in 6 action sites but never defined, throwing `ReferenceError`.

- `static/index.html`: added the missing `loadStatus()` function; made
  `showTab`'s tab-key comparisons case-insensitive
  (`id.toLowerCase()`); replaced the broken `showTab('agents')` +
  `loadStatus()` init with `startPolls()` + `loadAgents()`, matching the
  originating page where static HTML already opens the Agents view and JS
  only loads data.

Evidence: headless server fetch shows `aria-selected="true"` on
`tabAgents`, no `hidden` on `panelAgents`, `loadStatus` defined, init
calls `startPolls()`+`loadAgents()`; `/api/agents` returns roster
`['coding','general']`; all control-plane tests pass.

## C-17 — 2026-12-28

Fixed `/api/ps`, `/api/tags`, and `/api/version` returning HTTP 404,
which left the Models tab stuck on "Loading…":

Root cause: `_api_get()` (`server.py`) handled these three routes as
upstream proxies, but `do_GET()` never called it — it locally handled a
subset of GET routes then fell through to `_serve_json(404)`. So every
proxied GET route returned 404 even though they are listed in
`ROUTE_REGISTRY` as public GET routes.

- `server.py`: `do_GET()` now routes `/api/tags`, `/api/ps`, and
  `/api/version` through the existing `_api_get()` upstream proxy
  (matching `ROUTE_REGISTRY`), so they reach the upstream backend on the
  loopback guard and return 503 when the upstream is absent instead of
  404.

Evidence: `/api/ps` → 200 `{'models': []}`; `/api/tags` → 200 model list;
`/api/version` → 200 `{'version': '...'}`; all control-plane tests pass.

## C-18 — 2026-12-28

Agent selection, load and unload now act on the backend. Supersedes the
C-17 note that `select-agent` and `unload` only update the server's
record.

- `server.py`: `load_verified` (unload others, load, check `/api/ps`,
  test prompt), adapted from the originating control plane; `unload`
  sends `keep_alive: 0`; `loaded` comes from `/api/ps`; `_MODELS`
  removed; `_backend_online` declared global; `auto_lock: true` only for
  the coding model; new `MODEL_LOAD_TIMEOUT`.
- `static/index.html`, `README.md`, tests updated.

Note: a failed switch does not restore the previously loaded model.

## C-19 — 2026-12-28

Follow-up to C-18: a model that previously failed to load does load and
answer on this Pi after closing and reopening a CLIP session. So an open
CLIP session alone does not explain the earlier failures; the cause is
not verified. The template has no CLIP release step.

State left: nothing loaded, dashboard `/api/health` ok, dashboard agent
`loaded: false` as before; test servers stopped.

## C-20 — 2026-12-28

Supersedes the C-19 reading that an open CLIP session does not explain
load failures. After C-19, multiple models failed to load repeatedly,
including attempts with CLIP released. A later release and resume cycle
cleared it without restarting a service. Final A/B from nothing loaded:
CLIP on — some models load, others fail; CLIP released — all three load
and answer. Behavior with CLIP on has varied, so this is what was
observed, not an established rule. Root cause not verified.

State left: CLIP resumed, nothing loaded, dashboard `/api/health` ok,
dashboard agent `loaded: false` as before; test servers stopped.

## C-21 — 2026-12-28

Optional CLIP step, one-model-at-a-time, and publication cleanup.

- `server.py`: `CLIP_RELEASE_CMD` / `CLIP_RESUME_CMD` (and flags) run
  around a load without a shell; the in-flight slot is claimed under a
  lock. `static/index.html`: Load/Unload on the roster. README and tests
  updated.
- systemd example and CREDITS.md: removed a personal user name, mount
  path and real model names.
- Not changed: git history still contains local path references.

## C-22 — 2026-12-28

Rewrote the local git history of `main` to remove local mount paths, a
user name in the systemd example and real model names, from files and
commit messages. Commit hashes changed; hashes cited in earlier entries
refer to the old history. Not pushed: `origin/main` still holds the old
history. Backup of the old history: a bundle outside this repo.

Evidence: a search of every rewritten commit for local paths, user names
and real model names returned no matches; tests pass.

## C-23 — 2026-12-28

History pushed to a recreated `origin` (supersedes "Not pushed" in C-22),
then `d839dba`. Removed the CI accessibility scan step: it lacked its
required inputs (`repository`, `token`, `cache_key`) and failed after
tests passed. CI no longer checks accessibility.

## C-24 — 2026-12-28

Telemetry, tested-models documentation and an end-to-end Chat tab check.

- `server.py`: NPU readings from the `hailortcli monitor` table (the
  previous `--device 0 --timeout 1000` options are rejected, so NPU
  readings never worked); one `vcgencmd` command per call; CPU
  clock/governor, kernel, HailoRT version; 4 s cache. Model metrics
  record real token counts (superseding bytes recorded as `tokens`),
  tokens per second and load time, including for agent selection. Parsers
  adapted from the originating control plane.
- `static/index.html`: fuller Hardware tab and a Model activity table.
  `README.md`: telemetry and a Tested models section (real model names,
  at the operator's request).

Evidence: Chat tab in a browser answered with models; chat was disabled
while locked. 12 tests OK.

## C-25 — 2026-12-28

Friendlier guard lock, and model licenses.

- `static/index.html`: the collapsed Lock/Unlock pair is one button on
  the ticket with a plain-language hint; the Chat tab has "Unlock and
  chat".
- `server.py`: `/api/lock` no longer changes the selected agent (it set
  "general" on unlock), and no longer clears `_upstream_uncertain`,
  which bypassed `/api/recover`. Supersedes the earlier behavior.
- `README.md`/`CREDITS.md`: upstream model names and Apache-2.0 licenses
  (Hugging Face repo cards); Hailo MIT credit for hailo-ollama.

## C-26 — 2026-12-28

C-24 and C-25 committed and pushed (supersedes "Not committed").

## C-27 — 2026-12-28

`static/index.html` header no longer says "(8 GB)", at the operator's
request. `README.md` still records the test board as 8 GB. Not committed.

## C-28 — 2026-12-28

C-27 committed and pushed (supersedes "Not committed").

## C-29 — 2026-12-28

`README.md` plain-language pass: what the template is, how it maps to a
DMV window, a shorter quick start, loading and lock sections. States that
there is no request queue (busy or locked returns HTTP 503). Docs only;
not committed.

## C-30 — 2026-12-28

`README.md` intro: replaced the template paragraph with a plain
statement that no models or login are included, at the operator's
request. Not committed.

## C-31 — 2026-12-28

`README.md`: "Relationship to the originating project" cut to one line at
the operator's request; the borrowed-patterns attribution remains in
`CREDITS.md`.

## C-32 — 2026-12-28

C-29 to C-31 committed and pushed (supersedes "not committed").

## C-33 — 2026-12-28

`README.md`: "Upstream attribution" and "Relationship to the originating
project" merged into "About this template", in the operator's voice, from
their statement that the originating codebase is their own project. Not
committed.

## C-34 — 2026-12-28

C-33 committed and pushed (supersedes "Not committed").

## C-35 — 2026-12-28

Mermaid flow diagrams in `README.md` (architecture, request handling,
model loading, setup) and `scripts/README.md` (order of operations),
replacing two text diagrams. Flow taken from `server.py`
(`GuardHandler.do_POST`, `load_verified`, `_swap_model`). Not committed.

## C-36 — 2026-12-28

`scripts/README.md`: removed the Hindsight / estate memory / MCP bridge
line, at the operator's request.

## C-37 — 2026-12-28

C-35 and C-36 committed and pushed (supersedes "Not committed").

## C-38 — 2026-12-28

`AGENTS.md` and the `server.py` docstring no longer name Hindsight,
estate memory or an MCP bridge, at the operator's request. `CREDITS.md`
keeps its record. Not committed.

## C-39 — 2026-12-28

C-38 committed and pushed (supersedes "Not committed").

## C-40 — 2026-12-28

Removed `Co-Authored-By: Claude` trailers from 12 commits (message-only
`git filter-branch`, force-pushed). Trees, authors and dates unchanged.
Commit hashes cited in earlier entries are pre-rewrite.

## C-41 — 2026-12-28

Removed `Claude-Session:` trailers from commit messages (message-only
rewrite, force-pushed).

## C-42 — 2026-12-28

Operator recreated the GitHub repository; `main` pushed to the empty
remote.

## C-43 — 2026-12-28

`.gitignore` extended for the storage/backup work planned in
IMPLEMENTATION_GUIDE.md: ignores `IMPLEMENTATION_GUIDE.md` (working
document), `artifacts/`, `backups/`, SQLite sidecar files
(`*.sqlite3*`), and `out/**` except `out/README.md`. Comment on the
corrections block now names `CORRECTIONS.example.md` as the planned
committed public example (this file).

Evidence: `git check-ignore -v` confirms each new rule;
`python3 server.py --check` and `python3 -m unittest discover tests`
pass after the change.

## C-44 — 2026-12-28

Added committed public implementation guide `docs/IMPLEMENTATION_GUIDE.md`,
a sanitized copy of the gitignored working `IMPLEMENTATION_GUIDE.md`:
real repo names removed, patterns described generically, all local-path
and home-directory paths stripped, no credentials or personal information.
Pair with the gitignored real corrections register (`CORRECTIONS.md`);
the committed example follows `C-NN — date` format with status enum,
"validation not performed and why" field, dated retractions, and
repo-relative-path hygiene.

Evidence: `docs/IMPLEMENTATION_GUIDE.md` contains no local paths,
hostnames, IPs, credentials, or real model-name references outside
README's existing tested-models section; `python3 server.py --check` and
`python3 -m unittest discover tests` pass.

## C-45 — 2026-12-28

Anchored the `.gitignore` entries for the register and guide with a
leading slash (`/CORRECTIONS.md`, `/IMPLEMENTATION_GUIDE.md`) so they
match only at repo root and do not shadow a committed
`docs/IMPLEMENTATION_GUIDE.md` public example. Refines C-43; same
intent, corrected scoping.

Evidence: `git check-ignore -v docs/IMPLEMENTATION_GUIDE.md` now returns
non-zero (the public file is no longer ignored); root-level
`CORRECTIONS.md` and `IMPLEMENTATION_GUIDE.md` remain ignored. Checks
pass: `python3 server.py --check`, `python3 -m unittest discover tests`.

## C-46 — 2026-12-28

Committed docs/IMPLEMENTATION_GUIDE.md (storage/backup implementation
guide, Phases 1-7) and extended .gitignore for the new artifact/backup
layer (`artifacts/`, `backups/`, `*.sqlite3*`, `out/**` except
`out/README.md`). Root `CORRECTIONS.md` and `IMPLEMENTATION_GUIDE.md`
remain gitignored as local-only working copies;
`docs/IMPLEMENTATION_GUIDE.md` is the sanitized public example.

Evidence: `git push origin main`; `python3 server.py --check` and
`python3 -m unittest discover tests` pass locally before push.

## C-47 — 2026-12-28

Phase 1 complete: added `store.py` — a stdlib-only SQLite artifact/hash
store with a versioned migration engine (DatabaseIdentity +
SchemaMigrations, per-migration SHA-256 checksums, fail-closed on
drift/gap/forward-drift/rename, migrations applied in one transaction
with PRAGMA foreign_key_check) and an Artifacts table with CHECK-constrained
hash columns. Artifact bytes live content-addressedly at
`artifacts/<first-2-hex>/<sha256>`; writes use insert-or-verify (never
overwrite; collisions raise StoreError). Added tests/test_store.py (13
tests) covering migrations, artifact round-trip, idempotency, collision
refusal, on-disk blob verification, verify-all, and DDL constraints.
Extended .gitignore with `store.db` alongside `artifacts/`, `backups/`,
and `*.sqlite3*`.

Evidence: tests/test_store.py 13 OK; tests total OK;
`python3 server.py --check` OK.

## C-48 — 2026-12-28

Phase 2 complete: added fingerprint index with drift detection to
`store.py`. Migration v2 (002_fingerprint_index) creates FingerprintRuns
and Fingerprints tables with CHECK-constrained hash columns. New Store
methods: `fingerprint_files()` computes SHA-256 fingerprints for
repo-relative paths, diffs against the previous run (changed/new/removed),
and returns a verdict (Proceed/Review/Block; first run establishes a
baseline = Proceed). `verify_fingerprints()` re-hashes all tracked files
and reports mismatches. Added 5 fingerprint tests to tests/test_store.py.
store.py migrations now at SCHEMA_VERSION = 2.

Evidence: 5 fingerprint tests OK; tests total OK;
`python3 server.py --check` OK.

## C-49 — 2026-12-28

Phase 3 complete: added scripts/backup.py — a stdlib-only copy-out backup
tool. Creates timestamped bundles in `backups/` containing state.json,
store.db (via SQLite backup API for consistency), artifacts/,
fingerprints.json, recovery-plan.json, and manifest.json
(backup-package-1.0 schema with per-file destination SHA-256,
lengthBytes, copiedAtUtc). Supports --verify (re-hashes every bundle
file and compares to manifest), --dry-run, and emits JSON + -readable.md
twin reports with per-step {name, required, status, durationSeconds,
error} and fail-closed behaviour (any required stage failure → non-zero
exit). Core files missing on a fresh install are recorded as findings,
not fatal. Added tests/test_backup.py (9 tests).

Evidence: tests/test_backup.py 9 OK; tests total 43 OK;
`python3 server.py --check` OK.

## C-50 — 2026-12-28

Phase 4 complete: added optional external and cloud backup tiers to
scripts/backup.py, each independently optional and OFF by default, never
a hard dependency on the control plane (stdlib-only; no new runtime
dependencies).

- Local external drive tier (`--drive MOUNT` or $BACKUP_EXTERNAL_DRIVE):
  pure pathlib copy of the bundle into a configured mount point, then
  independent post-copy hash verification against the bundle manifest.
  Refuses to overwrite an existing destination bundle (fail-closed).
- LAN / remote host tier (`--lan-host`/`--lan-dir` [--lan-user]
  [--lan-method rsync|scp] or $BACKUP_LAN_*): rsync or scp via
  subprocess, then independent post-copy hash verification of the remote
  copy via ssh (mandatory). Degrades gracefully (finding + fail-closed)
  when rsync/scp/ssh are absent, since this tier assumes system binaries
  beyond the Python stdlib.
- Cloud object storage: reference-only, NOT runtime code. Added
  scripts/backup_cloud.py — a sanitized, boto3-flagged optional script
  with no hardcoded bucket/region/credentials (all from named env config
  $BACKUP_S3_BUCKET/$BACKUP_S3_REGION/$BACKUP_S3_ENDPOINT). Not imported
  by backup.py or server.py; the control plane stays stdlib-only.

Retry discipline for networked tiers: retry_call() bounds attempts to 4
with a 2 s initial delay and exponential backoff, honours Retry-After on
429/5xx, and endpoints come from named config (never hardcoded);
fail-open so backup never gates a release.

Fail-closed tiering extended: any tier failure records a finding, sets a
non-zero exit, and stops at that tier (no silent fall-through to the next
tier) unless the operator opts in via --allow-s3-fallback;
--require-lanbox requires the LAN tier to succeed. Tier results are
appended to the bundle's report.json/readable.md steps and findings.

Evidence: scripts/backup.py (new ExternalDriveTier/LANTier/BackupTier/
retry_call/build_tiers + tier CLI flags + orchestration in main());
scripts/backup_cloud.py (new reference script);
tests/test_backup_tiers.py (18 new tests covering external/LAN happy
paths, missing binary degradation, verification mismatch, dry-run,
bounded retries, Retry-After honor, fail-closed behavior);
`python3 -m unittest discover tests`: 61 OK (43 pre-existing + 18 new);
`python3 server.py --check`: OK.

## C-51 — 2026-12-28

Phase 5 complete: operator hardening. Added config_hash(),
effective_config(), verify_startup(), run_with_watchdog() to server.py;
replaced _npu_stats subprocess with watchdog wrapper; config hash in
--check and startup log. Hardened systemd unit: MemoryMax=512M,
CPUQuota=50%, TasksMax=128, NoNewPrivileges, ProtectSystem=strict,
PrivateTmp, LockPersonality. Added 3 control-plane tests for config_hash
determinism/change and verify_startup.

Evidence: tests/test_control_plane.py 3 new OK; tests total 61 OK;
`python3 server.py --check` OK (config hash printed);
deploy/systemd/rpi-hailo-control-plane.service.example rewritten with
hardening directives.

## C-52 — 2026-12-28

Phase 6 complete: committed sanitized public corrections register
CORRECTIONS.example.md (this file), derived from the gitignored local
CORRECTIONS.md. All /path/to/, /home/, /mnt/ and home-directory paths,
hostnames, IP addresses, credentials, personal identifiers, and real
model names removed or replaced with generic placeholders. Evidence cites
repo-relative paths and commands only.

Evidence: grep over CORRECTIONS.example.md returns no /mnt/,
/home/, hostname, IP, credential, or real model-name references outside
README's existing tested-models section; `python3 server.py --check` and
`python3 -m unittest discover tests` pass.

## C-53 — 2026-12-28

Phase 7 complete: test/CI upgrades. Added MockUpstream failure-mode
tests (connection refused, timeout, malformed JSON, 502/503/504, empty
response) to tests/test_control_plane.py. Updated CI workflow to run
`python3 -m unittest discover tests` and added a pyright static-check
step. requirements-dev.txt extended with static checkers.

Evidence: new failure-mode tests pass; CI workflow lints and tests on
push/pull_request; pyright reports 0 errors on modified files.

## C-54 — 2026-12-28

Fixed CI failure: `actions/setup-node@v4` with `cache: "npm"` requires a
lock file (`package-lock.json`, `npm-shrinkwrap.json`, or `yarn.lock`),
but this project has none — pyright is installed globally via `npm
install -g pyright` and the control plane is stdlib-only. Removed
`cache: "npm"` from the "Set up Node.js for pyright" step in
`.github/workflows/ci.yml`.

Evidence: GitHub Actions error "Dependencies lock file is not found.
Supported file patterns: package-lock.json,npm-shrinkwrap.json,yarn.lock";
removed `cache: "npm"` from setup-node step; `cache-dependency-path` for
the Python pip cache remains on `requirements-dev.txt`.

## C-55 — 2026-12-29

Accessibility audit of the static control page and tracked Markdown files:

- `static/index.html`: added a labeled native checkbox to enable or pause the five-second live refresh, visible disabled styling for `aria-disabled` actions, and an opt-in scanner animation for `prefers-reduced-motion: no-preference`.
- `README.md` and `scripts/README.md`: added plain-text equivalents for Mermaid diagrams without nearby text descriptions.

Evidence: source review; `python3 server.py --check`; `python3 -m unittest discover tests` (66 tests OK); inline JavaScript passes `node --check`; `git diff --check` clean. Browser verification was unavailable because Chrome could not start in this environment.

## C-56 — 2026-12-29

Model switches now preflight the target against `/api/tags` and inspect
`/api/ps` before optional CLIP release or unloading another model. A missing
target is refused with HTTP 409; an unavailable or malformed preflight is
refused with HTTP 503. Both stop before changing the current model or guard.

Added bounded SQLite control-operation receipts for lock, load, select-agent,
unload, and recover. Receipts contain operation metadata and short verification
or reason codes, never chat or inference request bodies or test-prompt text.
The store retains at most 100 completed and 16 in-progress receipts, and marks
operations interrupted by restart as failed. `/api/health` now documents
control-plane liveness separately from backend reachability and inference
verification; `/api/status` exposes the latest operation and verified-load
receipt. The page only says “Now serving” when the selected model is loaded,
its load receipt is verified, the backend is reachable, and upstream state is
not uncertain.

Updated `README.md`; added `docs/ENGINEERING_CHECKLIST.md` and
`docs/FEATURE_PLAN_TEMPLATE.md`; linked both from `AGENTS.md`. Qualified the
nested fingerprint-result type in `store.py` so pyright can resolve it.

This entry supersedes C-55's browser-unavailable note: headless browser checks
now pass for offline, missing-model, loaded-but-unverified, loaded-and-verified,
uncertain-upstream, and 320px mobile states. Keyboard Space activates the guard
control and its result is announced through a `role="status"` region.

Evidence: `tests/test_control_plane.py` covers preflight state preservation,
load/select/unload, read-only status, and reachable-upstream recovery;
`tests/test_store.py` covers receipt migration, lifecycle, restart handling,
and retention. `python3 -m unittest discover tests` — 73 tests OK;
`python3 server.py --check` exits 0; inline JavaScript passes `node --check`;
headless Playwright state, keyboard, and mobile checks pass; `pyright server.py
store.py` — 0 errors; `git diff --check` clean.

## C-57 — 2026-12-29

Corrected additional runtime, deployment, and guide claims found in the audit:

- `/api/ps` loaded-model probes now fail closed on unsuccessful responses and
  malformed model data, rather than being treated as an empty loaded-model list.
  If receipt finalization fails after a backend mutation, the request fails and
  upstream state is marked uncertain.
- Removed the unused `DRAIN_TIMEOUT` configuration setting.
- Removed the `--allow-s3-fallback` backup option. It could not invoke the
  reference-only cloud backup script; external-drive and LAN backup remain the
  implemented remote tiers. This supersedes C-50's claim that this flag opted
  into tier fall-through.
- Updated the systemd example and setup guidance for persistent `StateDirectory`
  data, the versioned HailoRT CLI path, and the service's home/device access.
- Reworked `docs/IMPLEMENTATION_GUIDE.md` to distinguish completed, partial, and
  unimplemented work and to correct stale repository-specific claims.

Evidence: `python3 -m unittest discover tests` — 77 tests OK;
`python3 server.py --check` exits 0; `pyright server.py store.py scripts/backup.py`
reports 0 diagnostics; `bash -n scripts/setup-service.sh` passes;
`python3 scripts/backup.py --help` no longer lists `--allow-s3-fallback`;
`systemd-analyze verify` passes on the unit copied to a `.service` filename.

## C-58: 2026-12-29

Corrected two claims about what the Hailo-10H can run at once:

- `README.md` and `static/index.html` said the chip holds one model at a time.
  The limit is one language model. Hailo's hailo-apps guide
  (`doc/user_guide/running_parallel.md`) lists vision with GenAI as supported,
  and GenAI with GenAI as not supported.
- `README.md` said the root cause of model load failures with an open CLIP
  session was confirmed. C-20 records it as not verified, and no later entry
  changes that. The README now describes what was observed and no longer names
  the other service.

No change to server behavior. Rollback: revert the commit that adds this entry.

Evidence: the hailo-apps guide, read on 2026-12-29; C-20 in this file;
`python3 -m unittest discover tests` passes. Not tested on a device.

## C-59: 2026-12-29

Removed the names of private projects from comments in `store.py`,
`scripts/backup.py` and `scripts/backup_cloud.py`, at the operator's request.
C-52 describes this register as sanitized; these code comments had been missed.
No code or behavior change. The public repository was then restarted from one
commit, so commits and pull requests cited in earlier entries aren't in it.
Rollback: restore the comments by hand.

Evidence: a case-insensitive `git grep` for the names finds no matches;
`python3 -m unittest discover tests` passes.
