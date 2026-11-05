import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import storage


class RefundReviewTests(unittest.TestCase):
    def test_persistent_review_and_reopen_with_history(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(storage, 'DB_PATH', Path(folder)/'test.db'):
            storage.init_storage()
            key = 'a'*64
            before = storage.get_dataset_revision()
            storage.save_refund_review(key, True, '已对照原办理记录')
            self.assertEqual(storage.list_refund_reviews()[key]['resolved'], 1)
            self.assertGreater(storage.get_dataset_revision(), before)
            storage.save_refund_review(key, False, '需重新核对')
            self.assertEqual(storage.list_refund_reviews()[key]['resolved'], 0)
            with storage._connection() as connection:
                self.assertEqual(connection.execute('SELECT COUNT(*) FROM refund_reviews').fetchone()[0], 2)
            with self.assertRaises(ValueError):
                storage.save_refund_review(key, True, ' ')
            with self.assertRaises(ValueError):
                storage.save_refund_review('bad', True, '备注')
