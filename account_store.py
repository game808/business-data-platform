"""Local accounts and revocable browser sessions, separate from business backups."""
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from http.cookies import CookieError, SimpleCookie

import storage

BUSINESS_SECTIONS = {
    'rights_product': '/rights',
    'qinghai_topup': '/qinghai',
    'micro_topup': '/micro',
    'manager_topup': '/manager',
}
DASHBOARD_SECTIONS = ('/', *BUSINESS_SECTIONS.values())
ROLE_SECTIONS = {
    'viewer': DASHBOARD_SECTIONS,
    'operator': (*DASHBOARD_SECTIONS, '/finance', '/upload', '/history'),
    'admin': (*DASHBOARD_SECTIONS, '/finance', '/upload', '/history', '/configuration'),
}
ROLES = ROLE_SECTIONS.keys()
SESSION_SECONDS = 12 * 60 * 60
COOKIE = 'dashboard_session'
AUTH_ATTEMPTS = threading.Lock()
_failures = []
_DUMMY_HASH = '0' * 32 + ':' + '0' * 64


def setup_path():
    return storage.DB_PATH.with_suffix(storage.DB_PATH.suffix + '.setup.key')


@contextmanager
def connect():
    path = storage.DB_PATH.with_suffix(storage.DB_PATH.suffix + '.auth.sqlite3')
    db = sqlite3.connect(path, timeout=20)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


