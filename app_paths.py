"""打包 / 源码双模式下的资源根与可写数据目录定位。

只读资源（web/、*.json、statement-template.xlsx、voucher_ocr.swift）统一从
``resource_root()`` 取；可写数据（SQLite、每日备份）统一从 ``data_dir()`` 取。

- 源码运行（``python3 app.py``）：
  资源根 = 项目根目录；数据目录 = 项目根/data，与历史行为一致。
- PyInstaller 打包后（``sys.frozen`` 为真）：
  资源根 = ``sys._MEIPASS``（--add-data 展开的只读资源目录）；
  数据目录 = ~/Library/Application Support/数据分析平台，避免写入只读的 .app 包。

可用环境变量覆盖：
- ``DASHBOARD_DB``：指定 SQLite 文件完整路径（优先级最高，storage.py 使用）。
- ``DASHBOARD_DATA_DIR``：指定可写数据目录（其下放置 dashboard.db、backups）。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "数据分析平台"


def is_frozen() -> bool:
    """是否运行在 PyInstaller 打包后的环境中。"""
    return bool(getattr(sys, "frozen", False))


def resource_root() -> Path:
    """只读资源根目录。"""
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def resource_path(name: str) -> Path:
    """资源根下的只读文件，如 resource_path('business_rules.json')。"""
    return resource_root() / name


def web_root() -> Path:
    """前端静态资源目录 web/。"""
    return resource_root() / "web"


def data_dir() -> Path:
    """可写数据目录（存放 SQLite、每日备份）。"""
    override = os.environ.get("DASHBOARD_DATA_DIR")
    if override:
        return Path(override)
    if is_frozen():
        if sys.platform == 'win32':
            local = os.environ.get('LOCALAPPDATA')
            return (Path(local) if local else Path.home() / 'AppData' / 'Local') / 'DataPlatform'
        return Path.home() / "Library" / "Application Support" / APP_NAME
    return resource_root() / "data"
