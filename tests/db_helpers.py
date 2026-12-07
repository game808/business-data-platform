"""测试公用：临时数据库与结算表初始化。"""
import tempfile
from pathlib import Path
from unittest.mock import patch

import settlement
import storage


class TempDatabase:
    """把 storage.DB_PATH 指向临时文件，退出时还原并清理。"""

    def __init__(self, name: str = 'test.db'):
        self.name = name
        self._temp = None
        self._patch = None

    def start(self, with_settlement: bool = False):
        self._temp = tempfile.TemporaryDirectory()
        self._patch = patch.object(storage, 'DB_PATH', Path(self._temp.name) / self.name)
        self._patch.start()
        storage.init_storage()
        if with_settlement:
            settlement.init_settlement()
        return self

    @property
    def folder(self):
        return Path(self._temp.name)

    def stop(self):
        if self._patch:
            self._patch.stop()
        if self._temp:
            self._temp.cleanup()
