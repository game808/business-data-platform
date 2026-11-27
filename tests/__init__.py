"""测试包初始化。

部分用例直接使用默认数据目录（`<repo>/data/dashboard.db`）而不自建临时库，
干净检出时该文件不存在会报 `no such table: dataset_revision`。这里按需建表，
让全新 clone 也能直接跑完整套件。
"""
import storage

storage.init_storage()
