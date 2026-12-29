#!/usr/bin/env python3
"""Durable artifact and hash store for rpi-hailo-control-plane.

SQLite (stdlib `sqlite3`) store for content-addressed artifact records:
models, HEF artifacts, prompts, and anything else that must survive
restarts and be queryable. Keeps `state.json` for live runtime state;
this store is for append-mostly, integrity-verified records.

Design notes:

* DDL-driven migration engine with a checksum per migration, applied in
  one transaction, fail-closed on drift (no silent schema breaks).
* Hash columns carry CHECK constraints (length 64, hex only) so the
  storage layer catches what application code would miss.
* Artifacts are metadata-only in the table; bytes live in a separate
  content-addressed directory (`artifacts/<first-2-hex>/<sha256>`).
* Write idiom: insert-or-ignore, then read back and compare hash +
  length + kind; any mismatch is an error, never an overwrite.

No external dependencies: Python 3 stdlib only.
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
STORE_PATH = Path(os.environ.get("STORE_FILE", str(BASE_DIR / "store.db")))
ARTIFACTS_DIR = Path(os.environ.get("ARTIFACTS_DIR", str(BASE_DIR / "artifacts")))

SCHEMA_VERSION = 3
FORMAT_NAME = "rpi-hailo-control-plane"
MAX_IN_PROGRESS_OPERATIONS = 16
MAX_COMPLETED_OPERATIONS = 100

# Canonical migrations: (version, name, sql).  Ordered by version.
# Checksum = sha256(sql) stored at apply time; drift checks compare the
# recorded checksum against this canonical text.
MIGRATIONS: list[tuple[int, str, str]] = [
    (
        1,
        "001_initial_schema",
        """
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

