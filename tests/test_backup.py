import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Load backup.py with isolated temp paths so nothing real is touched.
_tmpdir = tempfile.mkdtemp(prefix="rpi-hailo-control-plane-test-backup-")
with patch.dict(
    os.environ,
    {
        "STORE_FILE": str(Path(_tmpdir) / "store.db"),
        "ARTIFACTS_DIR": str(Path(_tmpdir) / "artifacts"),
    },
):
    spec = importlib.util.spec_from_file_location("rpi_hailo_backup", ROOT / "scripts" / "backup.py")
    assert spec is not None and spec.loader is not None
    backup_mod: Any = importlib.util.module_from_spec(spec)
    sys.modules["rpi_hailo_backup"] = backup_mod
    spec.loader.exec_module(backup_mod)

    # Override paths to use temp dirs.
    backup_mod.BASE_DIR = Path(_tmpdir)
    backup_mod.STATE_PATH = Path(_tmpdir) / "state.json"
    backup_mod.STORE_PATH = Path(_tmpdir) / "store.db"
    backup_mod.BACKUPS_DIR = Path(_tmpdir) / "backups"
    backup_mod.ARTIFACTS_DIR = Path(_tmpdir) / "artifacts"


class BackupTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.mkdtemp(prefix="rpi-hailo-control-plane-test-backup-")

    def _make_backup(self, bundle_name: str = "backup-test"):
        bundle_dir = Path(self._tmpdir) / "backups" / bundle_name
        return backup_mod.Backup(bundle_dir=bundle_dir, dry_run=False)

    def test_sha256_file(self) -> None:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".bin") as f:
            f.write(b"hello world")
            name = f.name
        try:
            digest, length = backup_mod.sha256_file(Path(name))
            self.assertEqual(length, 11)
            self.assertEqual(digest, hashlib.sha256(b"hello world").hexdigest())
        finally:
            os.unlink(name)

    def test_utc_now_format(self) -> None:
        result = backup_mod.utc_now()
        self.assertRegex(result, r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")

    def test_create_bundle_with_no_core_files(self) -> None:
        """Fresh install: state.json and store.db missing -> findings, not fatal."""
        b = self._make_backup()
        b.create()
        self.assertTrue(b.bundle_dir.exists())
        self.assertTrue((b.bundle_dir / "manifest.json").exists())
        self.assertTrue((b.bundle_dir / "recovery-plan.json").exists())
        self.assertTrue((b.bundle_dir / "report.json").exists())
        self.assertTrue((b.bundle_dir / "report-readable.md").exists())
        manifest = json.loads((b.bundle_dir / "manifest.json").read_text(encoding="utf-8"))
        self.assertTrue(any("state.json" in f for f in manifest.get("findings", [])))

    def test_create_bundle_report_structure(self) -> None:
        b = self._make_backup()
        b.create()
        report = json.loads((b.bundle_dir / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["schema"], "backup-package-1.0")
        self.assertEqual(report["releaseId"], b.bundle_dir.name)
        self.assertIn("verdict", report)
        self.assertIn("findings", report)
        self.assertIn("steps", report)
        step_names = [s["name"] for s in report["steps"]]
        self.assertIn("prepare", step_names)
        self.assertIn("copy:state.json", step_names)
        self.assertIn("write:manifest", step_names)
        self.assertIn("write:recovery-plan", step_names)

    def test_create_bundle_with_store_db(self) -> None:
        """When store.db exists at the real path, it should be copied."""
        # Create a store.db at the path backup.py expects (repo-root-relative).
        import store as store_mod

        s = store_mod.Store(
            store_path=backup_mod.STORE_PATH,
            artifacts_dir=backup_mod.ARTIFACTS_DIR,
        )
        s.open()
        s.store_artifact("test-key", "model", b"test-data")
        s.close()

        b = self._make_backup()
        b.create()
        self.assertTrue((b.bundle_dir / "store.db").exists())

        manifest = json.loads((b.bundle_dir / "manifest.json").read_text(encoding="utf-8"))
        store_entry = [f for f in manifest["files"] if f["relativePath"] == "store.db"]
        self.assertEqual(len(store_entry), 1)

    def test_verify_clean_bundle(self) -> None:
        """Verify a bundle that was just created should pass."""
        b = self._make_backup()
        b.create()
        vb = backup_mod.Backup(bundle_dir=b.bundle_dir, dry_run=False)
        try:
            vb.verify()
        except backup_mod.BackupError as exc:
            self.fail(f"verify should pass on clean bundle: {exc}")

    def test_verify_detects_tampered_file(self) -> None:
        """Verify should fail if a bundled file is modified after creation."""
        b = self._make_backup()
        b.create()
        manifest = json.loads((b.bundle_dir / "manifest.json").read_text(encoding="utf-8"))
        if manifest["files"]:
            first = manifest["files"][0]
            fpath = b.bundle_dir / first["relativePath"]
            fpath.write_bytes(b"tampered")
        vb = backup_mod.Backup(bundle_dir=b.bundle_dir, dry_run=False)
        with self.assertRaises(backup_mod.BackupError):
            vb.verify()

    def test_verify_missing_bundle(self) -> None:
        vb = backup_mod.Backup(bundle_dir=Path(self._tmpdir) / "backups" / "nonexistent", dry_run=False)
        with self.assertRaises(backup_mod.BackupError):
            vb.verify()

    def test_latest_bundle_none_when_empty(self) -> None:
        # Temporarily point BACKUPS_DIR at an empty dir.
        original = backup_mod.BACKUPS_DIR
        empty_backups = Path(self._tmpdir) / "empty-backups"
        empty_backups.mkdir()
        backup_mod.BACKUPS_DIR = empty_backups
        try:
            self.assertIsNone(backup_mod.Backup.latest_bundle())
        finally:
            backup_mod.BACKUPS_DIR = original


if __name__ == "__main__":
    unittest.main()
