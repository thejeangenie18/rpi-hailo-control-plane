import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import importlib.util

# Load backup.py with isolated temp paths so nothing real is touched.
_tmpdir = tempfile.mkdtemp(prefix="rpi-hailo-control-plane-test-tiers-")
with patch.dict(
    os.environ,
    {
        "STORE_FILE": str(Path(_tmpdir) / "store.db"),
        "ARTIFACTS_DIR": str(Path(_tmpdir) / "artifacts"),
    },
):
    spec = importlib.util.spec_from_file_location("rpi_hailo_backup_tiers", ROOT / "scripts" / "backup.py")
    assert spec is not None and spec.loader is not None
    backup_mod = importlib.util.module_from_spec(spec)
    sys.modules["rpi_hailo_backup_tiers"] = backup_mod
    spec.loader.exec_module(backup_mod)

    # Override module-level path constants for isolated test runs.
    for _name, _value in (
        ("BASE_DIR", Path(_tmpdir)),
        ("STATE_PATH", Path(_tmpdir) / "state.json"),
        ("STORE_PATH", Path(_tmpdir) / "store.db"),
        ("BACKUPS_DIR", Path(_tmpdir) / "backups"),
        ("ARTIFACTS_DIR", Path(_tmpdir) / "artifacts"),
    ):
        setattr(backup_mod, _name, _value)


def _make_bundle(bundle_dir: Path) -> None:
    """Write a minimal bundle (files + manifest) for tier testing."""
    bundle_dir.mkdir(parents=True, exist_ok=True)
    (bundle_dir / "state.json").write_bytes(b'{"lock": false}')
    (bundle_dir / "store.db").write_bytes(b"sqlite bytes")
    (bundle_dir / "artifacts").mkdir(exist_ok=True)
    (bundle_dir / "artifacts" / "blob.bin").write_bytes(b"artifact bytes")
    files = []
    for item in sorted(bundle_dir.rglob("*")):
        if not item.is_file() or item.name == "manifest.json":
            continue
        rel = item.relative_to(bundle_dir).as_posix()
        digest, length = backup_mod.sha256_file(item)
        files.append(
            {
                "relativePath": rel,
                "sha256": digest,
                "lengthBytes": length,
                "copiedAtUtc": backup_mod.utc_now(),
            }
        )
    files.sort(key=lambda f: f["relativePath"])
    manifest = {
        "schema": backup_mod.PACKAGE_SCHEMA,
        "releaseId": bundle_dir.name,
        "timestamp": backup_mod.utc_now(),
        "packageDirectory": f"backups/{bundle_dir.name}",
        "files": files,
        "findings": [],
    }
    (bundle_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )


class ExternalDriveTierTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="tier-ext-"))
        self.bundle_dir = self.root / "bundle"
        self.mount = self.root / "drive"
        self.mount.mkdir()
        _make_bundle(self.bundle_dir)

    def test_external_drive_happy_path(self):
        tier = backup_mod.ExternalDriveTier(self.bundle_dir, self.mount)
        result = tier.run()
        self.assertEqual(result.status, "ok")
        self.assertTrue((self.mount / self.bundle_dir.name).exists())
        dest = self.mount / self.bundle_dir.name
        self.assertTrue((dest / "manifest.json").exists())
        # Destination files re-hash to the manifest.
        manifest = json.loads((dest / "manifest.json").read_text(encoding="utf-8"))
        for entry in manifest["files"]:
            fpath = dest / entry["relativePath"]
            self.assertTrue(fpath.exists(), fpath)
            digest, length = backup_mod.sha256_file(fpath)
            self.assertEqual(digest, entry["sha256"])
            self.assertEqual(length, entry["lengthBytes"])

    def test_external_drive_missing_mount(self):
        missing = self.root / "no-such-mount"
        tier = backup_mod.ExternalDriveTier(self.bundle_dir, missing)
        result = tier.run()
        self.assertEqual(result.status, "failed")
        self.assertIn("not found", result.error)

    def test_external_drive_existing_destination(self):
        # Pre-create destination -> fail-closed refuse to overwrite.
        (self.mount / self.bundle_dir.name).mkdir()
        tier = backup_mod.ExternalDriveTier(self.bundle_dir, self.mount)
        result = tier.run()
        self.assertEqual(result.status, "failed")
        self.assertIn("already exists", result.error)

    def test_external_drive_verification_mismatch(self):
        # Corrupt the manifest so verification fails against actual files.
        manifest_path = self.bundle_dir / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest["files"]:
            manifest["files"][0]["sha256"] = "0" * 64
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        tier = backup_mod.ExternalDriveTier(self.bundle_dir, self.mount)
        result = tier.run()
        self.assertEqual(result.status, "failed")
        self.assertIn("hash mismatch at destination", result.error)

    def test_external_drive_dry_run(self):
        tier = backup_mod.ExternalDriveTier(self.bundle_dir, self.mount, dry_run=True)
        result = tier.run()
        self.assertEqual(result.status, "ok")
        self.assertFalse((self.mount / self.bundle_dir.name).exists())


class LANTierTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="tier-lan-"))
        self.bundle_dir = self.root / "bundle"
        _make_bundle(self.bundle_dir)

    def _ssh_hash_output(self):
        # sha256sum-style output for the bundled files (relative "./path").
        lines = []
        manifest = json.loads((self.bundle_dir / "manifest.json").read_text(encoding="utf-8"))
        for entry in manifest["files"]:
            digest, _ = backup_mod.sha256_file(self.bundle_dir / entry["relativePath"])
            lines.append(f"{digest}  ./{entry['relativePath']}")
        return "\n".join(lines) + "\n"

    def test_lan_rsync_happy_path(self):
        fake_ssh_out = self._ssh_hash_output()
        completed = MagicMock(returncode=0, stdout=fake_ssh_out, stderr="")

        def which_side_effect(binary):
            return {"rsync": "/usr/bin/rsync", "ssh": "/usr/bin/ssh", "scp": "/usr/bin/scp"}.get(binary)

        with patch.object(backup_mod.shutil, "which", side_effect=which_side_effect), \
             patch.object(backup_mod.subprocess, "run", return_value=completed) as run:
            tier = backup_mod.LANTier(
                self.bundle_dir, "example-host", "operator", "/remote/backups", method="rsync"
            )
            result = tier.run()
        self.assertEqual(result.status, "ok")
        # subprocess.run invoked for rsync transfer then ssh verification.
        self.assertGreaterEqual(run.call_count, 1)
        first_cmd = run.call_args_list[0].args[0]
        self.assertEqual(first_cmd[0], "rsync")

    def test_lan_scp_happy_path(self):
        fake_ssh_out = self._ssh_hash_output()
        completed = MagicMock(returncode=0, stdout=fake_ssh_out, stderr="")
        with patch.object(backup_mod.shutil, "which", side_effect=lambda b: "/usr/bin/" + b), \
             patch.object(backup_mod.subprocess, "run", return_value=completed):
            tier = backup_mod.LANTier(
                self.bundle_dir, "example-host", "operator", "/remote/backups", method="scp"
            )
            result = tier.run()
        self.assertEqual(result.status, "ok")

    def test_lan_binary_absent_degrades(self):
        with patch.object(backup_mod.shutil, "which", return_value=None):
            tier = backup_mod.LANTier(
                self.bundle_dir, "example-host", "operator", "/remote/backups", method="rsync"
            )
            result = tier.run()
        self.assertEqual(result.status, "failed")
        self.assertIn("not on PATH", result.error)

    def test_lan_verification_mismatch(self):
        # sha256sum output that does NOT match the manifest (wrong hash).
        wrong = "0" * 64 + "  ./state.json\n"
        completed_stdout = MagicMock(returncode=0, stdout=wrong, stderr="")
        with patch.object(backup_mod.shutil, "which", side_effect=lambda b: "/usr/bin/" + b), \
             patch.object(backup_mod.subprocess, "run", return_value=completed_stdout):
            tier = backup_mod.LANTier(
                self.bundle_dir, "example-host", "operator", "/remote/backups", method="rsync"
            )
            result = tier.run()
        self.assertEqual(result.status, "failed")
        self.assertIn("hash mismatch at destination", result.error)

    def test_lan_invalid_method(self):
        tier = backup_mod.LANTier(
            self.bundle_dir, "example-host", "operator", "/remote/backups", method="ftp"
        )
        result = tier.run()
        self.assertEqual(result.status, "failed")
        self.assertIn("unsupported LAN method", result.error)

    def test_lan_dry_run(self):
        with patch.object(backup_mod.shutil, "which", return_value="/usr/bin/rsync"), \
             patch.object(backup_mod.subprocess, "run") as run:
            tier = backup_mod.LANTier(
                self.bundle_dir, "example-host", "operator", "/remote/backups",
                method="rsync", dry_run=True
            )
            result = tier.run()
        self.assertEqual(result.status, "ok")
        run.assert_not_called()


class RetryDisciplineTests(unittest.TestCase):
    def test_retry_bounded_attempts_then_success(self):
        calls = {"n": 0}

        def flaky():
            calls["n"] += 1
            if calls["n"] < 3:
                raise ConnectionError("transient")
            return "done"

        result = backup_mod.retry_call(flaky, attempts=4, initial_delay=0.01, what="op")
        self.assertEqual(result, "done")
        self.assertEqual(calls["n"], 3)

    def test_retry_exhausts_attempts(self):
        calls = {"n": 0}

        def always_fail():
            calls["n"] += 1
            raise ConnectionError("permanent")

        with self.assertRaises(ConnectionError):
            backup_mod.retry_call(always_fail, attempts=4, initial_delay=0.01, what="op")
        self.assertEqual(calls["n"], 4)

    def test_retry_honors_retry_after(self):
        calls = {"n": 0}

        class FakeResponse:
            headers = {"Retry-After": "0"}

        class FakeExc(Exception):
            def __init__(self):
                super().__init__("rate limited")
                self.response = FakeResponse()

        def flaky():
            calls["n"] += 1
            if calls["n"] == 1:
                raise FakeExc()
            return "ok"

        result = backup_mod.retry_call(flaky, attempts=4, initial_delay=5.0, what="op")
        self.assertEqual(result, "ok")
        self.assertEqual(calls["n"], 2)


class TierOrchestrationTests(unittest.TestCase):
    def test_backup_without_tier_flags_is_unchanged(self):
        # Phase 3 behavior: no tier flags -> only the bundle is built.
        tmp = Path(tempfile.mkdtemp(prefix="tier-noflags-"))
        bundle_dir = tmp / "backups" / "backup-test"
        b = backup_mod.Backup(bundle_dir=bundle_dir, dry_run=False)
        b.create()
        self.assertTrue(b.ok)
        self.assertTrue((bundle_dir / "manifest.json").exists())
        self.assertEqual(len(b.steps), 7)
        tier_steps = [s for s in b.steps if s["name"].startswith("tier:")]
        self.assertEqual(tier_steps, [])


if __name__ == "__main__":
    unittest.main()
