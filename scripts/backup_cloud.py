#!/usr/bin/env python3
"""Cloud object-storage backup tier — REFERENCE MATERIAL ONLY.

This is an optional, sanitized reference script for uploading a Phase 3 backup
bundle to cloud object storage (e.g. Amazon S3). It is deliberately NOT part of
the control plane's runtime code:

  * It is never imported by scripts/backup.py or server.py.
  * It requires the optional third-party dependency ``boto3`` (not stdlib).
  * The control plane remains stdlib-only and works without this script.

Sanitization: no real bucket name, region, credentials, or endpoint is
hardcoded. Everything comes from named environment config
(BACKUP_S3_BUCKET / BACKUP_S3_REGION / BACKUP_S3_ENDPOINT). If those are not
set, the script prints what it would do and exits without touching the cloud.

Integrity note (worth carrying): an S3 ETag is an MD5 for multipart uploads,
not a SHA-256. Store ``x-amz-meta-sha256`` on put, or re-download and hash.
Never treat the ETag as verification.

Retry discipline for this networked tier:
bounded attempts (4), initial delay 2 s, honour Retry-After on 429/5xx,
endpoints from named config (never hardcoded), fail-open for backup.

Usage:

    BACKUP_S3_BUCKET=example-bucket BACKUP_S3_REGION=us-east-1 \
    python3 scripts/backup_cloud.py --bundle backups/backup-...
    python3 scripts/backup_cloud.py --dry-run   # show what would be done
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

RETRY_ATTEMPTS = 4
RETRY_INITIAL_DELAY = 2.0  # seconds

ENV_BUCKET = "BACKUP_S3_BUCKET"
ENV_REGION = "BACKUP_S3_REGION"
ENV_ENDPOINT = "BACKUP_S3_ENDPOINT"


def utc_now() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_file(path: Path) -> tuple[str, int]:
    h = hashlib.sha256()
    length = 0
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
            length += len(chunk)
    return h.hexdigest(), length


def _retry_after_seconds(exc: BaseException) -> float | None:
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
        return None


def retry_call(fn, *, attempts=RETRY_ATTEMPTS, initial_delay=RETRY_INITIAL_DELAY,
               what: str = "operation"):
    """Bounded-retry helper with exponential backoff (fail-open for backup)."""
    delay = float(initial_delay)
    last_exc: BaseException | None = None
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if attempt == attempts:
                break
            wait = _retry_after_seconds(exc) or delay
            delay *= 2
            print(f"[retry] {what} attempt {attempt}/{attempts} failed: {exc}; "
                  f"retrying in {wait:.1f}s", file=sys.stderr)
            time.sleep(wait)
    assert last_exc is not None
    raise last_exc


def _boto3_client():
    """Lazy-import boto3 (flagged dependency). Exits cleanly if unavailable."""
    try:
        import boto3  # type: ignore
    except ImportError:
        print("boto3 is not installed; cloud tier unavailable (optional dependency).",
              file=sys.stderr)
        sys.exit(1)
    return boto3


def upload_bundle(bundle_dir: Path, bucket: str, region: str,
                  endpoint: str | None, dry_run: bool = False) -> None:
    """Upload every bundle file to the bucket, tagging each with sha256 metadata.

    Independent verification: after upload, re-download each object and compare
    its SHA-256 to the local manifest (never trust the S3 ETag alone).
    """
    boto3 = _boto3_client()
    session_kwargs: dict[str, Any] = {"region_name": region}
    if endpoint:
        session_kwargs["endpoint_url"] = endpoint
    s3 = boto3.client("s3", **session_kwargs)

    manifest_path = bundle_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    files = manifest.get("files", [])

    for entry in files:
        rel = entry["relativePath"]
        expected_digest = entry["sha256"]
        local_path = bundle_dir / rel

        def _put(path=local_path, key=rel, digest=expected_digest):
            if dry_run:
                print(f"[dry-run] would PUT s3://{bucket}/{key} "
                      f"(sha256={digest})")
                return
            extra = {"Metadata": {"sha256": digest}}
            s3.upload_file(str(path), bucket, key, ExtraArgs=extra)

        try:
            retry_call(_put, what=f"s3 put {rel}")
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"s3 upload failed for {rel}: {exc}") from exc

        # Independent post-upload verification: re-download and hash.
        def _verify(path=local_path, key=rel, digest=expected_digest):
            if dry_run:
                print(f"[dry-run] would verify s3://{bucket}/{key}")
                return
            obj = s3.get_object(Bucket=bucket, Key=key)
            data = obj["Body"].read()
            actual = hashlib.sha256(data).hexdigest()
            if actual != digest:
                raise RuntimeError(
                    f"s3 hash mismatch for {key}: expected {digest}, got {actual}"
                )
            meta_digest = (obj.get("Metadata") or {}).get("sha256")
            if meta_digest and meta_digest != digest:
                raise RuntimeError(
                    f"s3 sha256 metadata mismatch for {key}: expected {digest}, "
                    f"got {meta_digest}"
                )

        try:
            retry_call(_verify, what=f"s3 verify {rel}")
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"s3 verification failed for {rel}: {exc}") from exc

    print(f"cloud upload complete: {bundle_dir.name} -> s3://{bucket}/")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Reference: upload a backup bundle to cloud object storage "
                    "(boto3-flagged, optional, reference-only)"
    )
    parser.add_argument("--bundle", required=True, help="backup directory to upload")
    parser.add_argument("--bucket", metavar="BUCKET", help="S3 bucket (default: $BACKUP_S3_BUCKET)")
    parser.add_argument("--region", metavar="REGION", help="S3 region (default: $BACKUP_S3_REGION)")
    parser.add_argument("--endpoint", metavar="URL", help="S3-compatible endpoint (default: $BACKUP_S3_ENDPOINT)")
    parser.add_argument("--dry-run", action="store_true", help="show what would be done")
    args = parser.parse_args(argv)

    bundle_dir = Path(args.bundle)
    if not bundle_dir.is_dir():
        print(f"bundle not found: {bundle_dir}", file=sys.stderr)
        return 1

    bucket = args.bucket or os.environ.get(ENV_BUCKET)
    region = args.region or os.environ.get(ENV_REGION) or "us-east-1"
    endpoint = args.endpoint or os.environ.get(ENV_ENDPOINT)

    if not bucket:
        print("no bucket configured (--bucket or $BACKUP_S3_BUCKET); nothing to upload.",
              file=sys.stderr)
        return 1

    print(f"[reference] cloud tier: bucket={bucket} region={region} "
          f"endpoint={endpoint or '<default>'}")
    try:
        upload_bundle(bundle_dir, bucket, region, endpoint, dry_run=args.dry_run)
    except Exception as exc:  # noqa: BLE001 - fail-open boundary
        print(f"cloud upload failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