CREATE TABLE IF NOT EXISTS FingerprintRuns (
    RunId          TEXT PRIMARY KEY,
    GeneratedAtUtc TEXT NOT NULL,
    Generator      TEXT NOT NULL,
    HashAlgorithm  TEXT NOT NULL,
    SchemaVersion  TEXT NOT NULL,
    Verdict        TEXT NOT NULL CHECK (Verdict IN ('Proceed', 'Review', 'Block')),
    FindingsCount  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS Fingerprints (
    Path          TEXT PRIMARY KEY,
    Sha256        TEXT NOT NULL CHECK (length(Sha256) = 64
                                       AND Sha256 NOT GLOB '*[^0-9a-f]*'),
    LengthBytes   INTEGER NOT NULL CHECK (LengthBytes >= 0),
    RecordedAtUtc TEXT NOT NULL,
    RunId         TEXT NOT NULL,
    FOREIGN KEY (RunId) REFERENCES FingerprintRuns(RunId)
);
""",
    ),
    (
        2,
        "002_fingerprint_index",
        """
CREATE TABLE IF NOT EXISTS FingerprintRuns (
    RunId          TEXT PRIMARY KEY,
    GeneratedAtUtc TEXT NOT NULL,
    Generator      TEXT NOT NULL,
    HashAlgorithm  TEXT NOT NULL,
    SchemaVersion  TEXT NOT NULL,
    Verdict        TEXT NOT NULL CHECK (Verdict IN ('Proceed', 'Review', 'Block')),
    FindingsCount  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS Fingerprints (
    Path          TEXT PRIMARY KEY,
    Sha256        TEXT NOT NULL CHECK (length(Sha256) = 64
                                       AND Sha256 NOT GLOB '*[^0-9a-f]*'),
    LengthBytes   INTEGER NOT NULL CHECK (LengthBytes >= 0),
    RecordedAtUtc TEXT NOT NULL,
    RunId         TEXT NOT NULL,
    FOREIGN KEY (RunId) REFERENCES FingerprintRuns(RunId)
);
""",
    ),
    (
        3,
        "003_operation_receipts",
        """
UPDATE DatabaseIdentity SET FormatVersion = 3 WHERE Id = 1;

CREATE TABLE OperationReceipts (
    OperationId    TEXT PRIMARY KEY,
    Action         TEXT NOT NULL CHECK (Action IN ('load', 'select-agent', 'unload', 'recover', 'lock')),
    Target         TEXT NOT NULL CHECK (length(trim(Target)) > 0),
    ConfigHash     TEXT NOT NULL CHECK (length(ConfigHash) = 16
                                        AND ConfigHash NOT GLOB '*[^0-9a-f]*'),
    StartedAtUtc   TEXT NOT NULL,
    CompletedAtUtc TEXT,
    Stage          TEXT NOT NULL CHECK (Stage IN ('preflight', 'perform', 'verify')),
    Outcome        TEXT NOT NULL CHECK (Outcome IN ('in_progress', 'blocked', 'verified', 'failed')),
    Reason         TEXT,
    Verification   TEXT,
    CHECK (
        (Outcome IN ('blocked', 'failed') AND Reason IS NOT NULL AND length(trim(Reason)) > 0)
        OR (Outcome NOT IN ('blocked', 'failed') AND Reason IS NULL)
    ),
    CHECK (
        (Outcome = 'in_progress' AND CompletedAtUtc IS NULL)
        OR (Outcome != 'in_progress' AND CompletedAtUtc IS NOT NULL)
    ),
    CHECK (
        (Outcome = 'verified' AND Stage = 'verify' AND Verification IS NOT NULL
         AND length(trim(Verification)) > 0)
        OR (Outcome != 'verified' AND Verification IS NULL)
    ),
    CHECK (Outcome != 'blocked' OR Stage = 'preflight')
);

CREATE INDEX IX_OperationReceipts_CompletedAtUtc
    ON OperationReceipts (CompletedAtUtc DESC, OperationId DESC);
CREATE INDEX IX_OperationReceipts_VerifiedModel
    ON OperationReceipts (Action, Target, Outcome, CompletedAtUtc DESC);
""",
    ),
]


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def migration_checksum(sql: str) -> str:
    return sha256_hex(sql.encode("utf-8"))


def artifact_path(sha256: str) -> Path:
    """Content-addressed on-disk path for a blob: artifacts/<aa>/<sha256>."""
    return ARTIFACTS_DIR / sha256[:2] / sha256


class StoreError(RuntimeError):
    """Raised when the store refuses to operate (drift, corruption, collision)."""


@dataclass(frozen=True)
class ArtifactRef:
    storage_key: str
    kind: str
    hash: str
    length: int
    created_at_utc: str
    note: str | None
    path: Path


class Store:
    """Thread-guarded SQLite store (single-process assumption)."""

    def __init__(self, store_path: Path = STORE_PATH, artifacts_dir: Path = ARTIFACTS_DIR) -> None:
        self.store_path = store_path
        self.artifacts_dir = artifacts_dir
        self._lock = threading.Lock()
        self._conn: sqlite3.Connection | None = None

    # -- lifecycle -----------------------------------------------------

    def open(self) -> None:
        """Open the store, apply migrations fail-closed, ensure identity."""
        self.store_path.parent.mkdir(parents=True, exist_ok=True)
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(
            str(self.store_path), timeout=5, check_same_thread=False
        )
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            self._apply_migrations(conn)
            self._ensure_identity(conn)
            conn.commit()
            self._recover_incomplete_operations(conn)
        except Exception:
            conn.rollback()
            conn.close()
            raise
        self._conn = conn

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    def _conn_or_open(self) -> sqlite3.Connection:
        if self._conn is None:
            self.open()
        assert self._conn is not None
        return self._conn

    # -- migration engine ---------------------------------------------

    @staticmethod
    def _table_names(conn: sqlite3.Connection) -> set[str]:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
        return {row[0] for row in rows}

    def _db_has_tables(self, conn: sqlite3.Connection) -> bool:
        return len(self._table_names(conn)) > 0

    def _apply_migrations(self, conn: sqlite3.Connection) -> None:
        """Apply pending migrations in one transaction, fail-closed on drift.

        Gates (all refuse rather than improvise):
          * non-empty DB with no DatabaseIdentity row -> refuse
          * latest recorded version > SCHEMA_VERSION -> refuse (forward drift)
          * any gap in recorded Version -> refuse
          * recorded checksum != canonical migration SQL checksum -> refuse
          * recorded name != canonical migration name -> refuse (renamed)
        """
        has_tables = self._db_has_tables(conn)

        if has_tables:
            identity = conn.execute(
                "SELECT COUNT(*) FROM DatabaseIdentity"
            ).fetchone()
            if identity is None or identity[0] == 0:
                raise StoreError(
                    "database contains tables but no DatabaseIdentity row; "
                    "schema provenance unknown, refusing to open"
                )

            recorded = conn.execute(
                "SELECT Version, Name, Checksum FROM SchemaMigrations ORDER BY Version"
            ).fetchall()

            if recorded:
                versions = [r[0] for r in recorded]
                if max(versions) > SCHEMA_VERSION:
                    raise StoreError(
                        f"database schema version {max(versions)} is newer than "
                        f"code version {SCHEMA_VERSION}; refusing to open (forward drift)"
                    )
                expected = list(range(1, len(versions) + 1))
                if versions != expected:
                    raise StoreError(
                        f"schema migration versions have gaps: {versions}; refusing to open"
                    )
                by_version = {m[0]: (m[1], m[2]) for m in MIGRATIONS}
                for version, name, checksum in recorded:
                    canonical = by_version.get(version)
                    if canonical is None:
                        raise StoreError(
                            f"unknown migration version {version} recorded; refusing to open"
                        )
                    c_name, c_sql = canonical
                    if name != c_name:
                        raise StoreError(
                            f"migration {version} renamed from '{c_name}' to '{name}'; refusing to open"
                        )
                    if checksum != migration_checksum(c_sql):
                        raise StoreError(
                            f"migration {version} checksum mismatch; SQL text changed; refusing to open"
                        )

            pending = [m for m in MIGRATIONS if m[0] > (max([r[0] for r in recorded]) if recorded else 0)]
        else:
            pending = list(MIGRATIONS)

        if not pending:
            return

        now = utc_now()
        try:
            conn.execute("BEGIN")
            for version, name, sql in pending:
                checksum = migration_checksum(sql)
                conn.executescript(sql)
                conn.execute(
                    "INSERT INTO SchemaMigrations (Version, Name, Checksum, AppliedAtUtc) "
                    "VALUES (?, ?, ?, ?)",
                    (version, name, checksum, now),
                )
            fk_issues = conn.execute("PRAGMA foreign_key_check").fetchall()
            if fk_issues:
                raise StoreError(
                    f"foreign key check failed after migration: {fk_issues!r}"
                )
            conn.commit()
        except StoreError:
            conn.rollback()
            raise
        except Exception as exc:  # noqa: BLE001 - translate into store error
            conn.rollback()
            raise StoreError(f"migration {pending[0][0]} failed: {exc}") from exc

    def _ensure_identity(self, conn: sqlite3.Connection) -> None:
        row = conn.execute("SELECT COUNT(*) FROM DatabaseIdentity").fetchone()
        if row is None or row[0] == 0:
            conn.execute(
                "INSERT INTO DatabaseIdentity (Id, FormatName, FormatVersion) "
                "VALUES (1, ?, ?)",
                (FORMAT_NAME, SCHEMA_VERSION),
            )

    # -- operation receipts -------------------------------------------

    @staticmethod
    def _prune_completed_operations(conn: sqlite3.Connection) -> None:
        conn.execute(
            "DELETE FROM OperationReceipts WHERE Outcome != 'in_progress' "
            "AND OperationId IN (SELECT OperationId FROM OperationReceipts "
            "WHERE Outcome != 'in_progress' "
            "ORDER BY CompletedAtUtc DESC, rowid DESC LIMIT -1 OFFSET ?)",
            (MAX_COMPLETED_OPERATIONS,),
        )

    @staticmethod
    def _recover_incomplete_operations(conn: sqlite3.Connection) -> None:
        """Close receipts left in progress by a process restart and prune history."""
        if "OperationReceipts" not in Store._table_names(conn):
            return
        try:
            conn.execute("BEGIN")
            conn.execute(
                "UPDATE OperationReceipts SET CompletedAtUtc = ?, Outcome = 'failed', "
                "Reason = 'interrupted_by_restart' WHERE Outcome = 'in_progress'",
                (utc_now(),),
            )
            Store._prune_completed_operations(conn)
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    @staticmethod
    def _operation_dict(row: tuple) -> dict[str, str | None]:
        return {
            "operation_id": row[0],
            "action": row[1],
            "target": row[2],
            "config_hash": row[3],
            "started_at_utc": row[4],
            "completed_at_utc": row[5],
            "stage": row[6],
            "outcome": row[7],
            "reason": row[8],
            "verification": row[9],
        }

    def begin_operation(self, action: str, target: str, config_hash: str) -> str:
        """Persist a control-operation receipt before any backend mutation."""
        operation_id = f"op-{uuid.uuid4().hex}"
        conn = self._conn_or_open()
        with self._lock:
            try:
                conn.execute("BEGIN")
                active_count = conn.execute(
                    "SELECT COUNT(*) FROM OperationReceipts WHERE Outcome = 'in_progress'"
                ).fetchone()[0]
                if active_count >= MAX_IN_PROGRESS_OPERATIONS:
                    raise StoreError("too many control operations are still in progress")
                conn.execute(
                    "INSERT INTO OperationReceipts "
                    "(OperationId, Action, Target, ConfigHash, StartedAtUtc, Stage, Outcome) "
                    "VALUES (?, ?, ?, ?, ?, 'preflight', 'in_progress')",
                    (operation_id, action, target, config_hash, utc_now()),
                )
                # Keep a bounded local audit trail; never prune an unfinished operation.
                self._prune_completed_operations(conn)
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        return operation_id

    def advance_operation(self, operation_id: str, stage: str) -> None:
        """Advance an unfinished receipt without permitting a backwards stage."""
        order = {"preflight": 0, "perform": 1, "verify": 2}
        if stage not in order:
            raise ValueError(f"unknown operation stage: {stage}")
        conn = self._conn_or_open()
        with self._lock:
            try:
                cur = conn.execute(
                    "UPDATE OperationReceipts SET Stage = ? "
                    "WHERE OperationId = ? AND Outcome = 'in_progress' "
                    "AND CASE Stage WHEN 'preflight' THEN 0 WHEN 'perform' THEN 1 "
                    "WHEN 'verify' THEN 2 END <= ?",
                    (stage, operation_id, order[stage]),
                )
                if cur.rowcount != 1:
                    raise StoreError("operation receipt is missing, finished, or stage moved backwards")
                conn.commit()
            except Exception:
                conn.rollback()
                raise

    def finish_operation(
        self,
        operation_id: str,
        outcome: str,
        stage: str,
        *,
        reason: str | None = None,
        verification: str | None = None,
    ) -> None:
        """Finalize a receipt; DDL constraints require evidence for each outcome."""
        if outcome not in ("blocked", "verified", "failed"):
            raise ValueError(f"unknown terminal operation outcome: {outcome}")
        if stage not in ("preflight", "perform", "verify"):
            raise ValueError(f"unknown operation stage: {stage}")
        if outcome == "blocked" and stage != "preflight":
            raise ValueError("blocked operations must stop at preflight")
        if outcome == "verified" and (stage != "verify" or not verification):
            raise ValueError("verified operations require a verification result")
        if outcome in ("blocked", "failed") and not reason:
            raise ValueError("blocked and failed operations require a reason code")
        if outcome == "verified" and reason is not None:
            raise ValueError("verified operations cannot have a failure reason")

        conn = self._conn_or_open()
        with self._lock:
            try:
                cur = conn.execute(
                    "UPDATE OperationReceipts SET CompletedAtUtc = ?, Stage = ?, Outcome = ?, "
                    "Reason = ?, Verification = ? "
                    "WHERE OperationId = ? AND Outcome = 'in_progress'",
                    (utc_now(), stage, outcome, reason, verification, operation_id),
                )
                if cur.rowcount != 1:
                    raise StoreError("operation receipt is missing or already finished")
                self._prune_completed_operations(conn)
                conn.commit()
            except Exception:
                conn.rollback()
                raise

    def latest_operation(self) -> dict[str, str | None] | None:
        conn = self._conn_or_open()
        with self._lock:
            row = conn.execute(
                "SELECT OperationId, Action, Target, ConfigHash, StartedAtUtc, CompletedAtUtc, "
                "Stage, Outcome, Reason, Verification FROM OperationReceipts "
                "ORDER BY rowid DESC LIMIT 1"
            ).fetchone()
        return self._operation_dict(row) if row else None

    def latest_verified_load(self) -> dict[str, str] | None:
        """Return the latest successful model-load test, not model availability."""
        conn = self._conn_or_open()
        with self._lock:
            row = conn.execute(
                "SELECT Target, CompletedAtUtc FROM OperationReceipts "
                "WHERE Action IN ('load', 'select-agent') AND Outcome = 'verified' "
                "AND Stage = 'verify' ORDER BY CompletedAtUtc DESC, rowid DESC LIMIT 1"
            ).fetchone()
        if row is None:
            return None
        return {"model": row[0], "verified_at_utc": row[1]}

    # -- artifact store -----------------------------------------------

    def store_artifact(
        self,
        storage_key: str,
        kind: str,
        data: bytes,
        note: str | None = None,
    ) -> ArtifactRef:
        """Store a blob content-addressedly; insert-or-verify, never overwrite.

        Writes the bytes to `artifacts/<first-2-hex>/<sha256>`, then inserts
        the metadata row and reads it back to confirm all three fields match.
        Any mismatch (including a collision on `storage_key`) raises StoreError
        and leaves no partial state behind.
        """
        digest = sha256_hex(data)
        length = len(data)
        path = artifact_path(digest)
        path.parent.mkdir(parents=True, exist_ok=True)

        tmp = path.with_suffix(path.suffix + ".tmp")
        try:
            tmp.write_bytes(data)
            # fsync via os for durability, then atomic replace
            fd = os.open(str(tmp), os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
            os.replace(str(tmp), str(path))
        except Exception:
            tmp.unlink(missing_ok=True)  # type: ignore[attr-defined]
            raise

        conn = self._conn_or_open()
        with self._lock:
            cur = None
            try:
                conn.execute("BEGIN")
                cur = conn.execute(
                    "INSERT OR IGNORE INTO Artifacts "
                    "(ArtifactId, StorageKey, Kind, Hash, Length, CreatedAtUtc, Note) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (digest, storage_key, kind, digest, length, utc_now(), note),
                )
                if cur.rowcount == 0:
                    # A row already exists for this key; read it back.
                    existing = conn.execute(
                        "SELECT Hash, Length, Kind FROM Artifacts WHERE StorageKey = ?",
                        (storage_key,),
                    ).fetchone()
                    conn.rollback()
                    if existing is None:  # pragma: no cover - defensive
                        raise StoreError(f"storage key {storage_key!r} vanished during insert")
                    e_hash, e_length, e_kind = existing
                    if (e_hash, e_length, e_kind) != (digest, length, kind):
                        raise StoreError(
                            f"storage key {storage_key!r} collision: existing "
                            f"({e_kind}, {e_hash}, {e_length}) != new "
                            f"({kind}, {digest}, {length}); refusing to overwrite"
                        )
                    # Same content already stored under this key: idempotent success.
                    return self._artifact_ref(conn, storage_key)
                row = conn.execute(
                    "SELECT Hash, Length, Kind, CreatedAtUtc, Note FROM Artifacts "
                    "WHERE StorageKey = ?",
                    (storage_key,),
                ).fetchone()
                conn.commit()
            except Exception:
                conn.rollback()
                # Roll back the on-disk blob too if we just wrote it and the row did not stick.
                if cur is not None and cur.rowcount == 1:
                    path.unlink(missing_ok=True)  # type: ignore[attr-defined]
                raise
            assert row is not None
            e_hash, e_length, e_kind, created_at, note_val = row
            if (e_hash, e_length, e_kind) != (digest, length, kind):
                # Row says something different from what we wrote: inconsistent.
                path.unlink(missing_ok=True)  # type: ignore[attr-defined]
                raise StoreError(
                    f"artifact row for {storage_key!r} does not match written blob: "
                    f"row=({e_kind}, {e_hash}, {e_length}) wrote=({kind}, {digest}, {length})"
                )
            return ArtifactRef(
                storage_key=storage_key,
                kind=e_kind,
                hash=e_hash,
                length=e_length,
                created_at_utc=created_at,
                note=note_val,
                path=path,
            )

    def _artifact_ref(
        self, conn: sqlite3.Connection, storage_key: str
    ) -> ArtifactRef:
        row = conn.execute(
            "SELECT Hash, Length, Kind, CreatedAtUtc, Note FROM Artifacts "
            "WHERE StorageKey = ?",
            (storage_key,),
        ).fetchone()
        if row is None:
            raise StoreError(f"storage key {storage_key!r} not found")
        e_hash, e_length, e_kind, created_at, note_val = row
        return ArtifactRef(
            storage_key=storage_key,
            kind=e_kind,
            hash=e_hash,
            length=e_length,
            created_at_utc=created_at,
            note=note_val,
            path=artifact_path(e_hash),
        )

    def get_artifact(self, storage_key: str) -> ArtifactRef:
        """Return metadata for a stored artifact; verify the blob still exists and matches."""
        conn = self._conn_or_open()
        with self._lock:
            ref = self._artifact_ref(conn, storage_key)
        if not ref.path.exists():
            raise StoreError(f"artifact blob missing on disk: {ref.path}")
        data = ref.path.read_bytes()
        if sha256_hex(data) != ref.hash:
            raise StoreError(
                f"artifact blob hash mismatch on disk: {ref.path}"
            )
        return ref

    def list_artifacts(self) -> list[ArtifactRef]:
        conn = self._conn_or_open()
        with self._lock:
            rows = conn.execute(
                "SELECT StorageKey, Kind, Hash, Length, CreatedAtUtc, Note FROM Artifacts "
                "ORDER BY CreatedAtUtc"
            ).fetchall()
        return [
            ArtifactRef(
                storage_key=r[0],
                kind=r[1],
                hash=r[2],
                length=r[3],
                created_at_utc=r[4],
                note=r[5],
                path=artifact_path(r[2]),
            )
            for r in rows
        ]

    def verify_all(self) -> list[str]:
        """Return a list of problems (empty means every artifact verifies)."""
        problems: list[str] = []
        for ref in self.list_artifacts():
            if not ref.path.exists():
                problems.append(f"missing blob: {ref.storage_key} -> {ref.path}")
                continue
            if sha256_hex(ref.path.read_bytes()) != ref.hash:
                problems.append(f"hash mismatch: {ref.storage_key} -> {ref.path}")
        return problems

    # -- fingerprint index ----------------------------------------------

    @dataclass(frozen=True)
    class FingerprintEntry:
        path: str
        sha256: str
        length_bytes: int

    @dataclass(frozen=True)
    class FingerprintDiff:
        changed: list[str]
        new: list[str]
        removed: list[str]

    @dataclass(frozen=True)
    class FingerprintRunResult:
        run_id: str
        verdict: str
        findings: list[str]
        entries: list["Store.FingerprintEntry"]

    def _fingerprint_file(self, repo_path: Path) -> tuple[str, int]:
        data = repo_path.read_bytes()
        return sha256_hex(data), len(data)

    def _resolve_paths(self, paths: list[str]) -> list[Path]:
        """Resolve repo-relative fingerprint paths to absolute Paths."""
        resolved: list[Path] = []
        for p in paths:
            abs_path = (BASE_DIR / p).resolve()
            try:
                abs_path.relative_to(BASE_DIR)
            except ValueError:
                raise StoreError(f"fingerprint path escapes repo root: {p}")
            resolved.append(abs_path)
        return resolved

    def fingerprint_files(
        self,
        paths: list[str],
        run_id: str | None = None,
    ) -> FingerprintRunResult:
        """Compute SHA-256 fingerprints for repo-relative paths, store them,
        diff against the previous run, and record a FingerprintRuns entry.

        Returns a FingerprintRunResult with verdict Proceed/Review/Block and
        a human-readable findings list.
        """
        if run_id is None:
            run_id = f"fp-{utc_now()}-{time.time_ns()}"

        resolved = self._resolve_paths(paths)
        now = utc_now()
        entries: list[Store.FingerprintEntry] = []

        for abs_path in resolved:
            rel = abs_path.relative_to(BASE_DIR).as_posix()
            digest, length = self._fingerprint_file(abs_path)
            entries.append(Store.FingerprintEntry(path=rel, sha256=digest, length_bytes=length))

        entries.sort(key=lambda e: e.path)

        # Diff against previous run
        previous = self._previous_fingerprints()
        findings: list[str] = []
        diff = self._diff_fingerprints(entries, previous)

        if diff.removed:
            findings.append(f"removed: {', '.join(diff.removed)}")
        if diff.new:
            findings.append(f"new: {', '.join(diff.new)}")
        if diff.changed:
            findings.append(f"changed: {', '.join(diff.changed)}")

        # First-ever run establishes a baseline: no prior state to drift from.
        if not previous:
            verdict = "Proceed"
            findings = []
        elif diff.removed or diff.changed:
            verdict = "Block"
        elif diff.new:
            verdict = "Review"
        else:
            verdict = "Proceed"

        findings_count = len(diff.changed) + len(diff.new) + len(diff.removed)

        conn = self._conn_or_open()
        with self._lock:
            try:
                conn.execute("BEGIN")
                conn.execute(
                    "INSERT INTO FingerprintRuns "
                    "(RunId, GeneratedAtUtc, Generator, HashAlgorithm, SchemaVersion, Verdict, FindingsCount) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (run_id, now, "rpi-hailo-control-plane", "sha256", "1.0", verdict, findings_count),
                )
                for entry in entries:
                    conn.execute(
                        "INSERT OR REPLACE INTO Fingerprints "
                        "(Path, Sha256, LengthBytes, RecordedAtUtc, RunId) "
                        "VALUES (?, ?, ?, ?, ?)",
                        (entry.path, entry.sha256, entry.length_bytes, now, run_id),
                    )
                conn.commit()
            except Exception:
                conn.rollback()
                raise

        return Store.FingerprintRunResult(
            run_id=run_id,
            verdict=verdict,
            findings=findings,
            entries=entries,
        )

    def _previous_fingerprints(self) -> dict[str, Store.FingerprintEntry]:
        """Return the most recent completed fingerprint run's entries."""
        conn = self._conn_or_open()
        row = conn.execute(
            "SELECT RunId FROM FingerprintRuns ORDER BY GeneratedAtUtc DESC LIMIT 1"
        ).fetchone()
        if row is None:
            return {}
        prev_run_id = row[0]
        rows = conn.execute(
            "SELECT Path, Sha256, LengthBytes FROM Fingerprints WHERE RunId = ? ORDER BY Path",
            (prev_run_id,),
        ).fetchall()
        return {
            r[0]: Store.FingerprintEntry(path=r[0], sha256=r[1], length_bytes=r[2])
            for r in rows
        }

    @staticmethod
    def _diff_fingerprints(
        current: list[Store.FingerprintEntry],
        previous: dict[str, Store.FingerprintEntry],
    ) -> Store.FingerprintDiff:
        cur_map = {e.path: e for e in current}
        changed: list[str] = []
        new: list[str] = []
        removed: list[str] = []

        for path, entry in cur_map.items():
            if path not in previous:
                new.append(path)
            elif previous[path].sha256 != entry.sha256:
                changed.append(path)

        for path in previous:
            if path not in cur_map:
                removed.append(path)

        changed.sort()
        new.sort()
        removed.sort()
        return Store.FingerprintDiff(changed=changed, new=new, removed=removed)

    def verify_fingerprints(self, run_id: str | None = None) -> list[str]:
        """Re-hash every fingerprinted file and return problems (empty = all match)."""
        conn = self._conn_or_open()
        with self._lock:
            if run_id is None:
                row = conn.execute(
                    "SELECT RunId FROM FingerprintRuns ORDER BY GeneratedAtUtc DESC LIMIT 1"
                ).fetchone()
                if row is None:
                    return ["no fingerprint run recorded"]
                run_id = row[0]
            rows = conn.execute(
                "SELECT Path, Sha256, LengthBytes FROM Fingerprints WHERE RunId = ? ORDER BY Path",
                (run_id,),
            ).fetchall()

        problems: list[str] = []
        for path_str, expected_hash, expected_length in rows:
            abs_path = (BASE_DIR / path_str).resolve()
            if not abs_path.exists():
                problems.append(f"missing: {path_str}")
                continue
            digest, length = self._fingerprint_file(abs_path)
            if digest != expected_hash:
                problems.append(f"hash mismatch: {path_str}")
            if length != expected_length:
                problems.append(f"length mismatch: {path_str}")
        return problems

    def list_fingerprints_for_export(self) -> list[Store.FingerprintEntry]:
        """Return all fingerprint entries from the most recent run, for export."""
        conn = self._conn_or_open()
        with self._lock:
            row = conn.execute(
                "SELECT RunId FROM FingerprintRuns ORDER BY GeneratedAtUtc DESC LIMIT 1"
            ).fetchone()
            if row is None:
                return []
            prev_run_id = row[0]
            rows = conn.execute(
                "SELECT Path, Sha256, LengthBytes FROM Fingerprints WHERE RunId = ? ORDER BY Path",
                (prev_run_id,),
            ).fetchall()
        return [
            Store.FingerprintEntry(path=r[0], sha256=r[1], length_bytes=r[2])
            for r in rows
        ]
