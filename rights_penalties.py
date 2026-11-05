"""Versioned penalties, explicitly synchronized into monthly settlement snapshots."""
import json
import uuid
from datetime import date
from decimal import Decimal
import storage


def _init(db):
    db.execute('''CREATE TABLE IF NOT EXISTS rights_penalties (
        id TEXT PRIMARY KEY, version INTEGER NOT NULL, payload TEXT NOT NULL,
        deleted INTEGER NOT NULL, updated_at TEXT NOT NULL)''')
    db.execute('''CREATE TABLE IF NOT EXISTS rights_penalty_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT, record_id TEXT NOT NULL,
        version INTEGER NOT NULL, payload TEXT NOT NULL, deleted INTEGER NOT NULL, saved_at TEXT NOT NULL)''')


def normalize(row, month=None):
    from settlement import money, text, valid_month
    if not isinstance(row, dict):
        raise ValueError('扣罚记录格式无效')
    kind = row.get('kind')
    if kind not in ('upstream', 'channel_deduct', 'channel_cost'):
        raise ValueError('请选择有效扣罚方向')
    business_month = valid_month(row.get('month'))
    if month and business_month != month:
        raise ValueError('扣罚归属月份与账本月份不一致')
    product, channel = text(row.get('product', '')), text(row.get('channel', ''))
    reason = text(row.get('reason', ''), 1000)
    if not product or not reason or (kind != 'upstream' and (not channel or channel == '其他')):
        raise ValueError('请填写产品、扣罚原因；渠道扣罚须选择实际下游渠道')
    occurred = text(row.get('date', ''))
    date.fromisoformat(occurred)
    amount = money(row.get('amount'))
    if Decimal(amount) <= 0:
        raise ValueError('扣罚金额须大于零')
    version = row.get('version', 0)
    if type(version) is not int or version < 0:
        raise ValueError('扣罚版本无效，请重新载入')
    return {'id': text(row.get('id') or uuid.uuid4().hex), 'version': version,
            'month': business_month, 'date': occurred, 'product': product,
            'channel': channel if kind != 'upstream' else '', 'kind': kind,
            'amount': amount, 'reason': reason}


def list_records(month=None):
    with storage._connection() as db:
        _init(db)
        rows = db.execute('SELECT * FROM rights_penalties ORDER BY updated_at DESC').fetchall()
    values = [{**json.loads(r['payload']), 'version': r['version'], 'deleted': bool(r['deleted']),
               'updatedAt': r['updated_at']} for r in rows]
    return [r for r in values if not month or r['month'] == month]


def save(request):
    from settlement import text
    action = request.get('action', 'save')
    if action not in ('save', 'delete', 'restore'):
        raise ValueError('操作无效')
    value = normalize(request) if action == 'save' else None
    record_id = value['id'] if value else text(request.get('id', ''))
    version = request.get('version', 0)
    if type(version) is not int or version < 0:
        raise ValueError('扣罚版本无效')
    storage.daily_backup()
    with storage._connection() as db:
        _init(db)
        db.execute('BEGIN IMMEDIATE')
        old = db.execute('SELECT * FROM rights_penalties WHERE id=?', (record_id,)).fetchone()
        if (old['version'] if old else 0) != version or (action != 'save' and not old):
            raise ValueError('扣罚记录已变化，请重新载入后操作')
        if old and old['deleted'] and action == 'save':
            raise ValueError('请先恢复已删除记录')
        if value is None:
            value = json.loads(old['payload'])
        deleted = action == 'delete'
        value['version'] = version + 1
        payload, now = json.dumps(value, ensure_ascii=False), storage._now()
        db.execute('INSERT INTO rights_penalty_history(record_id,version,payload,deleted,saved_at) VALUES(?,?,?,?,?)',
                   (record_id, version + 1, payload, deleted, now))
        db.execute('INSERT INTO rights_penalties VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET '
                   'version=excluded.version,payload=excluded.payload,deleted=excluded.deleted,updated_at=excluded.updated_at',
                   (record_id, version + 1, payload, deleted, now))
    return {'records': list_records()}


def snapshot(rows, month):
    if not isinstance(rows, list) or len(rows) > 1000:
        raise ValueError('扣罚记录最多1000条')
    values = [normalize(r, month) for r in rows]
    if len({r['id'] for r in values}) != len(values):
        raise ValueError('扣罚记录编号重复')
    return values


def paid_amounts(month):
    result = {}
    with storage._connection() as db:
        for r in db.execute('SELECT payload FROM rights_payouts'):
            payout = json.loads(r[0])
            if payout.get('confirmed'):
                for a in payout['allocations']:
                    if a['month'] == month:
                        result[a['costId']] = result.get(a['costId'], Decimal(0)) + Decimal(a['amount'])
    return result


def apply_snapshot(data, month, strict=False):
    """Rebuild derived adjustments once, never compound them on repeated loads."""
    from settlement import raw_cost_total
    from business_rules import load_rules
    values = snapshot(data.get('penalties', []), month)
    data['penalties'] = values
    data['costs'] = [c for c in data['costs'] if not c.get('penaltyRecordId')]
    for p in data['products']:
        p['penaltyDeduction'] = '0.00'
    for c in data['costs']:
        c['penaltyDeduction'] = '0.00'
    products = {p['product']: p for p in data['products']}
    prices = load_rules(month + '-01')['upstreamPrices'] if values else {}
    for r in values:
        if r['product'] not in products:
            name = r['product']
            price = prices.get(name, next((prices[k] for k in sorted(prices, key=len, reverse=True) if k in name), '0.00'))
            p = {'product': name, 'unitPrice': price, 'actualIncome': None, 'refundDeduction': '0.00',
                 'penaltyDeduction': '0.00', 'costsConfirmed': False, 'bookingCount': None, 'dueDate': ''}
            products[name] = p
            data['products'].append(p)
        if r['kind'] == 'upstream':
            p = products[r['product']]
            p['penaltyDeduction'] = str(Decimal(p['penaltyDeduction']) + Decimal(r['amount']))
        elif r['kind'] == 'channel_cost':
            data['costs'].append({'id': 'penalty-'+r['id'], 'penaltyRecordId': r['id'], 'product': r['product'],
                'channel': r['channel'], 'label': '渠道扣罚（我司承担）', 'mode': 'other', 'amount': r['amount'],
                'quantity': None, 'sourceQuantity': None, 'note': r['reason'], 'priceSegments': [], 'autoGenerated': False})
    paid = paid_amounts(month) if any(r['kind'] == 'channel_deduct' for r in values) else {}
    issues = []
    for r in values:
        if r['kind'] != 'channel_deduct':
            continue
        candidates = sorted((c for c in data['costs'] if c['product'] == r['product'] and c['channel'] == r['channel']), key=lambda c:c['id'])
        available = [(c, max(Decimal(0), raw_cost_total(c)-Decimal(c.get('penaltyDeduction', '0'))-paid.get(c['id'], Decimal(0)))) for c in candidates]
        left = Decimal(r['amount'])
        if sum((a for _, a in available), Decimal(0)) < left:
            issues.append(r['product']+' / '+r['channel']+'：渠道扣罚超过已定价且未付款的可抵扣金额，请补齐费用或先调整付款分配')
            continue
        for c, amount in available:
            applied = min(left, amount)
            c['penaltyDeduction'] = str(Decimal(c.get('penaltyDeduction', '0'))+applied)
            left -= applied
    data['penaltyIssues'] = issues
    if issues:
        for p in data['products']:
            p['costsConfirmed'] = False
    if strict and issues:
        raise ValueError('；'.join(issues))
    return data
