"""网页资源与数据目录；支持 DASHBOARD_DATA_DIR 覆盖。"""
import os
from pathlib import Path

def resource_root() -> Path:
    """Web source and static resource directory."""
    return Path(__file__).resolve().parent


def resource_path(name: str) -> Path:
    """资源根下的只读文件；本地真实配置优先，缺少时回退到仓库里的 *.sample.json。

    真实配置（含渠道/人员名单）不进版本库，公开仓库只带脱敏样例。
    """
    path = resource_root() / name
    if path.exists():
        return path
    sample = path.with_name(path.stem + '.sample' + path.suffix)
    return sample if sample.exists() else path


def web_root() -> Path:
    """前端静态资源目录 web/。"""
    return resource_root() / "web"


def data_dir() -> Path:
    """可写数据目录（存放 SQLite、每日备份）。"""
    override = os.environ.get("DASHBOARD_DATA_DIR")
    if override:
        return Path(override)
    return resource_root() / "data"


def source_revision() -> str:
    import hashlib
    digest = hashlib.sha256()
    for path in sorted(resource_root().glob('*.py')):
        digest.update(path.name.encode('utf-8'))
        digest.update(path.read_bytes())
    return digest.hexdigest()
