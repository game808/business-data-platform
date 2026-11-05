import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import storage
import profile_settings

class ProfileSettingsTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.db=patch.object(storage,'DB_PATH',Path(self.temp.name)/'test.db');self.db.start()
        self.backup=patch.object(storage,'daily_backup');self.backup.start()
    def tearDown(self):
        self.backup.stop();self.db.stop();self.temp.cleanup()
    def test_save_reload_and_clear(self):
        self.assertEqual(profile_settings.view()['name'],'本地用户')
        value=profile_settings.save({'name':' 测试用户 ','avatar':'data:image/jpeg;base64,/9j//9k='})
        self.assertEqual(profile_settings.view(),value)
        profile_settings.save({'name':'新名称','avatar':''})
        self.assertEqual(profile_settings.view(),{'name':'新名称','avatar':''})
    def test_invalid_profile_is_not_saved(self):
        for value in [{'name':''},{'name':'a\nb'},{'name':'x','avatar':'data:image/svg+xml;base64,PHN2Zz4='},{'name':'x','avatar':'data:image/jpeg;base64,not-valid'},{'name':'x','avatar':'x'*350001}]:
            with self.assertRaises(ValueError):profile_settings.save(value)
        self.assertEqual(profile_settings.view(),{'name':'本地用户','avatar':''})