def initialize():
    path = storage.DB_PATH.with_suffix(storage.DB_PATH.suffix + '.auth.sqlite3')
    fd = os.open(path, os.O_CREAT | os.O_WRONLY, 0o600)
    os.close(fd)
    path.chmod(0o600)
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS accounts (
            username TEXT PRIMARY KEY, password TEXT NOT NULL,
            role TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS sessions (
            token TEXT PRIMARY KEY, username TEXT NOT NULL, expires INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS sessions_username ON sessions(username);
        """)
        db.execute('BEGIN IMMEDIATE')
        if 'sections' not in {row['name'] for row in db.execute('PRAGMA table_info(accounts)')}:
            db.execute('ALTER TABLE accounts ADD COLUMN sections TEXT')
        if db.execute('SELECT 1 FROM accounts LIMIT 1').fetchone() is None:
            try:
                fd = os.open(setup_path(), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError:
                return
            with os.fdopen(fd, 'w', encoding='ascii') as key:
                key.write(secrets.token_hex(24) + '\n')


def identity(row):
    role = row['role']
    allowed = ROLE_SECTIONS[role]
    selected = json.loads(row['sections']) if row['sections'] is not None and role != 'admin' else allowed
    return {'username': row['username'], 'role': role, 'enabled': bool(row['enabled']),
            'sections': [section for section in allowed if section in selected]}


def token_from_cookie(header):
    cookie = SimpleCookie()
    try:
        cookie.load(header or '')
    except CookieError:
        return ''
    value = cookie[COOKIE].value if COOKIE in cookie else ''
    return value if re.fullmatch(r'[A-Za-z0-9_-]{43}', value) else ''


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def current(token):
    if not token:
        return None
    with connect() as db:
        row = db.execute("""
            SELECT accounts.* FROM sessions JOIN accounts USING(username)
            WHERE token=? AND expires>? AND enabled=1
        """, (token_hash(token), int(time.time()))).fetchone()
    return identity(row) if row else None


def needs_setup():
    with connect() as db:
        return db.execute('SELECT 1 FROM accounts LIMIT 1').fetchone() is None


def username_from(value):
    if not isinstance(value, str) or not re.fullmatch(r'[a-zA-Z0-9_.-]{3,32}', value.strip()):
        raise ValueError('账号须为 3–32 位字母、数字或 . _ -')
    return value.strip().lower()


def password_hash(value):
    if not isinstance(value, str) or not 12 <= len(value) <= 128 or not value.strip():
        raise ValueError('密码须为 12–128 个字符')
    salt = secrets.token_bytes(16)
    return salt.hex() + ':' + derive(value, salt)


def derive(password, salt):
    return hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, 600_000).hex()


def matches(value, encoded):
    if not isinstance(value, str) or not 1 <= len(value) <= 128:
        return False
    salt, digest = encoded.split(':')
    return hmac.compare_digest(derive(value, bytes.fromhex(salt)), digest)


def new_session(db, username):
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    db.execute('DELETE FROM sessions WHERE expires<=?', (now,))
    db.execute('INSERT INTO sessions VALUES (?,?,?)', (token_hash(token), username, now + SESSION_SECONDS))
    return token


def setup(body):
    username = username_from(body.get('username'))
    code = body.get('code')
    if not isinstance(code, str) or not re.fullmatch(r'[0-9a-f]{48}', code.strip()):
        raise ValueError('初始化码无效')
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT 1 FROM accounts LIMIT 1').fetchone():
            raise ValueError('平台已完成初始化')
        try:
            expected = setup_path().read_text(encoding='ascii').strip()
        except FileNotFoundError:
            raise ValueError('初始化码文件不存在，请重启平台') from None
        if not hmac.compare_digest(code.strip(), expected):
            raise ValueError('初始化码无效')
        db.execute('INSERT INTO accounts (username,password,role,enabled) VALUES (?,?,?,1)', (username, password_hash(body.get('password')), 'admin'))
        token = new_session(db, username)
    setup_path().unlink(missing_ok=True)
    return token


class TooManyAttempts(Exception):
    pass


def verify_password(db, username, password):
    row = db.execute('SELECT * FROM accounts WHERE username=?', (username,)).fetchone()
    valid = matches(password, row['password'] if row else _DUMMY_HASH)
    return row if valid and row and row['enabled'] else None


def authenticated_attempt(action):
    with AUTH_ATTEMPTS:
        now = time.monotonic()
        _failures[:] = [when for when in _failures if now - when < 60]
        if len(_failures) >= 10:
            raise TooManyAttempts
        try:
            return action()
        except PermissionError:
            _failures.append(now)
            raise


def login(body, previous):
    username = str(body.get('username', '')).strip().lower()[:33]

    def attempt():
        with connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if not verify_password(db, username, body.get('password')):
                raise PermissionError('账号或密码错误')
            if previous:
                db.execute('DELETE FROM sessions WHERE token=?', (token_hash(previous),))
            return new_session(db, username)
    return authenticated_attempt(attempt)


def logout(token):
    with connect() as db:
        db.execute('DELETE FROM sessions WHERE token=?', (token_hash(token),))


def list_accounts():
    with connect() as db:
        return [identity(row) for row in db.execute('SELECT * FROM accounts ORDER BY username')]


def save_account(actor, body, create):
    username = username_from(body.get('username'))
    role, enabled = body.get('role'), body.get('enabled', True)
    if not isinstance(role, str) or role not in ROLES or not isinstance(enabled, bool):
        raise ValueError('角色或账号状态无效')
    selected = body.get('sections')
    allowed = ROLE_SECTIONS[role]
    if 'sections' in body and (
        not isinstance(selected, list)
        or any(not isinstance(section, str) or section not in allowed for section in selected)
    ):
        raise ValueError('所选板块超出此角色的权限范围')
    if actor['username'] == username and (role != 'admin' or not enabled or body.get('password')):
        raise ValueError('本人的密码请在账号设置中修改，不能停用或取消自己的管理员权限')
    password = password_hash(body.get('password')) if create or body.get('password') else None
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute("SELECT 1 FROM accounts WHERE username=? AND role='admin' AND enabled=1",
                          (actor['username'],)).fetchone():
            raise PermissionError('当前账号没有账号管理权限')
        existing = db.execute('SELECT * FROM accounts WHERE username=?', (username,)).fetchone()
        sections = None
        if role != 'admin':
            if selected is None and existing and existing['role'] == role:
                sections = existing['sections']
            elif selected is not None:
                sections = json.dumps([section for section in allowed if section in selected])
        if create:
            if existing:
                raise ValueError('账号已存在')
            db.execute('INSERT INTO accounts (username,password,role,enabled,sections) VALUES (?,?,?,?,?)',
                       (username, password, role, enabled, sections))
        else:
            if not existing:
                raise ValueError('账号不存在')
            db.execute('UPDATE accounts SET password=?, role=?, enabled=?, sections=? WHERE username=?',
                       (password or existing['password'], role, enabled, sections, username))
            if password or (role, enabled, sections) != (existing['role'], existing['enabled'], existing['sections']):
                db.execute('DELETE FROM sessions WHERE username=?', (username,))


def change_password(actor, body):
    username = actor['username']

    def attempt():
        with connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if not verify_password(db, username, body.get('currentPassword')):
                raise PermissionError('当前密码错误')
            password = password_hash(body.get('password'))
            db.execute('UPDATE accounts SET password=? WHERE username=?', (password, username))
            db.execute('DELETE FROM sessions WHERE username=?', (username,))
            return new_session(db, username)
    return authenticated_attempt(attempt)
