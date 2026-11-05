import base64
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from desktop import DownloadApi

class NativeDownloadTests(unittest.TestCase):
 def test_save_file_returns_existing_path_and_preserves_previous(self):
  with tempfile.TemporaryDirectory() as folder,patch('desktop.Path.home',return_value=Path(folder)),patch('desktop.log'):
   api=DownloadApi();payload=base64.b64encode(b'PK-test-workbook').decode()
   first=api.save_download('测试账单.xlsx',payload);second=api.save_download('测试账单.xlsx',payload)
   self.assertTrue(first['ok']);self.assertEqual(Path(first['path']).read_bytes(),b'PK-test-workbook');self.assertNotEqual(first['path'],second['path'])
 def test_open_only_existing_xlsx_in_downloads(self):
  with tempfile.TemporaryDirectory() as folder,patch('desktop.Path.home',return_value=Path(folder)),patch('subprocess.run') as run:
   api=DownloadApi();self.assertFalse(api.open_download('../secrets.xlsx')['ok']);self.assertFalse(api.open_download('missing.xlsx')['ok']);run.assert_not_called()
   target=Path(folder)/'Downloads'/'账单.xlsx';target.parent.mkdir();target.write_bytes(b'PK')
   self.assertTrue(api.open_download('账单.xlsx')['ok']);run.assert_called_once()
