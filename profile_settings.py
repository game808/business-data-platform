"""Local appearance profile, stored independently of business rules."""
import base64
import binascii
import storage


def _table(db):
    db.execute('CREATE TABLE IF NOT EXISTS local_profile (id INTEGER PRIMARY KEY CHECK(id=1), name TEXT NOT NULL, avatar TEXT NOT NULL)')


def view():
    with storage._connection() as db:
        _table(db)
        row = db.execute('SELECT name,avatar FROM local_profile WHERE id=1').fetchone()
    return dict(row) if row else {'name': '本地用户', 'avatar': ''}


def save(value):
    name, avatar = value.get('name', ''), value.get('avatar', '')
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 50 or any(ord(c) < 32 for c in name):
        raise ValueError('显示名称须为1至50个字符')
    if not isinstance(avatar, str) or len(avatar) > 350000:
        raise ValueError('头像过大，请重新选择')
    if avatar:
        if not avatar.startswith('data:image/jpeg;base64,'):
            raise ValueError('头像格式无效，请重新选择图片')
        try:
            raw = base64.b64decode(avatar.split(',', 1)[1], validate=True)
        except (ValueError, binascii.Error):
            raise ValueError('头像内容无效')
        if not raw.startswith(b'\xff\xd8\xff') or not raw.endswith(b'\xff\xd9'):
            raise ValueError('头像内容无效')
    storage.daily_backup()
    with storage._connection() as db:
        _table(db)
        db.execute('INSERT INTO local_profile VALUES(1,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,avatar=excluded.avatar', (name.strip(), avatar))
    return {'name': name.strip(), 'avatar': avatar}
