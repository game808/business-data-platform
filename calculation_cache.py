"""Disposable, content-addressed derived data. Raw files and ledger snapshots are never changed."""
import hashlib
import json
import zlib
import sqlite3
import logging
import storage

ALGORITHM_VERSION = 'measures-v5-source-index'


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, default=str,
                                     separators=(',', ':')).encode()).hexdigest()


def get_or_build(namespace, dependencies, build):
    key = digest([ALGORITHM_VERSION, dependencies])
    writable=True
    try:
        with storage._connection() as db:
            db.execute('CREATE TABLE IF NOT EXISTS calculation_artifacts (namespace TEXT NOT NULL, cache_key TEXT NOT NULL, payload BLOB NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY(namespace,cache_key))')
            row = db.execute('SELECT payload FROM calculation_artifacts WHERE namespace=? AND cache_key=?', (namespace,key)).fetchone()
    except sqlite3.Error:
        logging.getLogger(__name__).warning('派生缓存不可写，将直接计算；原始记录不受影响')
        row=None;writable=False
    if row:
        try:
            return json.loads(zlib.decompress(row['payload']))
        except (ValueError,zlib.error,UnicodeDecodeError):
            pass  # Derived data is rebuildable; a damaged artifact never replaces a source record.
    value = build()
    payload = zlib.compress(json.dumps(value, ensure_ascii=False, default=str, separators=(',', ':')).encode(), 1)
    # Avoid retaining huge optional caches. Calculation still succeeds without storing them.
    if writable and len(payload) <= 24 * 1024 * 1024:
        try:
            with storage._connection() as db:
                db.execute('INSERT OR REPLACE INTO calculation_artifacts VALUES(?,?,?,?)', (namespace,key,payload,storage._now()))
                db.execute('DELETE FROM calculation_artifacts WHERE rowid IN (SELECT rowid FROM calculation_artifacts ORDER BY created_at DESC,rowid DESC LIMIT -1 OFFSET 96)')
                while db.execute('SELECT COALESCE(SUM(length(payload)),0) FROM calculation_artifacts').fetchone()[0] > 128*1024*1024:
                    db.execute('DELETE FROM calculation_artifacts WHERE rowid=(SELECT rowid FROM calculation_artifacts ORDER BY created_at,rowid LIMIT 1)')
        except sqlite3.Error:
            logging.getLogger(__name__).warning('未保存派生缓存，将在下次读取时重试')
    return value

