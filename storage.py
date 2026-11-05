from __future__ import annotations

import json
import hashlib
import os
import sqlite3
import zlib
import uuid
from contextlib import contextmanager
from threading import RLock
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any


from app_paths import data_dir
DB_PATH = Path(os.environ.get("DASHBOARD_DB", data_dir() / "dashboard.db"))
BACKUP_LOCK = RLock()


def daily_backup() -> None:
    """每天首次上传前保存一致的 SQLite 快照，包含 WAL 中已提交的数据。"""
    with BACKUP_LOCK:
        folder = DB_PATH.parent / "backups"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / (DB_PATH.stem + "-" + datetime.now().strftime("%Y-%m-%d") + ".sqlite")
        if target.exists():
            return
        temporary = folder / (uuid.uuid4().hex + ".tmp")
        source = _connect()
        destination = sqlite3.connect(temporary)
        try:
            source.backup(destination)
        finally:
            destination.close()
            source.close()
        temporary.replace(target)


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=20)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA foreign_keys=ON")
    return connection


@contextmanager
def _connection():
    """提供事务语义，并确保每次数据库访问后确定性关闭连接。"""
    connection = _connect()
    try:
        with connection:
            yield connection
    finally:
        connection.close()


@lru_cache(maxsize=32)
def _get_dataset_cached(db_path: str, dataset_id: str) -> dict[str, Any] | None:
    """缓存已解压的数据集，避免切换看板时反复解压同一份 JSON。"""
    with _connection() as connection:
        row = connection.execute("SELECT * FROM datasets WHERE id = ?", (dataset_id,)).fetchone()
    if row is None:
        return None
    records = json.loads(zlib.decompress(row["records_blob"]).decode("utf-8"))
    return {
        "id": row["id"], "fileName": row["file_name"], "createdAt": row["created_at"],
        "rowCount": row["row_count"], "schema": json.loads(row["schema_json"]), "records": records,
        "sourceHash":hashlib.sha256(row["records_blob"]).hexdigest(),
    }


def list_refund_reviews():
    with _connection() as connection:
        if not connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='refund_reviews'").fetchone():
            return {}
        rows = connection.execute('SELECT * FROM refund_reviews ORDER BY id').fetchall()
    return {row['audit_key']: dict(row) for row in rows}


def save_refund_review(audit_key, resolved, note):
    import re
    if not isinstance(audit_key, str) or not re.fullmatch(r'[0-9a-f]{64}', audit_key):
        raise ValueError('核对记录编号无效')
    if not isinstance(resolved, bool) or not isinstance(note, str) or not note.strip() or len(note) > 1000:
        raise ValueError('请填写核对备注（不超过1000字）')
    with _connection() as connection:
        connection.execute('INSERT INTO refund_reviews (audit_key,resolved,note,created_at) VALUES (?,?,?,?)',
                           (audit_key, int(resolved), note.strip(), datetime.now().astimezone().isoformat(timespec='seconds')))
        connection.execute('UPDATE dataset_revision SET revision=revision+1 WHERE id=1')
        connection.execute("UPDATE business_revisions SET revision=revision+1 WHERE business_type='rights_product'")
    return {'ok': True}


