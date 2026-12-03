"""权益产品留存/退费预测：按产品维护 12 个月目标，供利润预估做“预测 vs 实际”对比。"""
import json
import math
import storage

MONTHS = 12
SCOPE = "rights_forecast"


def _init(db):
    db.execute('''CREATE TABLE IF NOT EXISTS rights_forecast (
        scope TEXT PRIMARY KEY, version INTEGER NOT NULL, payload TEXT NOT NULL, updated_at TEXT NOT NULL)''')


def _clean_series(values, label, product):
    if values is None:
        return [None] * MONTHS
    if not isinstance(values, list) or len(values) != MONTHS:
        raise ValueError(f'{product} 的{label}需要 12 个月的值')
    clean = []
    for value in values:
        if value is None or value == '':
            clean.append(None)
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(f'{product} 的{label}应为数字')
        if value < 0 or value > 100:
            raise ValueError(f'{product} 的{label}应在 0 到 100 之间')
        clean.append(round(float(value), 2))
    return clean


def view():
    with storage._connection() as db:
        _init(db)
        row = db.execute('SELECT version,payload,updated_at FROM rights_forecast WHERE scope=?', (SCOPE,)).fetchone()
    if not row:
        return {'version': 0, 'products': {}, 'useForEstimate': False, 'updatedAt': None}
    payload = json.loads(row['payload'])
    return {'version': row['version'], 'products': payload.get('products', {}),
            'useForEstimate': bool(payload.get('useForEstimate')), 'updatedAt': row['updated_at']}


def save(body):
    if not isinstance(body, dict):
        raise ValueError('请求格式无效')
    products = body.get('products')
    if not isinstance(products, dict) or len(products) > 200:
        raise ValueError('预测配置无效')
    clean = {}
    for product, item in products.items():
        if not isinstance(product, str) or not product.strip() or len(product) > 240:
            raise ValueError('产品名称无效')
        if not isinstance(item, dict) or set(item) - {'retention', 'refund'}:
            raise ValueError(f'{product} 的预测格式无效')
        retention = _clean_series(item.get('retention'), '留存率预测', product)
        refund = _clean_series(item.get('refund'), '退费率预测', product)
        if all(value is None for value in retention) and all(value is None for value in refund):
            continue
        clean[product.strip()] = {'retention': retention, 'refund': refund}
    current = view()
    if type(body.get('version')) is not int or body['version'] != current['version']:
        raise ValueError('预测配置已在其他窗口更新，请重新载入后保存')
    storage.daily_backup()
    with storage._connection() as db:
        _init(db)
        db.execute('BEGIN IMMEDIATE')
        db.execute('DELETE FROM rights_forecast WHERE scope=?', (SCOPE,))
        payload = {'products': clean, 'useForEstimate': bool(body.get('useForEstimate'))}
        db.execute('INSERT INTO rights_forecast(scope,version,payload,updated_at) VALUES(?,?,?,?)',
                   (SCOPE, current['version'] + 1, json.dumps(payload, ensure_ascii=False), storage._now()))
    return view()
