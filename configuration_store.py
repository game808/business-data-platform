"""Writable, versioned configuration alongside business data, outside the app bundle."""
import json
import storage
from threading import RLock
_SCHEMA_LOCK = RLock()


def _init(db):
    with _SCHEMA_LOCK:
        db.execute('''CREATE TABLE IF NOT EXISTS platform_configuration (
            version INTEGER PRIMARY KEY, payload TEXT NOT NULL,
            note TEXT NOT NULL, created_at TEXT NOT NULL)''')
        if 'effective_from' not in {row[1] for row in db.execute('PRAGMA table_info(platform_configuration)')}:
            db.execute("ALTER TABLE platform_configuration ADD COLUMN effective_from TEXT NOT NULL DEFAULT ''")

def current():
    with storage._connection() as db:
        _init(db)
        row = db.execute('SELECT * FROM platform_configuration ORDER BY version DESC LIMIT 1').fetchone()
    return ({'version': row['version'], 'settings': json.loads(row['payload']),
             'updatedAt': row['created_at'], 'effectiveFrom': row['effective_from']} if row else
            {'version': 0, 'settings': {}, 'updatedAt': None, 'effectiveFrom': ''})


def history():
    with storage._connection() as db:
        _init(db)
        return [dict(r) for r in db.execute(
            'SELECT version,note,created_at,effective_from FROM platform_configuration ORDER BY version DESC LIMIT 100')]


def save(settings, version, note, effective_from=""):
    storage.daily_backup()
    with storage._connection() as db:
        _init(db)
        db.execute('BEGIN IMMEDIATE')
        actual = db.execute('SELECT COALESCE(MAX(version),0) FROM platform_configuration').fetchone()[0]
        if type(version) is not int or actual != version:
            raise ValueError('配置已被其他窗口修改，请重新载入后再保存')
        db.execute('INSERT INTO platform_configuration(version,payload,note,created_at,effective_from) VALUES(?,?,?,?,?)',
                   (actual + 1, json.dumps(settings, ensure_ascii=False), note, storage._now(), effective_from))
    return current()


class Timeline:
    """One read per calculation; old undated configurations remain the legacy baseline."""
    def __init__(self):
        with storage._connection() as db:
            _init(db)
            self.rows = [{'version':r['version'], 'effectiveFrom':r['effective_from'],
                          'settings':json.loads(r['payload'])} for r in db.execute('SELECT * FROM platform_configuration ORDER BY version')]
        self.cache = {}

    def at(self, business_date=None):
        if business_date is None:
            return self.rows[-1] if self.rows else {'version':0,'settings':{},'effectiveFrom':''}
        day = str(business_date)[:10]
        if day not in self.cache:
            eligible = [r for r in self.rows if not r['effectiveFrom'] or r['effectiveFrom'] <= day]
            self.cache[day] = max(eligible,key=lambda r:(r['effectiveFrom'],r['version'])) if eligible else {'version':0,'settings':{},'effectiveFrom':''}
        return self.cache[day]


def for_date(business_date):
    return Timeline().at(business_date)
