import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
import app_paths


class DesktopPathTests(unittest.TestCase):
    def test_windows_frozen_data_is_outside_application(self):
        with patch.object(sys,'frozen',True,create=True), patch.object(sys,'platform','win32'), \
             patch.dict(os.environ,{'LOCALAPPDATA':'C:/Users/test/AppData/Local'}):
            with patch.dict(os.environ):
                os.environ.pop('DASHBOARD_DATA_DIR',None)
                self.assertEqual(app_paths.data_dir(),Path('C:/Users/test/AppData/Local/DataPlatform'))

    def test_frozen_resources_and_explicit_data_directory(self):
        with patch.object(sys,'frozen',True,create=True),patch.object(sys,'_MEIPASS','/tmp/frozen-app',create=True), \
             patch.dict(os.environ,{'DASHBOARD_DATA_DIR':'/tmp/user-data'}):
            self.assertEqual(app_paths.web_root(),Path('/tmp/frozen-app/web'))
            self.assertEqual(app_paths.data_dir(),Path('/tmp/user-data'))
