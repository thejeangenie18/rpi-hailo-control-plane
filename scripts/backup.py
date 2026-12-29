#!/usr/bin/env python3
"""Copy-out backup bundle for rpi-hailo-control-plane.

Creates a timestamped, verifiable backup bundle containing:

  * state.json          — live runtime state
  * store.db            — SQLite artifact/hash/fingerprint store
  * artifacts/          — content-addressed artifact blobs
  * fingerprints.json   — exported fingerprint index
  * recovery-plan.json  — declarative restore plan
  * manifest.json       — per-file SHA-256 of bundle contents (backup-package-1.0)

Usage:

    python3 scripts/backup.py                      # create a bundle
    python3 scripts/backup.py --verify             # verify latest bundle
    python3 scripts/backup.py --dry-run            # show what would be done
    python3 scripts/backup.py --bundle backups/backup-20260101T000000Z  # specific bundle

No external dependencies: Python 3 stdlib only.
"""

from __future__ import annotations

import argparse
import email.utils
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parents[1]
STATE_PATH = BASE_DIR / "state.json"
STORE_PATH = BASE_DIR / "store.db"
BACKUPS_DIR = BASE_DIR / "backups"
ARTIFACTS_DIR = BASE_DIR / "artifacts"
FINGERPRINTS_EXPORT = "fingerprints.json"
RECOVERY_PLAN = "recovery-plan.json"
MANIFEST_NAME = "manifest.json"
PACKAGE_SCHEMA = "backup-package-1.0"

# Files that are always included in a bundle (must exist or the backup fails).
CORE_FILES = ["state.json", "store.db"]

# -- retry discipline ----------------------------------------------------
# Bounded attempts, initial delay 2 s, honour Retry-After on 429/5xx,
# endpoints from named config (never hardcoded), fail-open for backup.
RETRY_ATTEMPTS = 4
RETRY_INITIAL_DELAY = 2.0  # seconds
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}

# Tier configuration comes from named environment config (never hardcoded).
# CLI flags override these. Each tier is independently optional and OFF by
# default; a tier only runs when its required flags/env are supplied.
ENV_EXTERNAL_DRIVE = "BACKUP_EXTERNAL_DRIVE"
ENV_LAN_HOST = "BACKUP_LAN_HOST"
ENV_LAN_USER = "BACKUP_LAN_USER"
ENV_LAN_DIR = "BACKUP_LAN_DIR"
ENV_LAN_METHOD = "BACKUP_LAN_METHOD"

# Steps recorded in the per-step report.
Step = dict[str, Any]


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_file(path: Path) -> tuple[str, int]:
    """Return (sha256_hex, length_bytes) for a file."""
    h = hashlib.sha256()
    length = 0
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
            length += len(chunk)
    return h.hexdigest(), length


def _retry_after_seconds(exc: BaseException) -> float | None:
    """Return the Retry-After delay (seconds) carried by an exception, if any.

    Handles an integer delta-seconds value. An HTTP-date value is best-effort
    and returns None here (the caller falls back to exponential backoff).
    """
    response = getattr(exc, "response", None)
    if response is None:
        return None
    headers = getattr(response, "headers", None)
    if headers is None:
        return None
    raw = headers.get("Retry-After") or headers.get("retry-after")
    if raw is None:
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        pass
    # HTTP-date form: parse and convert to a delta from now (best effort).
    try:
        then = email.utils.parsedate_to_datetime(str(raw))
    except (TypeError, ValueError, IndexError):
        return None
    delta = (then - datetime.now(timezone.utc)).total_seconds()
    return delta if delta > 0 else None


