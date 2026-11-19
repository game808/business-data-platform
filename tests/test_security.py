import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch
import app
import analytics
import storage
from auth_helpers import authenticated


class SecurityTests(unittest.TestCase):
    def handler(self, **headers):
        handler = app.DashboardHandler.__new__(app.DashboardHandler)
        handler.server = SimpleNamespace(server_port=8765, server_address=('127.0.0.1', 8765))
        handler.headers = {'Host': '127.0.0.1:8765', 'X-Dashboard-Request': '1', **headers}
        handler._error = Mock()
        handler._json = Mock()
        handler.path = '/api/upload'
        return handler

    def test_cross_site_and_rebinding_rejected(self):
        for headers in [{'Origin': 'https://evil.example'}, {'Host': 'evil.example:8765'}, {'X-Dashboard-Request': ''}]:
            handler = self.handler(**headers)
            handler._handle_post = Mock()
            handler.do_POST()
            handler._handle_post.assert_not_called()
            self.assertEqual(handler._error.call_args.args[0], 403)

    def test_local_request_and_upload_lock_release(self):
        handler = self.handler(Origin='http://127.0.0.1:8765')
        handler._handle_post = Mock(side_effect=RuntimeError('test'))
        with authenticated():
            with self.assertRaises(RuntimeError):
                handler.do_POST()
            self.assertTrue(app.UPLOAD_SLOT.acquire(blocking=False))
            try:
                other = self.handler()
                other._handle_post = Mock()
                other.do_POST()
                other._handle_post.assert_not_called()
                self.assertEqual(other._error.call_args.args[0], 429)
            finally:
                app.UPLOAD_SLOT.release()

    def test_row_overflow_fails_instead_of_truncating(self):
        with patch.object(analytics, 'MAX_ROWS', 2):
            with self.assertRaises(ValueError):
                analytics._rows_to_records(iter([['v'], [1], [2], [3]]))
            self.assertEqual(len(analytics._rows_to_records(iter([['v'], [1], [2]]))), 2)

    def test_zip_size_guard(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, 'w', zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('xl/worksheets/sheet1.xml', 'x' * 1000)
        with patch.object(analytics, 'MAX_XLSX_EXPANDED', 100):
            with self.assertRaises(ValueError):
                analytics.validate_xlsx(data.getvalue())

    def test_short_request_body_rejected(self):
        handler = self.handler(**{'Content-Length': '10'})
        handler.rfile = io.BytesIO(b'ab')
        with authenticated():
            handler.do_POST()
        self.assertEqual(handler._error.call_args.args[0], 400)

    def test_legacy_delete_uses_backup(self):
        handler = self.handler()
        handler.path = '/api/dataset?id=test'
        with patch.object(app, 'get_dataset', return_value={'id': 'test'}), patch.object(app, 'delete_datasets', return_value={'backupId': 'saved'}) as delete:
            with authenticated():
                handler.do_DELETE()
        delete.assert_called_once_with(['test'])
        self.assertEqual(handler._json.call_args.args[1]['backupId'], 'saved')

    def test_size_limit_rejects_before_read(self):
        handler = self.handler(**{'Content-Length': str(app.MAX_UPLOAD_BYTES + 1)})
        handler.rfile = Mock()
        with authenticated():
            handler.do_POST()
        handler.rfile.read.assert_not_called()
        self.assertEqual(handler._error.call_args.args[0], 413)

    def test_concurrent_duplicate_save_is_atomic(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(storage, 'DB_PATH', Path(directory) / 'db.sqlite'):
            storage.init_storage()
            def save(key):
                try:
                    storage.save_dataset(key, key+'.csv', [{'a': 1}], {'contentHash': 'same'})
                    return True
                except ValueError:
                    return False
            with ThreadPoolExecutor(2) as pool:
                results = list(pool.map(save, ['a', 'b']))
            self.assertEqual(sum(results), 1)
            self.assertEqual(len(storage.list_datasets()), 1)
            storage._get_dataset_cached.cache_clear()
