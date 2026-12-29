# Implementation guide — shipped pieces and open work

This guide began as a staged implementation plan. It is now a status and maintenance
reference for the current template. The snapshot below was checked against the code on
2026-12-29; phase sections distinguish shipped behavior from ideas that remain deferred.
No hostnames, credentials, personal paths, or private repository references appear here.

Target environment: Raspberry Pi 5, ARM64, Python 3 standard library, and AI HAT+ 2
(Hailo-10H) with hailo-ollama.

The core control plane uses Python standard-library components. Optional integrations
requiring third-party dependencies are separate and are not required for core operation.

---

## 0. Current implementation snapshot

| Concern | Current state | Evidence |
|---|---|---|
| Runtime state | `state.json`, written through a temporary file and replace | `server.py` (`save_state`) |
| Corrupt state | fails closed by locking and marking upstream state uncertain | `server.py` (`load_state`) |
| Concurrency | one `_busy_guard` lock and `_in_flight` flag | `server.py` |
| Routes | `ROUTE_REGISTRY` separates public reads from write controls | `server.py` |
| Metrics | in-memory; lost on restart | `server.py` (`ModelMetrics`) |
| Artifacts / hashes | SQLite metadata plus content-addressed blobs | `store.py` (`Artifacts`, `store_artifact`) |
| Fingerprint index | versioned SQLite run and file tables, with drift checks | `store.py` (`FingerprintRuns`, `Fingerprints`) |
| Backup / export | bundle creation and manifest-based verification | `scripts/backup.py` |
| SQLite | versioned migrations, currently schema version 3 | `store.py` (`SCHEMA_VERSION`) |
| Config | environment variables, CLI flags, and optional gitignored `scripts/config.sh` | `server.py`, `scripts/config.example.sh` |
| Tests | stdlib `unittest`; suite size changes as cases are added | `tests/` |

The storage, fingerprint, backup, and public corrections-register work described below
has shipped. Remaining work is called out as deferred or partial rather than presented
as an unstarted roadmap.

---

## 1. Phase status

The phases remain useful as a map of the work, but they are no longer a list of
unfinished deliverables:

| Phase | Status | What is shipped or still open |
|---|---|---|
| 1. SQLite artifact and hash store | Complete | Versioned migrations, integrity checks, and content-addressed artifacts |
| 2. Fingerprint index | Complete | SQLite fingerprints, drift findings, and verification |
| 3. Backup bundle | Complete | Copy-out bundle, manifest hashes, read-only verification, and recovery plan |
| 4. Optional backup tiers | Partial | External-drive and LAN tiers are implemented; cloud remains a separate reference script, not a live fallback tier |
| 5. Operator hardening | Partial | Config hash, startup checks, watchdog, and a hardened unit exist; pinned artifact-hash verification is not implemented |
| 6. Corrections register | Complete | Local ignored register and sanitized committed example are maintained separately |
| 7. Tests and CI | Partial | Unit/integration coverage and CI exist; the exploratory additions below are not all implemented |

The detailed sections below preserve design context. A paragraph marked as a
recommendation or open item is not a claim that the repository already implements it.

---

## Phase 1 — SQLite artifact and hash store

**Goal:** durable, content-addressed records for models, HEF artifacts, and prompts,
with a schema that refuses to drift silently.

### 1.1 Why SQLite and not more JSON

One codebase audited keeps 21 tables in one inline `CREATE TABLE IF NOT EXISTS` string
with no version table. `IF NOT EXISTS` never alters an existing table, so a schema
change silently breaks a database that already exists. Another keeps everything flat
JSON with no schema versioning at all. Both are cautionary tales.

The design worth copying uses a DDL-driven migration engine plus `hashlib` — no
dependencies, pure stdlib.

`sqlite3` is stdlib. Keep `state.json` for live runtime state (read on every request,
rewritten often); use SQLite for append-mostly records that must survive restarts and
be queryable.

### 1.2 Migration engine

Bootstrap DDL:

```sql
CREATE TABLE IF NOT EXISTS DatabaseIdentity (
    Id            INTEGER PRIMARY KEY CHECK (Id = 1),
    FormatName    TEXT NOT NULL,
    FormatVersion INTEGER NOT NULL CHECK (FormatVersion > 0)
);

CREATE TABLE IF NOT EXISTS SchemaMigrations (
    Version      INTEGER PRIMARY KEY,
    Name         TEXT NOT NULL,
    Checksum     TEXT NOT NULL CHECK (length(Checksum) = 64
                                     AND Checksum NOT GLOB '*[^0-9a-f]*'),
    AppliedAtUtc TEXT NOT NULL
);
```