def init_storage() -> None:
    _get_dataset_cached.cache_clear()
    with _connection() as connection:
        connection.execute('CREATE TABLE IF NOT EXISTS refund_reviews (id INTEGER PRIMARY KEY, audit_key TEXT NOT NULL, resolved INTEGER NOT NULL, note TEXT NOT NULL, created_at TEXT NOT NULL)')
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS datasets (
                id TEXT PRIMARY KEY,
                file_name TEXT NOT NULL,
                created_at TEXT NOT NULL,
                row_count INTEGER NOT NULL,
                schema_json TEXT NOT NULL,
                records_blob BLOB NOT NULL,
                content_hash TEXT,
                record_hash TEXT
            );
            CREATE TABLE IF NOT EXISTS analysis_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dataset_id TEXT NOT NULL REFERENCES datasets(id),
                created_at TEXT NOT NULL,
                config_json TEXT NOT NULL,
                summary_json TEXT NOT NULL,
                quality_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_analysis_created_at
                ON analysis_history(created_at DESC);
            CREATE TABLE IF NOT EXISTS dataset_revision (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                revision INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS deletion_backups (
                id TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload BLOB NOT NULL,
                file_count INTEGER NOT NULL, restored INTEGER NOT NULL DEFAULT 0
            );
            INSERT OR IGNORE INTO dataset_revision VALUES (1, 0);
            CREATE TRIGGER IF NOT EXISTS datasets_revision_insert AFTER INSERT ON datasets
            BEGIN UPDATE dataset_revision SET revision = revision + 1 WHERE id = 1; END;
            CREATE TRIGGER IF NOT EXISTS datasets_revision_update AFTER UPDATE ON datasets
            BEGIN UPDATE dataset_revision SET revision = revision + 1 WHERE id = 1; END;
            CREATE TRIGGER IF NOT EXISTS datasets_revision_delete AFTER DELETE ON datasets
            BEGIN UPDATE dataset_revision SET revision = revision + 1 WHERE id = 1; END;
            """
        )
        connection.execute('CREATE TABLE IF NOT EXISTS business_revisions (business_type TEXT PRIMARY KEY,revision INTEGER NOT NULL)')
        for kind in ('rights_product','micro_topup','qinghai_topup','manager_topup'):
            connection.execute('INSERT OR IGNORE INTO business_revisions VALUES(?,0)',(kind,))
        def affected(alias):
            kind = f"COALESCE(json_extract({alias}.schema_json,'$.businessType'),'')"
            return (f"({kind} NOT IN ('rights_product','rights_retention','rights_refund','micro_topup','qinghai_topup','manager_topup','topup_total') "
                    f"OR business_type={kind} "
                    f"OR ({kind} IN ('rights_retention','rights_refund') AND business_type='rights_product') "
                    f"OR ({kind}='topup_total' AND business_type IN ('micro_topup','qinghai_topup')) "
                    f"OR ({kind}='manager_topup' AND business_type='qinghai_topup'))")
        for action, condition in [('INSERT',affected('NEW')),('DELETE',affected('OLD')),('UPDATE',affected('NEW')+' OR '+affected('OLD'))]:
            connection.execute(f'CREATE TRIGGER IF NOT EXISTS datasets_business_{action.lower()} AFTER {action} ON datasets BEGIN UPDATE business_revisions SET revision=revision+1 WHERE {condition}; END;')
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(datasets)")}
        if "content_hash" not in columns:
            connection.execute("ALTER TABLE datasets ADD COLUMN content_hash TEXT")
        if "record_hash" not in columns:
            connection.execute("ALTER TABLE datasets ADD COLUMN record_hash TEXT")
        # 兼容旧库：先从 schema 回填，再建立索引；重复旧数据保留但不写入索引字段。
        seen_content: set[str] = set()
        seen_records: set[str] = set()
        for row in connection.execute(
            "SELECT id, schema_json, content_hash, record_hash FROM datasets ORDER BY created_at, rowid"
        ):
            schema = json.loads(row["schema_json"])
            content_hash = row["content_hash"] or schema.get("contentHash")
            record_hash = row["record_hash"] or schema.get("recordHash")
            if content_hash in seen_content:
                content_hash = None
            if record_hash in seen_records:
                record_hash = None
            if content_hash:
                seen_content.add(content_hash)
            if record_hash:
                seen_records.add(record_hash)
            if row["content_hash"] != content_hash or row["record_hash"] != record_hash:
                connection.execute(
                    "UPDATE datasets SET content_hash = ?, record_hash = ? WHERE id = ?",
                    (content_hash, record_hash, row["id"]),
                )
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_datasets_content_hash "
            "ON datasets(content_hash) WHERE content_hash IS NOT NULL"
        )
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_datasets_record_hash "
            "ON datasets(record_hash) WHERE record_hash IS NOT NULL"
        )


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def get_dataset_revision() -> tuple:
    """轻量数据版本：上传/修改/删除才变化，生成分析报表不触发看板重算。"""
    with _connection() as connection:
        revision = connection.execute("SELECT revision FROM dataset_revision WHERE id = 1").fetchone()[0]
    stat = DB_PATH.stat()
    return str(DB_PATH.resolve()), stat.st_dev, stat.st_ino, revision


def save_dataset(dataset_id: str, file_name: str, records: list[dict[str, Any]], schema: dict[str, Any]) -> None:
    daily_backup()
    raw = json.dumps(records, ensure_ascii=False, default=str, separators=(",", ":")).encode("utf-8")
    compressed = zlib.compress(raw, level=1)
    with _connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        content_hash = schema.get("contentHash")
        record_hash = schema.get("recordHash")
        try:
            connection.execute(
                """
                INSERT INTO datasets
                    (id, file_name, created_at, row_count, schema_json, records_blob,
                     content_hash, record_hash)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    file_name=excluded.file_name,
                    created_at=excluded.created_at,
                    row_count=excluded.row_count,
                    schema_json=excluded.schema_json,
                    records_blob=excluded.records_blob,
                    content_hash=excluded.content_hash,
                    record_hash=excluded.record_hash
                """,
                (
                    dataset_id,
                    file_name,
                    _now(),
                    len(records),
                    json.dumps(schema, ensure_ascii=False),
                    compressed,
                    content_hash,
                    record_hash,
                ),
            )
        except sqlite3.IntegrityError as error:
            if "content_hash" in str(error) or "record_hash" in str(error):
                raise ValueError("文件或数据内容已存在，请勿重复上传") from error
            raise
    _get_dataset_cached.cache_clear()


def get_dataset(dataset_id: str) -> dict[str, Any] | None:
    cached = _get_dataset_cached(str(DB_PATH.resolve()), dataset_id)
    if cached is None:
        return None
    return {**cached, "schema": dict(cached["schema"])}


def find_dataset_by_hash(*, content_hash: str | None = None,
                         record_hash: str | None = None) -> dict[str, Any] | None:
    """通过索引查找重复数据，避免解析全部历史 schema。"""
    if not content_hash and not record_hash:
        return None
    column, value = ("content_hash", content_hash) if content_hash else ("record_hash", record_hash)
    with _connection() as connection:
        row = connection.execute(
            f"SELECT id, file_name, created_at, row_count, schema_json FROM datasets WHERE {column} = ?",
            (value,),
        ).fetchone()
    if row is None:
        return None
    return {
        "datasetId": row["id"], "fileName": row["file_name"],
        "createdAt": row["created_at"], "rowCount": row["row_count"],
        **json.loads(row["schema_json"]),
    }


def update_dataset_hashes(dataset_id: str, *, content_hash: str | None = None,
                          record_hash: str | None = None) -> None:
    """为旧数据补写哈希；同时更新 schema，兼容旧版本程序读取。"""
    if not content_hash and not record_hash:
        return
    with _connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT schema_json, content_hash, record_hash FROM datasets WHERE id = ?", (dataset_id,)
        ).fetchone()
        if row is None:
            return
        schema = json.loads(row["schema_json"])
        if content_hash:
            schema["contentHash"] = content_hash
        if record_hash:
            schema["recordHash"] = record_hash
        try:
            connection.execute(
                "UPDATE datasets SET schema_json = ?, content_hash = ?, record_hash = ? WHERE id = ?",
                (json.dumps(schema, ensure_ascii=False), content_hash or row["content_hash"],
                 record_hash or row["record_hash"], dataset_id),
            )
        except sqlite3.IntegrityError as error:
            if "content_hash" in str(error) or "record_hash" in str(error):
                raise ValueError("文件或数据内容已存在，请勿重复上传") from error
            raise
    _get_dataset_cached.cache_clear()


def list_datasets(limit: int | None = 50) -> list[dict[str, Any]]:
    with _connection() as connection:
        sql = "SELECT id, file_name, created_at, row_count, schema_json, content_hash, record_hash FROM datasets ORDER BY created_at DESC, rowid DESC"
        rows = connection.execute(sql if limit is None else sql + " LIMIT ?", () if limit is None else (limit,)).fetchall()
    result = []
    for row in rows:
        schema = json.loads(row["schema_json"])
        result.append({
            "datasetId": row["id"],
            "fileName": row["file_name"],
            "createdAt": row["created_at"],
            "rowCount": row["row_count"],
            **schema,
            "contentHash": row["content_hash"] or schema.get("contentHash"),
            "recordHash": row["record_hash"] or schema.get("recordHash"),
        })
    return result


def delete_dataset(dataset_id: str) -> dict[str, Any] | None:
    """删除一份数据及其生成的统计记录；事务保证不会留下孤立记录。"""
    with _connection() as connection:
        row = connection.execute(
            "SELECT file_name, row_count FROM datasets WHERE id = ?", (dataset_id,)
        ).fetchone()
        if row is None:
            return None
        connection.execute("DELETE FROM analysis_history WHERE dataset_id = ?", (dataset_id,))
        connection.execute("DELETE FROM datasets WHERE id = ?", (dataset_id,))
    _get_dataset_cached.cache_clear()
    return {"datasetId": dataset_id, "fileName": row["file_name"], "rowCount": row["row_count"]}


def delete_datasets(dataset_ids: list[str]) -> dict:
    if not isinstance(dataset_ids, list) or not all(isinstance(item, str) and item for item in dataset_ids):
        raise ValueError("请选择有效的数据文件")
    ids = list(dict.fromkeys(dataset_ids))
    if not ids or len(ids) > 500 or not all(isinstance(item, str) for item in ids):
        raise ValueError("请选择有效的数据文件（最多 500 份）")
    with _connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        marks = ",".join("?" for _ in ids)
        rows = connection.execute(f"SELECT * FROM datasets WHERE id IN ({marks})", ids).fetchall()
        if len(rows) != len(ids):
            raise ValueError("部分文件已经变化，请刷新后重试；本次未删除任何文件")
        history = connection.execute(f"SELECT * FROM analysis_history WHERE dataset_id IN ({marks})", ids).fetchall()
        payload = {"datasets": [{**dict(row), "records_blob": bytes(row["records_blob"]).hex()} for row in rows],
                   "history": [dict(row) for row in history]}
        backup_id = uuid.uuid4().hex
        connection.execute("INSERT INTO deletion_backups VALUES (?, ?, ?, ?, 0)",
                           (backup_id, _now(), zlib.compress(json.dumps(payload).encode()), len(ids)))
        connection.execute(f"DELETE FROM analysis_history WHERE dataset_id IN ({marks})", ids)
        connection.execute(f"DELETE FROM datasets WHERE id IN ({marks})", ids)
    _get_dataset_cached.cache_clear()
    return {"backupId": backup_id, "deletedCount": len(ids)}


def list_deletion_backups() -> list[dict]:
    with _connection() as connection:
        return [dict(row) for row in connection.execute(
            "SELECT id, created_at, file_count FROM deletion_backups WHERE restored=0 ORDER BY created_at DESC")]


def restore_deletion_backup(backup_id: str) -> None:
    with _connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT payload FROM deletion_backups WHERE id=? AND restored=0", (backup_id,)).fetchone()
        if row is None:
            raise ValueError("备份不存在或已经恢复")
        payload = json.loads(zlib.decompress(row["payload"]))
        for item in payload["datasets"]:
            if connection.execute("SELECT 1 FROM datasets WHERE id=?", (item["id"],)).fetchone():
                raise ValueError("部分文件已经存在，本次未恢复任何记录，请先刷新核对")
        for item in payload["datasets"]:
            schema = json.loads(item["schema_json"])
            connection.execute(
                """INSERT INTO datasets
                   (id,file_name,created_at,row_count,schema_json,records_blob,content_hash,record_hash)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (item["id"], item["file_name"], item["created_at"], item["row_count"],
                 item["schema_json"], bytes.fromhex(item["records_blob"]),
                 item.get("content_hash") or schema.get("contentHash"),
                 item.get("record_hash") or schema.get("recordHash")),
            )
        for item in payload["history"]:
            connection.execute("INSERT INTO analysis_history (dataset_id,created_at,config_json,summary_json,quality_json) VALUES (?,?,?,?,?)",
                               tuple(item[key] for key in ("dataset_id", "created_at", "config_json", "summary_json", "quality_json")))
        connection.execute("UPDATE deletion_backups SET restored=1 WHERE id=?", (backup_id,))
    _get_dataset_cached.cache_clear()


