import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import storage


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.patch = patch.object(storage, "DB_PATH", Path(self.directory.name) / "test.db")
        self.patch.start()
        storage.init_storage()
        for key in ("a", "b"):
            storage.save_dataset(key, key + ".csv", [{"日期": "2026-09-01", "名称": "O'Reilly"}], {})

    def tearDown(self):
        storage._get_dataset_cached.cache_clear()
        self.patch.stop()
        self.directory.cleanup()

    def test_delete_and_restore_all_records(self):
        result = storage.delete_datasets(["a", "b"])
        self.assertEqual(storage.list_datasets(), [])
        self.assertEqual(len(storage.list_deletion_backups()), 1)
        storage.restore_deletion_backup(result["backupId"])
        self.assertEqual(len(storage.list_datasets()), 2)
        self.assertEqual(storage.get_dataset("a")["records"][0]["名称"], "O'Reilly")
        self.assertEqual(storage.list_deletion_backups(), [])
        with self.assertRaises(ValueError):
            storage.restore_deletion_backup(result["backupId"])

    def test_missing_file_rolls_back_entire_deletion(self):
        with self.assertRaises(ValueError):
            storage.delete_datasets(["a", "missing"])
        self.assertEqual(len(storage.list_datasets()), 2)
        self.assertEqual(storage.list_deletion_backups(), [])

    def test_restore_conflict_preserves_all_data(self):
        result = storage.delete_datasets(["a", "b"])
        storage.save_dataset("b", "new.csv", [{"value": 99}], {})
        with self.assertRaises(ValueError):
            storage.restore_deletion_backup(result["backupId"])
        self.assertIsNone(storage.get_dataset("a"))
        self.assertEqual(storage.get_dataset("b")["records"], [{"value": 99}])

    def test_daily_backup_created_once(self):
        self.assertEqual(len(list((Path(self.directory.name) / "backups").glob("*.sqlite"))), 1)