Checksum = lowercase hex SHA-256 of the migration SQL text.

Fail-closed gates, all of which must refuse to start rather than improvise:

- Non-empty database with no `DatabaseIdentity` row → refuse.
- Latest recorded version greater than the code's version → refuse (forward drift).
- Any gap in `Version` → refuse.
- A migration whose recorded checksum differs from the file on disk → refuse.
- A migration that was renamed → refuse.

Apply all pending migrations inside **one transaction**, then run
`PRAGMA foreign_key_check` and abort if it returns anything.

### 1.3 Artifact table

Metadata only. Bytes live in a separate content-addressed directory. Write idiom:
`INSERT OR IGNORE`, then `SELECT Hash, Length, Kind` for that key, compare all three
against what was just written; any mismatch is an error, never an overwrite. Never
`REPLACE` or `UPDATE` an existing artifact row — a collision surfaces as an error.

```sql
CREATE TABLE IF NOT EXISTS Artifacts (
    ArtifactId  TEXT PRIMARY KEY,
    StorageKey  TEXT NOT NULL UNIQUE,
    Kind        TEXT NOT NULL,
    Hash        TEXT NOT NULL CHECK (length(Hash) = 64
                                     AND Hash NOT GLOB '*[^0-9a-f]*'),
    Length      INTEGER NOT NULL CHECK (Length >= 0),
    CreatedAtUtc TEXT NOT NULL,
    Note        TEXT
);
```

Content-addressed layout: `artifacts/<first-2-hex>/<sha256>`.

### 1.4 DDL-enforced invariants

Put the rules in `CHECK` clauses so the storage layer catches bugs application code
would miss:

- Hash columns: `length(Hash) = 64 AND Hash NOT GLOB '*[^0-9a-f]*'`.
- Any transition/audit log: `CHECK (NewVersion = OldVersion + 1)` plus
  `UNIQUE (RunId, NewVersion)` for a monotonic, non-repeating chain.
- State/reason coupling: a terminal or uncertain state requires a reason field.

### 1.5 Skip (deliberately over-engineered for one Pi)

Fencing tokens, CAS stage-commit protocols, retry-decision records, and multi-tenant
composite FKs. This is a single-user, single-process control plane. One concept worth
a code comment instead: *"an expired lease authorizes reconciliation, not new dispatch"*
— relevant to how `/api/recover` should behave.

### 1.6 Verification

```
python3 server.py --check          # store opens, migrations current, no drift
python3 -m unittest discover tests # new store tests pass
```

New tests: migration applies cleanly to an empty DB; checksum mismatch refuses; version
gap refuses; forward-drift refuses; artifact insert-then-verify round-trips; a
collision raises rather than overwrites.

---

## Phase 2 — Fingerprint index and drift detection

**Status: implemented in `store.py`.** The versioned SQLite `FingerprintRuns` and
`Fingerprints` tables record repo-relative paths, SHA-256 values, lengths, run metadata,
and `Proceed|Review|Block` verdicts. `fingerprint_files()` reports changed, new, and
removed paths; `verify_fingerprints()` re-hashes the recorded files. Backup creation can
export the index as `fingerprints.json`.

**Path rule:** every path in a committed or generated manifest is repo-relative. Keep
that invariant when extending the store or backup format; never serialize a machine's
absolute checkout path.

---

## Phase 3 — Copy-out backup bundle

**Status: implemented in `scripts/backup.py`.** Creation writes a bundle with state,
SQLite data, available artifacts, a fingerprint export, a manifest, and a recovery plan.
`--verify` re-hashes each file listed in the manifest. Missing optional artifacts and
fingerprints are findings; required bundle-stage errors stop creation.

### 3.1 Bundle contents

`state.json`, the SQLite database (use the `sqlite3` backup API, or copy the file after
a `PRAGMA wal_checkpoint(TRUNCATE)`), selected artifacts, and the fingerprint index.

### 3.2 Manifest

`manifest.json` with `releaseId`, `timestamp`, `packageDirectory`, `files[]`,
`findings[]`. Each file row: `{relativePath, sha256, lengthBytes, copiedAtUtc}` —
**destination** hashes, not source hashes, so the manifest describes what is actually
in the bundle. Schema name: `backup-package-1.0`.