def save_analysis(dataset_id: str, config: dict[str, Any], result: dict[str, Any]) -> None:
    with _connection() as connection:
        connection.execute(
            """
            INSERT INTO analysis_history
                (dataset_id, created_at, config_json, summary_json, quality_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                dataset_id,
                _now(),
                json.dumps(config, ensure_ascii=False),
                json.dumps(result["summary"], ensure_ascii=False),
                json.dumps(result["quality"], ensure_ascii=False),
            ),
        )


def list_history(limit: int = 30) -> list[dict[str, Any]]:
    with _connection() as connection:
        rows = connection.execute(
            """
            SELECT h.id, h.dataset_id, h.created_at, h.config_json, h.summary_json,
                   h.quality_json, d.file_name
            FROM analysis_history h
            JOIN datasets d ON d.id = h.dataset_id
            ORDER BY h.id DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "datasetId": row["dataset_id"],
            "fileName": row["file_name"],
            "createdAt": row["created_at"],
            "config": json.loads(row["config_json"]),
            "summary": json.loads(row["summary_json"]),
            "quality": json.loads(row["quality_json"]),
        }
        for row in rows
    ]


def get_business_revision(business_type):
    with _connection() as db:
        exists=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='business_revisions'").fetchone()
        row=db.execute('SELECT revision FROM business_revisions WHERE business_type=?',(business_type,)).fetchone() if exists else None
    if row is None: return get_dataset_revision()
    stat=DB_PATH.stat()
    return str(DB_PATH.resolve()),stat.st_dev,stat.st_ino,business_type,row[0]
