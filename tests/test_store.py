import importlib.util
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Load store.py with isolated temp paths so nothing real is touched.
spec = importlib.util.spec_from_file_location("rpi_hailo_store", ROOT / "store.py")
assert spec is not None and spec.loader is not None
store: Any = importlib.util.module_from_spec(spec)
sys.modules["rpi_hailo_store"] = store
spec.loader.exec_module(store)


class StoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.mkdtemp(prefix="rpi-hailo-control-plane-test-store-")
        self.s = store.Store(
            store_path=Path(self._tmpdir) / "store.db",
            artifacts_dir=Path(self._tmpdir) / "artifacts",
        )
        self.s.open()

    def tearDown(self) -> None:
        self.s.close()

    def test_migration_applies_cleanly(self) -> None:
        conn = self.s._conn_or_open()
        identity = conn.execute("SELECT FormatName, FormatVersion FROM DatabaseIdentity WHERE Id = 1").fetchone()
        self.assertIsNotNone(identity)
        self.assertEqual(identity, ("rpi-hailo-control-plane", 3))
        migrations = conn.execute("SELECT Version, Name FROM SchemaMigrations ORDER BY Version").fetchall()
        self.assertEqual(migrations, [
            (1, "001_initial_schema"),
            (2, "002_fingerprint_index"),
            (3, "003_operation_receipts"),
        ])
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertIn("Artifacts", tables)
        self.assertIn("DatabaseIdentity", tables)
        self.assertIn("SchemaMigrations", tables)

    def test_operation_receipt_round_trip(self) -> None:
        operation_id = self.s.begin_operation(
            "select-agent", "example-coder:1.5b", "0123456789abcdef"
        )
        started = self.s.latest_operation()
        assert started is not None
        self.assertEqual(started["operation_id"], operation_id)
        self.assertEqual((started["stage"], started["outcome"]),
                         ("preflight", "in_progress"))

        self.s.advance_operation(operation_id, "perform")
        self.s.advance_operation(operation_id, "verify")
        self.s.finish_operation(
            operation_id,
            "verified",
            "verify",
            verification="test_prompt_completed",
        )
        receipt = self.s.latest_operation()
        assert receipt is not None
        self.assertEqual((receipt["outcome"], receipt["verification"]),
                         ("verified", "test_prompt_completed"))
        self.assertIsNotNone(receipt["completed_at_utc"])
        self.assertEqual(self.s.latest_verified_load(), {
            "model": "example-coder:1.5b",
            "verified_at_utc": receipt["completed_at_utc"],
        })
        with self.assertRaises(store.StoreError):
            self.s.advance_operation(operation_id, "perform")

    def test_restart_marks_in_progress_operation_failed(self) -> None:
        operation_id = self.s.begin_operation(
            "load", "example-coder:1.5b", "0123456789abcdef"
        )
        self.s.advance_operation(operation_id, "perform")
        self.s.close()
        self.s.open()
        receipt = self.s.latest_operation()
        self.assertEqual((receipt["outcome"], receipt["stage"], receipt["reason"]),
                         ("failed", "perform", "interrupted_by_restart"))
        self.assertIsNotNone(receipt["completed_at_utc"])

    def test_operation_receipts_are_bounded(self) -> None:
        for _ in range(store.MAX_COMPLETED_OPERATIONS + 5):
            operation_id = self.s.begin_operation(
                "lock", "locked", "0123456789abcdef"
            )
            self.s.finish_operation(
                operation_id, "verified", "verify", verification="guard_state_applied"
            )
        conn = self.s._conn_or_open()
        total = conn.execute("SELECT COUNT(*) FROM OperationReceipts").fetchone()[0]
        self.assertEqual(total, store.MAX_COMPLETED_OPERATIONS)

    def test_in_progress_operation_count_is_bounded(self) -> None:
        for index in range(store.MAX_IN_PROGRESS_OPERATIONS):
            self.s.begin_operation(
                "lock", f"locked-{index}", "0123456789abcdef"
            )
        with self.assertRaises(store.StoreError):
            self.s.begin_operation("lock", "overflow", "0123456789abcdef")

    def test_operation_receipt_rejects_terminal_state_without_reason(self) -> None:
        operation_id = self.s.begin_operation(
            "load", "example-coder:1.5b", "0123456789abcdef"
        )
        conn = self.s._conn_or_open()
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute(
                "UPDATE OperationReceipts SET CompletedAtUtc = ?, Outcome = 'blocked' "
                "WHERE OperationId = ?",
                (store.utc_now(), operation_id),
            )
        conn.rollback()
        self.assertEqual(self.s.latest_operation()["outcome"], "in_progress")

    def test_checksum_mismatch_refuses(self) -> None:
        self.s.close()
        canonical = store.MIGRATIONS
        # Reopen with mutated migration SQL: the recorded checksum (from the
        # first open) won't match the canonical text, so open must refuse.
        bad_sql = canonical[0][2] + "\n-- tampered\n"
        store.MIGRATIONS = [(1, "001_initial_schema", bad_sql)]
        try:
            tmpdir = tempfile.mkdtemp(prefix="rpi-hailo-control-plane-test-checksum-")
            s2 = store.Store(
                store_path=Path(tmpdir) / "store.db",
                artifacts_dir=Path(tmpdir) / "artifacts",
            )
            # First open applies the (bad) migration and records its checksum.
            s2.open()
            s2.close()
            # Now change the canonical SQL text so the recorded checksum is stale.
            store.MIGRATIONS = [(1, "001_initial_schema", canonical[0][2])]
            s3 = store.Store(
                store_path=Path(tmpdir) / "store.db",
                artifacts_dir=Path(tmpdir) / "artifacts",
            )
            with self.assertRaises(store.StoreError):
                s3.open()
        finally:
            store.MIGRATIONS = canonical

    def test_foreign_key_check_passes(self) -> None:
        # Migration applies and PRAGMA foreign_key_check is clean.
        conn = self.s._conn_or_open()
        issues = conn.execute("PRAGMA foreign_key_check").fetchall()
        self.assertEqual(issues, [])

    def test_artifact_round_trip(self) -> None:
        data = b"hello artifact"
        ref = self.s.store_artifact("model-qwen", "model", data, note="test model")
        self.assertEqual(ref.storage_key, "model-qwen")
        self.assertEqual(ref.kind, "model")
        self.assertEqual(ref.length, len(data))
        self.assertEqual(ref.hash, store.sha256_hex(data))
        self.assertTrue(ref.path.exists())
        self.assertEqual(ref.path.read_bytes(), data)

    def test_artifact_idempotent_re_store(self) -> None:
        data = b"same content again"
        ref1 = self.s.store_artifact("key-a", "model", data)
        ref2 = self.s.store_artifact("key-a", "model", data)
        self.assertEqual(ref1.hash, ref2.hash)
        self.assertEqual(ref1.length, ref2.length)

    def test_artifact_collision_refuses_overwrite(self) -> None:
        self.s.store_artifact("key-b", "model", b"content one")
        with self.assertRaises(store.StoreError):
            self.s.store_artifact("key-b", "model", b"content two different length")

    def test_get_artifact_verifies_on_disk_blob(self) -> None:
        data = b"verify me"
        self.s.store_artifact("key-c", "prompt", data)
        ref = self.s.get_artifact("key-c")
        self.assertEqual(ref.path.read_bytes(), data)

    def test_get_artifact_missing_blob(self) -> None:
        self.s.store_artifact("key-d", "model", b"data")
        conn = self.s._conn_or_open()
        row = conn.execute("SELECT Hash FROM Artifacts WHERE StorageKey = ?", ("key-d",)).fetchone()
        store.artifact_path(row[0]).unlink()
        with self.assertRaises(store.StoreError):
            self.s.get_artifact("key-d")

    def test_verify_all_clean(self) -> None:
        self.s.store_artifact("key-e", "model", b"x")
        self.assertEqual(self.s.verify_all(), [])

    def test_verify_all_reports_missing_blob(self) -> None:
        self.s.store_artifact("key-f", "model", b"data")
        conn = self.s._conn_or_open()
        row = conn.execute("SELECT Hash FROM Artifacts WHERE StorageKey = ?", ("key-f",)).fetchone()
        store.artifact_path(row[0]).unlink()
        problems = self.s.verify_all()
        self.assertEqual(len(problems), 1)
        self.assertIn("key-f", problems[0])

    def test_list_artifacts_ordered(self) -> None:
        self.s.store_artifact("z-key", "model", b"z")
        self.s.store_artifact("a-key", "prompt", b"a")
        refs = self.s.list_artifacts()
        self.assertEqual(len(refs), 2)
        self.assertEqual({r.storage_key for r in refs}, {"a-key", "z-key"})

    def test_hash_check_constraint_rejects_bad_hash(self) -> None:
        conn = self.s._conn_or_open()
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO Artifacts (ArtifactId, StorageKey, Kind, Hash, Length, CreatedAtUtc) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                ("bad-hash-id", "bad-key", "model", "not-a-hex-hash", 0, store.utc_now()),
            )
        conn.rollback()

    def test_negative_length_rejected(self) -> None:
        conn = self.s._conn_or_open()
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO Artifacts (ArtifactId, StorageKey, Kind, Hash, Length, CreatedAtUtc) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                ("neg-len-id", "neg-key", "model", "0" * 64, -1, store.utc_now()),
            )
        conn.rollback()

    # -- fingerprint tests ---------------------------------------------

    def test_fingerprint_round_trip(self) -> None:
        import tempfile
        from pathlib import Path as _Path

        # Create a temp file inside the repo so it resolves under BASE_DIR.
        tmp = tempfile.NamedTemporaryFile(dir=ROOT, delete=False, suffix=".txt")
        try:
            tmp.write(b"fingerprint me")
            tmp.close()
            rel = _Path(tmp.name).relative_to(ROOT).as_posix()
            result = self.s.fingerprint_files([rel])
            self.assertEqual(result.verdict, "Proceed")
            self.assertEqual(result.findings, [])
            self.assertEqual(len(result.entries), 1)
            self.assertEqual(result.entries[0].path, rel)
            self.assertEqual(result.entries[0].sha256, store.sha256_hex(b"fingerprint me"))
        finally:
            _Path(tmp.name).unlink(missing_ok=True)

    def test_fingerprint_detects_change(self) -> None:
        import tempfile
        from pathlib import Path as _Path

        tmp = tempfile.NamedTemporaryFile(dir=ROOT, delete=False, suffix=".txt")
        try:
            tmp.write(b"version one")
            tmp.close()
            rel = _Path(tmp.name).relative_to(ROOT).as_posix()
            r1 = self.s.fingerprint_files([rel])
            self.assertEqual(r1.verdict, "Proceed")

            _Path(tmp.name).write_bytes(b"version two changed")
            r2 = self.s.fingerprint_files([rel])
            self.assertEqual(r2.verdict, "Block")
            self.assertIn(rel, r2.findings[0])
        finally:
            _Path(tmp.name).unlink(missing_ok=True)

    def test_fingerprint_detects_new_and_removed(self) -> None:
        import tempfile
        from pathlib import Path as _Path

        t1 = tempfile.NamedTemporaryFile(dir=ROOT, delete=False, suffix=".txt")
        t1.write(b"file one")
        t1.close()
        r1 = _Path(t1.name).relative_to(ROOT).as_posix()

        t2 = tempfile.NamedTemporaryFile(dir=ROOT, delete=False, suffix=".txt")
        t2.write(b"file two")
        t2.close()
        r2 = _Path(t2.name).relative_to(ROOT).as_posix()

        try:
            first = self.s.fingerprint_files([r1])
            self.assertEqual(first.verdict, "Proceed")

            _Path(t1.name).unlink()
            second = self.s.fingerprint_files([r2])
            self.assertEqual(second.verdict, "Block")
            self.assertIn(r1, second.findings[0])
            self.assertIn(r2, second.findings[1])
        finally:
            _Path(t1.name).unlink(missing_ok=True)
            _Path(t2.name).unlink(missing_ok=True)

    def test_verify_fingerprints_clean(self) -> None:
        import tempfile
        from pathlib import Path as _Path

        tmp = tempfile.NamedTemporaryFile(dir=ROOT, delete=False, suffix=".txt")
        try:
            tmp.write(b"verify this")
            tmp.close()
            rel = _Path(tmp.name).relative_to(ROOT).as_posix()
            self.s.fingerprint_files([rel])
            problems = self.s.verify_fingerprints()
            self.assertEqual(problems, [])
        finally:
            _Path(tmp.name).unlink(missing_ok=True)

    def test_verify_fingerprints_detects_tamper(self) -> None:
        import tempfile
        from pathlib import Path as _Path

        tmp = tempfile.NamedTemporaryFile(dir=ROOT, delete=False, suffix=".txt")
        try:
            tmp.write(b"original")
            tmp.close()
            rel = _Path(tmp.name).relative_to(ROOT).as_posix()
            self.s.fingerprint_files([rel])
            _Path(tmp.name).write_bytes(b"tampered")
            problems = self.s.verify_fingerprints()
            self.assertEqual(len(problems), 1)
            self.assertIn("hash mismatch", problems[0])
        finally:
            _Path(tmp.name).unlink(missing_ok=True)

    def test_verify_fingerprints_no_run(self) -> None:
        problems = self.s.verify_fingerprints()
        self.assertEqual(len(problems), 1)
        self.assertIn("no fingerprint run recorded", problems[0])


if __name__ == "__main__":
    unittest.main()