### 3.3 Verify mode

`--verify` re-hashes every file listed in the manifest and compares its SHA-256 and
length, without changing the bundle. It does not currently reject unlisted extra files.
**`rsync --checksum` alone is not trustworthy verification** — the external and LAN tiers
hash the copied files independently and compare them with the bundle manifest.

### 3.4 Recovery plan

`recovery-plan.json` listing restore-critical inputs with `exists` + `sha256` per
artifact, a fixed `recoverySteps` runbook, and `destructiveActions: false`. Restore
order: preserve evidence first, review manifest findings, restore local copy, verify
SHA-256, only then point services at restored data.

### 3.5 Report shape

Bundle creation writes `report.json` and `report-readable.md` with per-step
`{name, required, status, durationSeconds, error}` data and a summary. `--verify` is
read-only but prints a concise result rather than writing that report pair. Creation and
tier operations support `--dry-run`.

### 3.6 Fail-closed tiering

Required creation-stage errors return non-zero. Missing optional artifacts or fingerprint
exports are recorded as findings. A failed configured external/LAN tier returns non-zero
and stops the tier chain; there is no live cloud fallback.

---

## Phase 4 — Optional backup tiers

**Status: external-drive and LAN tiers are implemented and off by default.** The cloud
script remains reference material and is not instantiated by `scripts/backup.py`.

Two runtime tiers are available, each independently optional:

1. **Local external drive** — a configured mount point. Pure `pathlib` copy + Phase 3
   manifest and verify. No new tools.
2. **LAN / remote host** — `rsync` or `scp` via `subprocess`. **Note:** this assumes
   system binaries beyond the Python standard library. No Python dependency, but not
   pure-stdlib either; document it as such and degrade gracefully when the binary is
   absent. Independent post-copy hash verification is mandatory (Phase 3.3).
3. **Cloud object storage** — **reference-only**. `scripts/backup_cloud.py` requires
   optional boto3 and runs separately; it is not wired into the live tier list. The old
   `--allow-s3-fallback` option was removed because it could not invoke this script.

Cloud integrity note: **an S3 ETag is an MD5 for multipart uploads, not a SHA-256.**
Store `x-amz-meta-sha256` on put, or re-download and hash. Never treat the ETag as
verification.

Retry discipline for any networked tier: bounded attempts (4), initial delay 2 s,
honour `Retry-After` on 429/5xx, endpoints from named config — never hardcoded, and
never allowed to gate a release.

---

## Phase 5 — Operator-surface hardening

**Status: partial.** Config identity, a startup check, subprocess timeouts, and a
systemd example are shipped. Pinned artifact-hash verification and the full run-record
proposed below are not.

### 5.1 `config_hash()`

`server.py` computes the first 16 hex characters of SHA-256 over the effective config
and reports it in startup output and `--check`. This is an operator comparison aid; it
does not prove that a model or artifact matches a pinned digest.

### 5.2 Startup verification

`verify_startup()` currently rejects an empty `HAILORTCLI` value. Synthetic model
placeholders are allowed for the template, and configured artifact hashes are not
verified. A run record containing model, prompt, schema, and version hashes remains
open work; don't describe it as an existing startup guarantee.

### 5.3 systemd example

The example now uses `StateDirectory=rpi-hailo-control-plane` for writable persistent
state under `/var/lib`, `ProtectSystem=strict`, `ProtectHome=read-only`, and explicit
resource limits. `PrivateDevices=false` is intentional: `hailortcli` must see the
physical Hailo device. Apply the target OS's device-node ownership/group policy to the
non-root service user. The unit's `HAILORTCLI` path is versioned and must match
`HAILORT_VERSION` in `scripts/config.sh`.

### 5.4 Subprocess bounds

`_run_text()` uses `subprocess.run()` with a timeout for short probes. The long-running
`hailortcli monitor` path uses `run_with_watchdog()` with a timer. The wrapper drains
stdout and stderr sequentially and kills the child when its timer expires; it does not
implement the proposed graceful drain-then-terminate sequence, and it is not used for
every external probe. Treat those as possible future hardening work, not shipped
behavior.

### 5.5 Request bounds