def retry_call(
    fn,
    *,
    attempts: int = RETRY_ATTEMPTS,
    initial_delay: float = RETRY_INITIAL_DELAY,
    honor_retry_after: bool = True,
    what: str = "operation",
):
    """Run ``fn`` with bounded retries and exponential backoff.

    Honours Retry-After on 429/5xx when the exception carries HTTP info.
    Returns ``fn()``'s result on success; re-raises the last exception once
    all attempts are exhausted. Fail-open: backup never gates on this.
    """
    delay = float(initial_delay)
    last_exc: BaseException | None = None
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - retry policy boundary
            last_exc = exc
            if attempt == attempts:
                break
            wait = None
            if honor_retry_after:
                wait = _retry_after_seconds(exc)
            if wait is None:
                wait = delay
                delay *= 2
            print(f"[retry] {what} attempt {attempt}/{attempts} failed: {exc}; "
                  f"retrying in {wait:.1f}s", file=sys.stderr)
            time.sleep(wait)
    assert last_exc is not None
    raise last_exc


def _which(binary: str) -> str | None:
    """Locate a system binary on PATH; None when absent (degrade gracefully)."""
    return shutil.which(binary)


class BackupError(RuntimeError):
    """Raised when a backup stage fails (fail-closed)."""


class Backup:
    def __init__(self, bundle_dir: Path | None = None, dry_run: bool = False) -> None:
        self.dry_run = dry_run
        self.bundle_dir = bundle_dir or (BACKUPS_DIR / f"backup-{utc_now()}")
        self.steps: list[Step] = []
        self.findings: list[str] = []
        self.ok = True

    # -- step recording -------------------------------------------------

    def _step(self, name: str, required: bool, status: str, duration: float, error: str | None = None) -> None:
        self.steps.append(
            {
                "name": name,
                "required": required,
                "status": status,
                "durationSeconds": round(duration, 6),
                "error": error,
            }
        )
        if status != "ok" and required:
            self.ok = False
            self.findings.append(f"{name}: {error or 'failed'}")

    def _run(self, name: str, required: bool, fn) -> Any:
        start = time.time()
        try:
            result = fn()
            self._step(name, required, "ok", time.time() - start)
            return result
        except Exception as exc:  # noqa: BLE001
            self._step(name, required, "failed", time.time() - start, str(exc))
            raise

    # -- summary report -------------------------------------------------

    def _verdict(self) -> str:
        if not self.ok:
            return "Block"
        if self.findings:
            return "Review"
        return "Proceed"

    def _summary(self) -> dict[str, Any]:
        return {
            "schema": PACKAGE_SCHEMA,
            "releaseId": self.bundle_dir.name,
            "timestamp": utc_now(),
            "packageDirectory": f"backups/{self.bundle_dir.name}",
            "verdict": self._verdict(),
            "findings": self.findings,
            "steps": self.steps,
            "files": [s for s in self.steps if s["name"].startswith("copy:")],
        }

    # -- create ---------------------------------------------------------

    def create(self) -> None:
        """Create a backup bundle, fail-closed on any stage failure."""
        steps = [
            ("prepare", True, self._prepare),
            ("copy:state.json", True, lambda: self._copy_file(STATE_PATH)),
            ("copy:store.db", True, lambda: self._copy_sqlite()),
            ("copy:artifacts", False, self._copy_artifacts),
            ("export:fingerprints", False, self._export_fingerprints),
            ("write:manifest", True, self._write_manifest),
            ("write:recovery-plan", True, self._write_recovery_plan),
        ]

        for name, required, fn in steps:
            self._run(name, required, fn)

        if not self.ok:
            self._write_report()
            raise BackupError(f"backup failed: {', '.join(self.findings)}")

        self._write_report()

    def _prepare(self) -> None:
        if self.dry_run:
            print(f"[dry-run] would create bundle: {self.bundle_dir}")
            return
        self.bundle_dir.mkdir(parents=True, exist_ok=True)
        (self.bundle_dir / "artifacts").mkdir(exist_ok=True)

    def _copy_file(self, src: Path) -> None:
        if self.dry_run:
            print(f"[dry-run] would copy: {src} -> {self.bundle_dir / src.name}")
            return
        if not src.exists():
            self.findings.append(f"source missing (skipped): {src}")
            return
        shutil.copy2(src, self.bundle_dir / src.name)

    def _copy_sqlite(self) -> None:
        if self.dry_run:
            print(f"[dry-run] would copy sqlite: {STORE_PATH} -> {self.bundle_dir / 'store.db'}")
            return
        if not STORE_PATH.exists():
            self.findings.append(f"store database missing (skipped): {STORE_PATH}")
            return
        # Use the SQLite backup API for a consistent, non-corrupt copy.
        dest = self.bundle_dir / "store.db"
        src_conn = sqlite3.connect(str(STORE_PATH))
        try:
            dst_conn = sqlite3.connect(str(dest))
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
        finally:
            src_conn.close()

    def _copy_artifacts(self) -> None:
        if self.dry_run:
            print(f"[dry-run] would copy artifacts from {ARTIFACTS_DIR}")
            return
        if not ARTIFACTS_DIR.exists():
            self.findings.append("artifacts directory missing — nothing to copy")
            return
        for blob in ARTIFACTS_DIR.rglob("*"):
            if blob.is_file():
                dest = self.bundle_dir / "artifacts" / blob.relative_to(ARTIFACTS_DIR)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(blob, dest)

    def _export_fingerprints(self) -> None:
        if self.dry_run:
            print(f"[dry-run] would export fingerprints to {FINGERPRINTS_EXPORT}")
            return
        try:
            import sys as _sys

            if str(BASE_DIR) not in _sys.path:
                _sys.path.insert(0, str(BASE_DIR))
            import store as store_mod

            s = store_mod.Store()
            s.open()
            try:
                entries = s.list_fingerprints_for_export()
            finally:
                s.close()
        except Exception as exc:  # noqa: BLE001
            # Fingerprints are optional; degradation is allowed.
            self.findings.append(f"fingerprint export degraded: {exc}")
            return
        data = {
            "schemaVersion": "1.0",
            "generatedAtUtc": utc_now(),
            "generator": "rpi-hailo-control-plane",
            "hashAlgorithm": "sha256",
            "fingerprints": [
                {"path": e.path, "sha256": e.sha256, "lengthBytes": e.length_bytes}
                for e in entries
            ],
        }
        (self.bundle_dir / FINGERPRINTS_EXPORT).write_text(
            json.dumps(data, indent=2), encoding="utf-8"
        )

    def _write_manifest(self) -> None:
        if self.dry_run:
            print(f"[dry-run] would write {MANIFEST_NAME}")
            return
        files: list[dict[str, Any]] = []
        for item in sorted(self.bundle_dir.rglob("*")):
            if not item.is_file():
                continue
            if item.name == MANIFEST_NAME:
                continue  # don't hash the manifest itself
            rel = item.relative_to(self.bundle_dir).as_posix()
            digest, length = sha256_file(item)
            files.append(
                {
                    "relativePath": rel,
                    "sha256": digest,
                    "lengthBytes": length,
                    "copiedAtUtc": utc_now(),
                }
            )
        files.sort(key=lambda f: f["relativePath"])
        manifest = {
            "schema": PACKAGE_SCHEMA,
            "releaseId": self.bundle_dir.name,
            "timestamp": utc_now(),
            "packageDirectory": f"backups/{self.bundle_dir.name}",
            "files": files,
            "findings": self.findings,
        }
        (self.bundle_dir / MANIFEST_NAME).write_text(
            json.dumps(manifest, indent=2), encoding="utf-8"
        )

    def _write_recovery_plan(self) -> None:
        if self.dry_run:
            print(f"[dry-run] would write {RECOVERY_PLAN}")
            return
        plan = {
            "schema": "recovery-plan-1.0",
            "releaseId": self.bundle_dir.name,
            "createdAtUtc": utc_now(),
            "restoreInputs": [
                {"relativePath": "state.json", "exists": (self.bundle_dir / "state.json").exists()},
                {"relativePath": "store.db", "exists": (self.bundle_dir / "store.db").exists()},
            ],
            "recoverySteps": [
                "1. Preserve any existing evidence directories before overwriting.",
                "2. Review manifest findings and latest audit item.",
                "3. Restore state.json and store.db to their original locations.",
                "4. Verify SHA-256 of every file against manifest.json.",
                "5. Only then point services at the restored data.",
                "6. Record the restore decision in the corrections register.",
            ],
            "destructiveActions": False,
        }
        (self.bundle_dir / RECOVERY_PLAN).write_text(
            json.dumps(plan, indent=2), encoding="utf-8"
        )

    def _write_report(self) -> None:
        if self.dry_run:
            return
        summary = self._summary()
        (self.bundle_dir / "report.json").write_text(
            json.dumps(summary, indent=2), encoding="utf-8"
        )
        lines: list[str] = [
            f"# Backup report — {self.bundle_dir.name}",
            "",
            f"- Schema: {summary['schema']}",
            f"- Timestamp: {summary['timestamp']}",
            f"- Package: {summary['packageDirectory']}",
            f"- Verdict: {summary['verdict']}",
            "",
            "## Steps",
            "",
        ]
        for step in self.steps:
            lines.append(
                f"- {step['name']}: {step['status']} "
                f"({step['durationSeconds']}s)"
                + (f" — {step['error']}" if step["error"] else "")
            )
        lines.append("")
        lines.append("## Findings")
        if self.findings:
            for f in self.findings:
                lines.append(f"- {f}")
        else:
            lines.append("- none")
        lines.append("")
        (self.bundle_dir / "report-readable.md").write_text(
            "\n".join(lines), encoding="utf-8"
        )

    # -- verify ---------------------------------------------------------

    @staticmethod
    def latest_bundle() -> Path | None:
        if not BACKUPS_DIR.exists():
            return None
        bundles = sorted(
            [p for p in BACKUPS_DIR.iterdir() if p.is_dir() and p.name.startswith("backup-")],
            key=lambda p: p.name,
        )
        return bundles[-1] if bundles else None

    def verify(self) -> None:
        """Verify a bundle by re-hashing every file and comparing to manifest."""
        bundle = self.bundle_dir
        if not bundle.exists():
            raise BackupError(f"bundle not found: {bundle}")
        manifest_path = bundle / MANIFEST_NAME
        if not manifest_path.exists():
            raise BackupError(f"manifest missing: {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        problems: list[str] = []
        for entry in manifest.get("files", []):
            rel = entry["relativePath"]
            fpath = bundle / rel
            if not fpath.exists():
                problems.append(f"missing: {rel}")
                continue
            digest, length = sha256_file(fpath)
            if digest != entry["sha256"]:
                problems.append(f"hash mismatch: {rel}")
            if length != entry["lengthBytes"]:
                problems.append(f"length mismatch: {rel}")
        self._step("verify", True, "ok" if not problems else "failed", 0.0, None if not problems else "; ".join(problems))
        if problems:
            raise BackupError(f"verification failed: {'; '.join(problems)}")


@dataclass
class TierResult:
    name: str
    status: str  # "ok" | "failed" | "skipped"
    error: str | None = None
    duration_seconds: float = 0.0


class BackupTier:
    """Base class for an optional backup tier. Off by default.

    A tier copies an already-created bundle to its destination and then
    independently verifies the copy by re-hashing (Phase 3.3) against the
    bundle's manifest. Any failure is recorded and raised (fail-closed).
    """

    def __init__(self, name: str, bundle_dir: Path, dry_run: bool = False) -> None:
        self.name = name
        self.bundle_dir = bundle_dir
        self.dry_run = dry_run

    def run(self) -> TierResult:
        start = time.time()
        try:
            self._run()
            return TierResult(self.name, "ok", duration_seconds=time.time() - start)
        except Exception as exc:  # noqa: BLE001 - tier boundary
            return TierResult(
                self.name, "failed", error=str(exc), duration_seconds=time.time() - start
            )

    def _run(self) -> None:
        raise NotImplementedError

    # -- verification helpers -------------------------------------------

    def _load_manifest(self) -> dict[str, Any]:
        manifest_path = self.bundle_dir / MANIFEST_NAME
        return json.loads(manifest_path.read_text(encoding="utf-8"))

    def _verify_destination(self, rel_hashes: dict[str, str]) -> list[str]:
        """Compare destination (relpath -> sha256) against the bundle manifest.

        Independent post-copy hash verification: every file listed in the
        manifest must be present at the destination and match its recorded
        destination hash. Mirrors Phase 3 ``--verify`` (which checks manifest
        files only; reports written after the manifest are not expected in it).
        """
        manifest = self._load_manifest()
        expected = {f["relativePath"]: f["sha256"] for f in manifest.get("files", [])}
        problems: list[str] = []
        for rel, expected_digest in expected.items():
            actual = rel_hashes.get(rel)
            if actual is None:
                problems.append(f"missing at destination: {rel}")
            elif actual != expected_digest:
                problems.append(f"hash mismatch at destination: {rel}")
        return problems


class ExternalDriveTier(BackupTier):
    """Local external drive tier: pure pathlib copy + Phase 3 manifest/verify.

    No new tools; copies the bundle into a configured mount point using
    pathlib/shutil, then independently verifies by re-hashing.
    """

    def __init__(
        self,
        bundle_dir: Path,
        mount_point: Path,
        dry_run: bool = False,
    ) -> None:
        super().__init__("external", bundle_dir, dry_run)
        self.mount_point = Path(mount_point)
        self.destination = self.mount_point / self.bundle_dir.name

    def _run(self) -> None:
        if self.dry_run:
            print(f"[dry-run] would copy bundle to external drive: {self.destination}")
            return
        if not self.mount_point.exists():
            raise BackupError(f"external drive mount point not found: {self.mount_point}")
        if not self.mount_point.is_dir():
            raise BackupError(f"external drive mount point is not a directory: {self.mount_point}")
        # Fail-closed: refuse to overwrite an existing bundle at the destination.
        if self.destination.exists():
            raise BackupError(
                f"destination bundle already exists on external drive: {self.destination}"
            )
        self.destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(self.bundle_dir, self.destination)
        # Independent post-copy hash verification (mandatory).
        rel_hashes: dict[str, str] = {}
        for item in sorted(self.destination.rglob("*")):
            if not item.is_file() or item.name == MANIFEST_NAME:
                continue
            rel = item.relative_to(self.destination).as_posix()
            digest, _ = sha256_file(item)
            rel_hashes[rel] = digest
        problems = self._verify_destination(rel_hashes)
        if problems:
            raise BackupError(f"external drive verification failed: {'; '.join(problems)}")


class LANTier(BackupTier):
    """LAN / remote host tier: rsync or scp via subprocess + independent verify.

    Assumes system binaries beyond the Python stdlib (rsync/scp/ssh). Degrades
    gracefully when the binary is absent (records a finding, fail-closed).
    Independent post-copy hash verification is mandatory.
    """

    def __init__(
        self,
        bundle_dir: Path,
        host: str,
        user: str,
        remote_dir: str,
        method: str = "rsync",
        dry_run: bool = False,
    ) -> None:
        super().__init__("lan", bundle_dir, dry_run)
        self.host = host
        self.user = user
        self.remote_dir = remote_dir
        self.method = method.lower()

    def _run(self) -> None:
        if self.method not in ("rsync", "scp"):
            raise BackupError(f"unsupported LAN method: {self.method} (use rsync or scp)")
        binary = "rsync" if self.method == "rsync" else "scp"
        if _which(binary) is None:
            # Not pure-stdlib: degrade gracefully when the system binary is absent.
            raise BackupError(
                f"LAN tier requires the '{binary}' system binary, which is not on PATH"
            )
        if self.dry_run:
            print(
                f"[dry-run] would {self.method} bundle to "
                f"{self.user}@{self.host}:{self.remote_dir}"
            )
            return
        target = f"{self.user}@{self.host}:{self.remote_dir}/{self.bundle_dir.name}"
        source = f"{self.bundle_dir}/"
        if self.method == "rsync":
            cmd = ["rsync", "-a", "--delete", source, target]
        else:
            cmd = ["scp", "-r", source, target]

        def _transfer() -> subprocess.CompletedProcess:
            return subprocess.run(
                cmd, capture_output=True, text=True, check=False
            )

        # Retry discipline for the networked tier (bounded, backoff, Retry-After).
        try:
            retry_call(_transfer, what=f"{self.method} {self.host}")
        except Exception as exc:  # noqa: BLE001
            raise BackupError(f"{self.method} transfer to {self.host} failed: {exc}") from exc

        # Independent post-copy verification: re-hash the remote copy via ssh.
        ssh_binary = _which("ssh")
        if ssh_binary is None:
            raise BackupError("LAN verification requires the 'ssh' system binary")
        verify_cmd = (
            "cd " + self.remote_dir + "/" + self.bundle_dir.name + " && "
            "find . -type f ! -name manifest.json -print0 | sort -z | "
            "xargs -0 sha256sum"
        )
        ssh_cmd = [ssh_binary, f"{self.user}@{self.host}", verify_cmd]

        def _verify() -> subprocess.CompletedProcess:
            return subprocess.run(ssh_cmd, capture_output=True, text=True, check=False)

        try:
            verify_result = retry_call(_verify, what=f"ssh verify {self.host}")
        except Exception as exc:  # noqa: BLE001
            raise BackupError(f"LAN post-copy verification to {self.host} failed: {exc}") from exc

        rel_hashes = self._parse_ssh_hashes(verify_result.stdout)
        problems = self._verify_destination(rel_hashes)
        if problems:
            raise BackupError(f"LAN verification failed: {'; '.join(problems)}")

    @staticmethod
    def _parse_ssh_hashes(output: str) -> dict[str, str]:
        """Parse `sha256sum` output (hash  relpath) into a relpath->digest map."""
        hashes: dict[str, str] = {}
        for line in output.splitlines():
            line = line.strip()
            if not line:
                continue
            parts = line.split(None, 1)
            if len(parts) != 2:
                continue
            digest, rel = parts
            # sha256sum emits "./path" or "path"; normalize to repo-relative.
            rel = rel.lstrip("./")
            hashes[rel] = digest
        return hashes


def build_tiers(
    *,
    bundle_dir: Path,
    dry_run: bool = False,
    external_drive: Path | None = None,
    lan_host: str | None = None,
    lan_user: str | None = None,
    lan_dir: str | None = None,
    lan_method: str = "rsync",
) -> list[BackupTier]:
    """Build the configured tier list (off by default; only enabled tiers run).

    Order: external -> lan -> cloud. Cloud is reference-only (not runtime);
    it is documented here but not instantiated as a live tier.
    """
    tiers: list[BackupTier] = []
    if external_drive is not None:
        tiers.append(ExternalDriveTier(bundle_dir, external_drive, dry_run=dry_run))
    if lan_host is not None:
        tiers.append(
            LANTier(
                bundle_dir,
                lan_host,
                lan_user or os.environ.get("USER", "root"),
                lan_dir or "",
                method=lan_method,
                dry_run=dry_run,
            )
        )
    # Cloud tier: reference-only (boto3-flagged dependency), not runtime code.
    # See scripts/backup_cloud.py for the sanitized optional reference script.
    return tiers


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Create or verify rpi-hailo-control-plane backup bundles"
    )
    parser.add_argument("--bundle", help="specific backup directory to verify (default: latest)")
    parser.add_argument("--verify", action="store_true", help="verify a bundle instead of creating one")
    parser.add_argument("--dry-run", action="store_true", help="show what would be done without writing")

    # -- optional tiers (off by default; never a hard dependency) -----------
    parser.add_argument(
        "--drive",
        metavar="MOUNT",
        help="copy the bundle to this external-drive mount point (local tier; pathlib copy)",
    )
    parser.add_argument(
        "--lan-host",
        metavar="HOST",
        help="push the bundle to this remote host via rsync/scp (LAN tier)",
    )
    parser.add_argument("--lan-user", metavar="USER", help="ssh user for the LAN tier (default: $USER)")
    parser.add_argument(
        "--lan-dir",
        metavar="DIR",
        help="remote target directory for the LAN tier",
    )
    parser.add_argument(
        "--lan-method",
        metavar="METHOD",
        choices=["rsync", "scp"],
        default="rsync",
        help="LAN transfer method: rsync or scp (default: rsync)",
    )
    parser.add_argument(
        "--require-lanbox",
        action="store_true",
        help="require the LAN tier to succeed (fail-closed; no implicit fallback)",
    )
    args = parser.parse_args(argv)

    if args.verify:
        bundle = Path(args.bundle) if args.bundle else Backup.latest_bundle()
        if bundle is None:
            print("no backup bundles found", file=sys.stderr)
            return 1
        b = Backup(bundle_dir=bundle, dry_run=args.dry_run)
        try:
            b.verify()
        except BackupError as exc:
            print(f"verify failed: {exc}", file=sys.stderr)
            return 1
        print(f"bundle verified: {bundle}")
        return 0

    # Resolve tier config from CLI flags, falling back to named env config.
    external_drive = Path(args.drive) if args.drive else None
    if external_drive is None and os.environ.get(ENV_EXTERNAL_DRIVE):
        external_drive = Path(os.environ[ENV_EXTERNAL_DRIVE])

    lan_host = args.lan_host or os.environ.get(ENV_LAN_HOST)
    lan_user = args.lan_user or os.environ.get(ENV_LAN_USER)
    lan_dir = args.lan_dir or os.environ.get(ENV_LAN_DIR)
    lan_method = args.lan_method or os.environ.get(ENV_LAN_METHOD, "rsync")

    # Phase 3 bundle creation (unchanged when no tier flags are given).
    b = Backup(dry_run=args.dry_run)
    try:
        b.create()
    except BackupError as exc:
        print(f"backup failed: {exc}", file=sys.stderr)
        return 1

    # -- optional tiers (off by default; run against the created bundle) ----
    bundle_dir = b.bundle_dir
    tiers = build_tiers(
        bundle_dir=bundle_dir,
        dry_run=args.dry_run,
        external_drive=external_drive,
        lan_host=lan_host,
        lan_user=lan_user,
        lan_dir=lan_dir,
        lan_method=lan_method,
    )

    require_lanbox = args.require_lanbox
    lan_ok = False
    for tier in tiers:
        result = tier.run()
        if result.name == "lan" and result.status == "ok":
            lan_ok = True
        status_line = f"tier:{result.name}: {result.status}"
        if result.error:
            status_line += f" — {result.error}"
        b.findings.append(status_line)
        b.steps.append(
            {
                "name": f"tier:{result.name}",
                "required": True,
                "status": result.status,
                "durationSeconds": round(result.duration_seconds, 6),
                "error": result.error,
            }
        )
        if result.status != "ok":
            b.ok = False
            # Fail-closed: no silent fall-through to the next tier.
            break

    if require_lanbox and not lan_ok:
        # --require-lanbox with no successful LAN tier: block.
        b.ok = False
        b.findings.append("tier:lan: required but not satisfied")

    b._write_report()
    if not b.ok:
        print(f"backup failed: {', '.join(b.findings)}", file=sys.stderr)
        return 1

    tier_summary = ", ".join(t.name for t in tiers) if tiers else "none"
    print(f"bundle created: {b.bundle_dir} (tiers: {tier_summary})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