`MAX_BODY_BYTES` defaults to 1 MiB. `UPSTREAM_TIMEOUT` and `MODEL_LOAD_TIMEOUT` are
separate environment settings. The old `DRAIN_TIMEOUT` value was unused, so it was
removed rather than advertised as a working control.

---

## Phase 6 — Sanitized public corrections register

**Status: implemented.** The project keeps the working register local and ignored while
shipping a sanitized public example.

### 6.1 The split

- `CORRECTIONS.md` — local working register, excluded from version control.
- `CORRECTIONS.example.md` — committed, sanitized example for template users.

The example documents the `C-NN — YYYY-MM-DD` format and requires new entries to point
at corrections without rewriting earlier claims.

### 6.2 Format improvements to consider

The current example uses dated entries and evidence, but does not enforce every proposed
metadata field below. These are candidate conventions, not current guarantees:

- A closed status enum such as `Fixed` / `Fixed (unverified)` / `Open` / `Retracted`.
- A first-class "Validation not performed, and why" field.
- Dated retraction follow-ups instead of edits.
- Symbol and path citations rather than line numbers.
- Recurrence guidance and backfill tags for reconstructed entries.
- Commit messages that carry the correction id.

### 6.3 Sanitization rules for the committed example

Exclude personal names and identifiers, filesystem paths, hostnames, IPs, credentials,
organization references, and real model names except where the README's "Tested models"
section already names them. Evidence should cite repo-relative paths and commands only.

A per-rule coverage audit can improve this process: scan each ignore/sanitization
pattern, record credential-pattern exclusions, and state what was not searched.

### 6.4 Additional hygiene recommendations

These are not all implemented or enforced by CI:

- Keep cited evidence available and repo-relative where practical.
- Add a repository-wide test that every checked-in `*.json` file parses.
- Keep a tracked README in generated output directories where it helps users.
- Continue refusing to overwrite existing backup destinations.

---

## Phase 7 — Test and CI upgrades

**Status: partial.** The repository has `unittest` coverage for the store, backup tools,
control routes, mock-upstream failures, and a CI test/type-check step. The suggestions
below are not all shipped.

### 7.1 MockUpstream failure modes

The test fake is a real `ThreadingHTTPServer`. It now covers endpoint-specific `/api/ps`
failure as well as global HTTP failures, malformed JSON, and empty responses. Streaming
truncation, delayed streaming, incomplete non-stream responses, phantom models, and
`started`/`release` event controls remain unimplemented.

### 7.2 Fake hardware CLI

The test suite checks monitor-table parsing without Hailo hardware, but does not yet
exercise `hailortcli` via a fake executable. A fake CLI in a temporary directory could
cover process arguments, timeout behavior, and telemetry failure handling.

### 7.3 Static checkers as CI

CI runs the Python tests and pyright. The proposed pure-stdlib route-documentation,
XSS-sink, and dependency-pin checkers are not present.

### 7.4 Test the validators

Store migration/integrity and backup tampering paths have regression tests. There is no
repository-wide test that parses every checked-in JSON file, and the backup verifier
currently verifies manifest-listed files rather than rejecting unlisted extras.

### 7.5 Isolation discipline

Control-plane tests import the module with temporary environment paths, run local
servers on ephemeral ports, and exercise an unused port for connection-refused behavior.
They do not bind the production dashboard port.

---

## Appendix A — Patterns deliberately skipped

| Pattern | Why skipped |
|---|---|
| Fencing tokens, CAS stage-commit, retry-decision records | Multi-worker orchestration; over-engineered for one Pi |
| Multi-tenant composite FKs | Single-user control plane |
| Weighted scoring formulas in JSON | Keep honest `null` stubs instead of invented weights |
| boto3 / AWS Lambda / DynamoDB scaffolding | **Dependency**; reference material only |
| 1.6 GB model blobs in the working tree | The template correctly avoids this |
| Unused speculative guards | Don't ship dead scaffolding |

## Appendix B — External audit lessons

The following were confirmed in other audited repositories and informed this guide; they
are not claims that this repository has the same defects:

1. **A sanity check can iterate nothing.** One validator consumed `packagedFiles` while
   its producer wrote `files`, so it silently passed. This is why validator tests matter.
2. **`CREATE TABLE IF NOT EXISTS` is not a migration strategy.** It does not alter an
   existing table. This store uses explicit versioned migrations and checksums.
3. **Evidence can become a dangling pointer.** One project cited files under an ignored
   logs directory. Keep citations to stable, available paths or command output.
