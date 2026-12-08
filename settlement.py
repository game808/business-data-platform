"""Local rights settlement ledger. Money is stored as decimal strings; vouchers in SQLite backups."""
import hashlib
import json
import re
import uuid
from datetime import date, datetime
from zoneinfo import ZoneInfo
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import storage


def init_settlement():
    with storage._connection() as db:
        db.executescript('''
        CREATE TABLE IF NOT EXISTS rights_ledgers (
            month TEXT PRIMARY KEY, version INTEGER NOT NULL, payload TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS rights_ledger_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT, month TEXT NOT NULL,
            version INTEGER NOT NULL, payload TEXT NOT NULL, saved_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS rights_vouchers (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, mime TEXT NOT NULL,
            digest TEXT NOT NULL UNIQUE, content BLOB NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS rights_payouts (
            id TEXT PRIMARY KEY, version INTEGER NOT NULL, payload TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS rights_payout_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT, payout_id TEXT NOT NULL,
            version INTEGER NOT NULL, payload TEXT NOT NULL, saved_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS rights_prices (
            id TEXT PRIMARY KEY, channel TEXT NOT NULL, product TEXT NOT NULL,
            effective TEXT NOT NULL, amount TEXT NOT NULL, note TEXT NOT NULL,
            created_at TEXT NOT NULL, UNIQUE(channel, product, effective)
        );
        CREATE TABLE IF NOT EXISTS rights_channel_companies (
            channel TEXT PRIMARY KEY, company TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS rights_deleted_prices (
            id TEXT PRIMARY KEY, payload TEXT NOT NULL, deleted_at TEXT NOT NULL
        );
        ''')


def channel_alias_map():
    """渠道别名 → 正式名称；用于把同一渠道的不同写法归并成一行。"""
    from business_rules import load_rules
    try:
        aliases = load_rules().get('channelAliases') or {}
    except ValueError:
        return {}
    return {str(alias).strip(): str(canonical).strip() for alias, canonical in aliases.items()}


def canonical_channel(channel, aliases=None):
    """把渠道名归一到正式名称；未配置别名时原样返回。"""
    name = str(channel or '').strip()
    mapping = channel_alias_map() if aliases is None else aliases
    return mapping.get(name, name)


def valid_month(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', value):
        raise ValueError('请选择有效业务月份')
    date.fromisoformat(value + '-01')
    return value


def money(value, optional=False):
    if optional and value in ('', None):
        return None
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or amount < 0 or amount > Decimal('999999999999'):
            raise ValueError('金额必须为非负数，且不超过9999亿元')
        return str(amount.quantize(Decimal('.01'), rounding=ROUND_HALF_UP))
    except (InvalidOperation, TypeError):
        raise ValueError('请填写有效金额')


def text(value, limit=300):
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError('文字内容无效或过长')
    return value.strip()


def count(value):
    if value in ('', None):
        return None
    if isinstance(value, bool) or not str(value).isdigit() or int(value) > 1000000000:
        raise ValueError('笔数须为不超过10亿的非负整数')
    return int(value)


def load_ledger(month):
    valid_month(month)
    with storage._connection() as db:
        row = db.execute('SELECT * FROM rights_ledgers WHERE month=?', (month,)).fetchone()
        months = [r[0] for r in db.execute('SELECT month FROM rights_ledgers ORDER BY month DESC')]
    data = json.loads(row['payload']) if row else {'products': [], 'costs': [], 'events': []}
    for i, cost in enumerate(data['costs']):
        cost.setdefault('id', hashlib.sha256(f'{month}|legacy|{i}'.encode()).hexdigest()[:32])
        if cost.get('channel', '').strip() == '其他':
            cost['amount'] = '0.00'
    return {'month': month, 'version': row['version'] if row else 0,
            'data': data,
            'months': months, 'updatedAt': row['updated_at'] if row else None}


def validate_event_allocations(db, month, events):
    """Validate shared documents across months without modifying historical entries."""
    old = []
    for r in db.execute('SELECT month,payload FROM rights_ledgers'):
        old.extend((r['month'], e) for e in json.loads(r['payload']).get('events', []))
    current = [(m, e) for m, e in old if m != month] + [(month, e) for e in events]
    active = [(m, e) for m, e in current if e['kind'] != 'payment' or e.get('confirmed')]
    def document_keys(event):
        keys = {(event['kind'], 'voucher', v) for v in event.get('vouchers', [])}
        if event.get('number'):
            keys.add((event['kind'], 'number', event['number']))
        return keys

    parent = list(range(len(active)))
    sizes = [1] * len(active)
    def find(index):
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    owners = {}
    event_keys = []
    for index, (_, event) in enumerate(active):
        keys = document_keys(event)
        event_keys.append(keys)
        for key in keys:
            previous = owners.setdefault(key, index)
            a, b = find(index), find(previous)
            if a != b:
                if sizes[a] < sizes[b]:
                    a, b = b, a
                parent[b] = a
                sizes[a] += sizes[b]
    grouped = {}
    for index, row in enumerate(active):
        keys, rows = grouped.setdefault(find(index), (set(), []))
        keys.update(event_keys[index])
        rows.append(row)
    old_index = {}
    for index, (_, event) in enumerate(old):
        if event['kind'] == 'payment' and not event.get('confirmed'):
            continue
        for key in document_keys(event):
            old_index.setdefault(key, set()).add(index)
    def signature(rows):
        return sorted(json.dumps([m, {k:v for k,v in e.items() if v is not None}], sort_keys=True, ensure_ascii=False) for m, e in rows)
    for keys, rows in grouped.values():
        previous_indexes = set()
        for key in keys:
            previous_indexes.update(old_index.get(key, ()))
        previous = [old[index] for index in previous_indexes]
        if keys and signature(rows) == signature(previous):
            continue
        totals = {e['documentTotal'] for _, e in rows if e.get('documentTotal') is not None}
        if len(totals) > 1:
            raise ValueError('同一发票或回单的整张凭证金额不一致，请核对全部分配记录')
        if len(rows) > 1:
            destinations = [(m, e.get('product'), e.get('channel')) for m, e in rows]
            if len(destinations) != len(set(destinations)):
                raise ValueError('同一凭证在同月同产品/渠道重复登记，请合并或编辑原记录')
            if not totals:
                raise ValueError('同一流水号或凭证被多次使用，请填写整张凭证总金额以核对跨产品、月份分配')
        if totals and sum((Decimal(e['amount']) for _, e in rows), Decimal(0)) > Decimal(next(iter(totals))):
            raise ValueError('该发票或回单的累计分配金额超过整张凭证总金额')


def save_ledger(request):
    month = valid_month(request.get('month'))
    version = request.get('version')
    data = request.get('data')
    if type(version) is not int or version < 0 or not isinstance(data, dict):
        raise ValueError('核算内容无效，请刷新后重试')
    clean = {'products': [], 'costs': [], 'events': []}
    for kind in clean:
        rows = data.get(kind, [])
        if not isinstance(rows, list) or len(rows) > 1000:
            raise ValueError('每类记录最多1000条')
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError('记录格式无效')
            product = text(row.get('product', ''))
            if kind == 'products':
                if not product or any(r['product'] == product for r in clean[kind]):
                    raise ValueError('产品名称不能为空或重复')
                due = text(row.get('dueDate', ''))
                if due:
                    date.fromisoformat(due)
                clean[kind].append({'product': product, 'unitPrice': money(row.get('unitPrice'), True),
                    'actualIncome': money(row.get('actualIncome'), True),
                    'refundDeduction': money(row.get('refundDeduction', 0)),
                    'costsConfirmed': row.get('costsConfirmed') is True, 'dueDate': due,
                    'bookingCount': count(row.get('bookingCount'))})
            elif kind == 'costs':
                if row.get('channel') == '其他':
                    row = {**row, 'amount': '0.00'}
                mode = row.get('mode')
                if mode not in ('unit', 'fixed', 'other'):
                    raise ValueError('费用类型无效')
                quantity = row.get('quantity')
                if quantity not in ('', None):
                    if isinstance(quantity, bool) or not str(quantity).isdigit():
                        raise ValueError('计费笔数须为非负整数')
                    quantity = int(quantity)
                    if quantity > 1000000000:
                        raise ValueError('计费笔数超出范围')
                else:
                    quantity = None
                label = text(row.get('label', ''))
                if not label or (mode == 'unit' and not product):
                    raise ValueError('请填写费用名称；按单计费须选择产品')
                segments = row.get('priceSegments', [])
                if not isinstance(segments, list) or len(segments) > 2000:
                    raise ValueError('分段价格明细无效')
                checked_segments = []
                for segment in segments:
                    start, _ = pricing_timestamp(segment.get('start'))
                    end, _ = pricing_timestamp(segment.get('end'))
                    n = count(segment.get('quantity'))
                    if start is None or end is None or end < start or n is None:
                        raise ValueError('分段价格时间或笔数无效')
                    checked_segments.append({'start': start.isoformat(sep=' ', timespec='seconds'),
                        'end': end.isoformat(sep=' ', timespec='seconds'),
                        'price': money(segment.get('price')), 'quantity': n})
                if checked_segments and row.get('amount') is not None and (
                        mode != 'fixed' or sum((Decimal(s['price'])*s['quantity'] for s in checked_segments), Decimal(0))
                        != Decimal(money(row['amount']))):
                    raise ValueError('分段价格合计与费用总额不一致，请重新核算')
                clean[kind].append({'id': text(row.get('id') or uuid.uuid4().hex),
                    'autoGenerated': row.get('autoGenerated') is True,
                    'product': product, 'channel': text(row.get('channel', '')),
                    'label': label, 'mode': mode, 'amount': money(row.get('amount'), True),
                    'quantity': quantity, 'sourceQuantity': count(row.get('sourceQuantity')),
                    'priceSegments': checked_segments,
                    'note': text(row.get('note', ''), 1000)})
            else:
                channel = text(row.get('channel', ''))
                supplier_invoice = row.get('kind') == 'supplier_invoice'
                if (row.get('kind') not in ('invoice', 'payment', 'supplier_invoice')
                        or (supplier_invoice and not channel)
                        or (not supplier_invoice and not product)):
                    raise ValueError('请选择开票/回款类型及关联产品')
                if supplier_invoice:
                    product = ''
                event_date = text(row.get('date', ''))
                date.fromisoformat(event_date)
                vouchers = row.get('vouchers', [])
                if not isinstance(vouchers, list) or len(vouchers) > 20:
                    raise ValueError('每笔记录最多关联20份凭证')
                with storage._connection() as db:
                    for voucher in vouchers:
                        if not isinstance(voucher, str) or not db.execute(
                            'SELECT 1 FROM rights_vouchers WHERE id=?', (voucher,)).fetchone():
                            raise ValueError('凭证不存在，请重新上传')
                clean[kind].append({'id': text(row.get('id') or uuid.uuid4().hex), 'product': product,
                    'channel': channel if supplier_invoice else '',
                    'kind': row['kind'], 'date': event_date, 'amount': money(row.get('amount')),
                    'number': text(row.get('number', '')), 'confirmed': row.get('confirmed') is True,
                    'documentTotal': money(row.get('documentTotal'), True),
                    'vouchers': list(dict.fromkeys(vouchers)), 'note': text(row.get('note', ''), 1000)})
    import rights_penalties
    clean['penalties'] = rights_penalties.snapshot(data.get('penalties', []), month)
    for target, source in zip(clean['costs'], data.get('costs', [])):
        if source.get('penaltyRecordId'):
            target['penaltyRecordId'] = text(source['penaltyRecordId'])
    rights_penalties.apply_snapshot(clean, month, strict=True)
    products = {r['product'] for r in clean['products']}
    for product in clean['products']:
        if any(not cost_is_complete(c) and c['product'] in ('', product['product']) for c in clean['costs']):
            product['costsConfirmed'] = False
    if any(r['product'] and r['product'] not in products for k in ('costs', 'events') for r in clean[k]):
        raise ValueError('费用或开票回款关联的产品不在当前结算清单中')
    from business_rules import rules_revision
    import configuration_store
    configuration_snapshot = configuration_store.for_date(month+'-01')
    net_income = sum((Decimal(p['actualIncome']) if p['actualIncome'] is not None else Decimal(p['unitPrice'] or '0') * (p.get('bookingCount') or 0)) - Decimal(p['refundDeduction']) - Decimal(p.get('penaltyDeduction') or '0') for p in clean['products'])
    expense = sum((cost_total(c) for c in clean['costs']),Decimal(0))
    income_known = all(p['actualIncome'] is not None or (p['unitPrice'] is not None and p.get('bookingCount') is not None) for p in clean['products'])
    costs_known = all(cost_is_complete(c) for c in clean['costs'])
    clean['calculationAudit'] = {'status':'confirmed' if clean['products'] and income_known and costs_known and all(p['actualIncome'] is not None and p['costsConfirmed'] for p in clean['products']) else 'provisional','configurationVersion':configuration_snapshot['version'],
        'rulesHash':rules_revision(month+'-01'), 'netIncome':str(net_income) if income_known else None,'knownCost':str(expense),
        'profit':str(net_income-expense) if income_known and costs_known else None,'basis':'保存的收入、办理量与费用数值；保存不代表按当前规则重算',
        'moneyPolicy':'Decimal；价格与凭证金额精确到分；收付款不重复计入利润'}
    action = request.get('action', 'draft')
    if action not in ('draft', 'confirm'):
        raise ValueError('核算操作无效')
    missing_prices = [p['product'] for p in clean['products'] if p['unitPrice'] is None and p['actualIncome'] is None]
    if action == 'confirm' and missing_prices:
        raise ValueError('以下产品上游结算单价待补：' + '、'.join(missing_prices) + '；可先保存草稿，补齐单价或确认收入后再确认核算')
    if action == 'confirm' and (not clean['products'] or not costs_known or not income_known or clean.get('penaltyIssues')):
        raise ValueError('请先补齐办理量、费用价格及计费笔数，并核对扣罚后再确认；可先保存草稿')
    clean['workflowStatus'] = 'confirmed' if action == 'confirm' else 'draft'
    clean['confirmedAt'] = storage._now() if action == 'confirm' else None
    storage.daily_backup()
    payload = json.dumps(clean, ensure_ascii=False)
    with storage._connection() as db:
        db.execute('BEGIN IMMEDIATE')
        old = db.execute('SELECT version FROM rights_ledgers WHERE month=?', (month,)).fetchone()
        if (old['version'] if old else 0) != version:
            raise ValueError('此月份已在其他页面更新，请刷新并重新核对后保存')
        event_ids = [e['id'] for e in clean['events']]
        if len(event_ids) != len(set(event_ids)):
            raise ValueError('开票或回款记录编号重复')
        validate_event_allocations(db, month, clean['events'])
        ids = [c['id'] for c in clean['costs']]
        if len(ids) != len(set(ids)):
            raise ValueError('费用编号重复，请重新加载月份')
        allocated = {}
        for payout_row in db.execute('SELECT payload FROM rights_payouts'):
            payout = json.loads(payout_row['payload'])
            if payout.get('confirmed'):
                for allocation in payout['allocations']:
                    if allocation['month'] == month:
                        key = allocation['costId']
                        allocated[key] = allocated.get(key, Decimal(0)) + Decimal(allocation['amount'])
        lookup = {c['id']: c for c in clean['costs']}
        old_costs = {c['id']: c for c in load_ledger(month)['data']['costs']}
        for cost_id, paid in allocated.items():
            if (cost_id not in lookup or cost_total(lookup[cost_id]) < paid
                    or lookup[cost_id]['channel'] != old_costs.get(cost_id, {}).get('channel')
                    or lookup[cost_id]['product'] != old_costs.get(cost_id, {}).get('product')):
                raise ValueError('费用已有付款核销，不能移除、变更归属或调低至已付金额以下；请先调整付款分配')
        now = storage._now()
        db.execute('INSERT INTO rights_ledger_history(month,version,payload,saved_at) VALUES(?,?,?,?)',
                   (month, version + 1, payload, now))
        db.execute('INSERT INTO rights_ledgers VALUES(?,?,?,?) ON CONFLICT(month) DO UPDATE SET '
                   'version=excluded.version,payload=excluded.payload,updated_at=excluded.updated_at',
                   (month, version + 1, payload, now))
    return load_ledger(month)


def pricing_timestamp(value):
    """Local business timestamp plus whether the source actually supplied a time."""
    if isinstance(value, datetime):
        dt, precise = value, True
    else:
        raw = str(value or '').strip()
        precise = bool(re.search(r'\d{1,2}:\d{2}', raw))
        raw = re.sub(r'年|/', '-', raw)
        raw = re.sub(r'^(\d{4})\.(\d{1,2})\.(\d{1,2})', r'\1-\2-\3', raw)
        raw = raw.replace('月', '-').replace('日', '').strip()
        raw = re.sub(r'^(\d{4})-(\d{1,2})-(\d{1,2})',
                     lambda m: f'{int(m[1]):04d}-{int(m[2]):02d}-{int(m[3]):02d}', raw)
        raw = re.sub(r'([ T])(\d{1,2}):', lambda m: m[1]+m[2].zfill(2)+':', raw)
        try:
            dt = datetime.fromisoformat(raw.replace('Z', '+00:00'))
        except ValueError:
            return None, False
    if dt.tzinfo:
        dt = dt.astimezone(ZoneInfo('Asia/Shanghai')).replace(tzinfo=None)
    return dt, precise


def list_prices():
    with storage._connection() as db:
        rows = [dict(r) for r in db.execute('SELECT * FROM rights_prices')]
    for row in rows:
        row['effective'] = pricing_timestamp(row['effective'])[0].isoformat(sep=' ', timespec='seconds')
    return sorted(rows, key=lambda r:(r['channel'], r['product'], r['effective']), reverse=True)


def deleted_prices():
    with storage._connection() as db:
        return [{**json.loads(r['payload']), 'deletedAt': r['deleted_at']} for r in db.execute(
            'SELECT * FROM rights_deleted_prices ORDER BY deleted_at DESC')]


def delete_price(request):
    storage.daily_backup()
    with storage._connection() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT * FROM rights_prices WHERE id=?', (text(request.get('id', '')),)).fetchone()
        if not row:
            raise ValueError('该调价记录已删除，请重新载入')
        if request.get('createdAt') != row['created_at']:
            raise ValueError('调价记录已变化，请重新载入')
        db.execute('INSERT INTO rights_deleted_prices VALUES(?,?,?)',
                   (row['id'], json.dumps(dict(row), ensure_ascii=False), storage._now()))
        db.execute('DELETE FROM rights_prices WHERE id=?', (row['id'],))
    return {'prices': list_prices(), 'deletedPrices': deleted_prices()}


def restore_price(request):
    storage.daily_backup()
    with storage._connection() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT * FROM rights_deleted_prices WHERE id=?', (text(request.get('id', '')),)).fetchone()
        if not row:
            raise ValueError('找不到已删除的调价记录')
        value = json.loads(row['payload'])
        if any(pricing_timestamp(r[0])[0] == pricing_timestamp(value['effective'])[0] for r in db.execute(
                'SELECT effective FROM rights_prices WHERE channel=? AND product=?', (value['channel'], value['product']))):
            raise ValueError('同一生效时间已有新价格，不能恢复旧记录')
        db.execute('INSERT INTO rights_prices VALUES(?,?,?,?,?,?,?)', tuple(value[k] for k in
            ('id', 'channel', 'product', 'effective', 'amount', 'note', 'created_at')))
        db.execute('DELETE FROM rights_deleted_prices WHERE id=?', (value['id'],))
    return {'prices': list_prices(), 'deletedPrices': deleted_prices()}


def save_channel_company(request):
    channel, company = text(request.get('channel', '')), text(request.get('company', ''))
    if not channel or channel == '其他' or not company:
        raise ValueError('请填写渠道及公司全称')
    if re.search(r'[\x00-\x1f]', company):
        raise ValueError('公司全称不能包含换行或控制字符')
    storage.daily_backup()
    with storage._connection() as db:
        db.execute('INSERT INTO rights_channel_companies VALUES(?,?) ON CONFLICT(channel) DO UPDATE SET company=excluded.company', (channel, company))
    return {'ok': True}


def _statement_draft(month, base):
    data = {'products': [], 'costs': [], 'events': []}
    generate_costs(month, data, [r for r in base if r['period'].startswith(month)])
    import rights_penalties
    data['penalties'] = [r for r in rights_penalties.list_records(month) if not r['deleted']]
    rights_penalties.apply_snapshot(data, month, strict=True)
    return data


def statement_list(base=None):
    with storage._connection() as db:
        db.execute('BEGIN')
        ledgers = db.execute('SELECT month,payload FROM rights_ledgers ORDER BY month DESC').fetchall()
        companies = dict(db.execute('SELECT channel,company FROM rights_channel_companies').fetchall())
    ledgers = [dict(row) for row in ledgers]
    saved_months = {row['month'] for row in ledgers}
    for month in sorted({r['period'][:7] for r in (base or [])} - saved_months, reverse=True):
        ledgers.append({'month': month, 'payload': json.dumps(_statement_draft(month, base)), 'automatic': True})
    months = sorted({row['month'] for row in ledgers}, reverse=True)
    rows = []
    for ledger in ledgers:
        month = ledger['month']
        groups = {}
        for cost in json.loads(ledger['payload']).get('costs', []):
            channel = cost.get('channel', '')
            if not channel or channel == '其他':
                continue
            g = groups.setdefault(channel, {'total': Decimal(0), 'pending': 0, 'items': 0})
            g['total'] += cost_total(cost)
            g['pending'] += not cost_is_complete(cost)
            g['items'] += 1
        rows.extend({'month': month, 'channel': channel, 'company': companies.get(channel, ''), 'automatic': ledger.get('automatic', False),
                     **g, 'total': str(g['total'])} for channel, g in sorted(groups.items()))
    return {'months': months, 'rows': rows}


def statement_data(month, channel, base=None):
    import calendar
    from datetime import timedelta
    valid_month(month)
    channel = text(channel)
    snapshot = load_ledger(month)
    if not snapshot['version'] and base is not None:
        snapshot['data'] = _statement_draft(month, base)
    costs = [c for c in snapshot['data']['costs'] if c.get('channel') == channel]
    if not costs or not channel or channel == '其他':
        raise ValueError('请先保存该月份渠道的结算核算' if base is None else '该月份没有该渠道的办理明细或费用，请检查上传数据和月份')
    with storage._connection() as db:
        company = db.execute('SELECT company FROM rights_channel_companies WHERE channel=?', (channel,)).fetchone()
    header = {'month': month, 'channel': channel, 'company': company[0] if company else '',
              'total': str(sum((cost_total(c) for c in costs), Decimal(0))),
              'pending': sum(not cost_is_complete(c) for c in costs)}
    if not header['company']:
        raise ValueError('请先保存该渠道的公司全称')
    if header['pending']:
        raise ValueError('该渠道还有费用待定价或计费笔数缺失，请补齐结算价和计费笔数、保存核算后刷新账单')
    end = month + '-' + str(calendar.monthrange(int(month[:4]), int(month[5:]))[1])
    details = []
    for cost in costs:
        total = raw_cost_total(cost)
        deduction = Decimal(cost.get('penaltyDeduction') or '0')
        if deduction:
            details.append({'start': month+'-01', 'end': end, 'product': cost['product']+' · 渠道扣罚',
                            'quantity': None, 'price': None, 'total': str(-deduction)})
        if cost.get('priceSegments'):
            for s in cost['priceSegments']:
                details.append({**s, 'product': cost['product'],
                    'total': str(Decimal(s['price'])*s['quantity'])})
            continue
        qty = cost.get('quantity') if cost.get('quantity') is not None else cost.get('sourceQuantity')
        if cost['mode'] == 'unit':
            details.append({'start': month+'-01', 'end': end, 'product': cost['product'] or cost['label'],
                            'quantity': qty or 0, 'price': cost['amount'], 'total': str(total)})
            continue
        parts = re.findall(r'(\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2})?)?)起 (\d+\.\d{2})元×(\d+)笔', cost.get('note', '')) if cost.get('autoGenerated') and cost.get('note', '').startswith('按生效日期分段计费：') else []
        if parts and sum((Decimal(p)*int(n) for _, p, n in parts), Decimal(0)) == total:
            for i, (effective, price, n) in enumerate(parts):
                timed = any(len(p[0]) > 10 for p in parts)
                if timed:
                    start = max(month+'-01 00:00:00', pricing_timestamp(effective)[0].isoformat(sep=' ', timespec='seconds'))
                    stop = min(end+' 23:59:59', (pricing_timestamp(parts[i+1][0])[0]-timedelta(seconds=1)).isoformat(sep=' ', timespec='seconds')) if i+1 < len(parts) else end+' 23:59:59'
                else:
                    start = max(month+'-01', effective)
                    stop = min(end, (date.fromisoformat(parts[i+1][0])-timedelta(days=1)).isoformat()) if i+1 < len(parts) else end
                details.append({'start': start, 'end': stop, 'product': cost['product'],
                                'quantity': int(n), 'price': price, 'total': str(Decimal(price)*int(n))})
        else:
            details.append({'start': month+'-01', 'end': end, 'product': (cost['product']+' · ' if cost['product'] else '')+cost['label'],
                            'quantity': None, 'price': None, 'total': str(total)})
    return {**header, 'details': details, 'end': end, 'issuer': '四川中恒佳科技有限公司'}


def upstream_statement_data(month, base=None):
    """上游应收对账单：逐产品列净应收、退费扣款、扣罚、已回款与未回款。"""
    import calendar
    valid_month(month)
    snapshot = load_ledger(month)
    if not snapshot['version'] and base is not None:
        data = {'products': [], 'costs': [], 'events': []}
        generate_costs(month, data, [r for r in base if r['period'].startswith(month)])
        import rights_penalties
        data['penalties'] = [r for r in rights_penalties.list_records(month) if not r['deleted']]
        rights_penalties.apply_snapshot(data, month, strict=True)
        products = data.get('products', [])
        events = data.get('events', [])
    else:
        products = snapshot['data'].get('products', [])
        events = snapshot['data'].get('events', [])
    if not products:
        raise ValueError('该月份没有上游产品结算数据，请先保存月度核算或上传办理数据')
    end = month + '-' + str(calendar.monthrange(int(month[:4]), int(month[5:]))[1])
    details = []
    total_net = Decimal(0)
    total_received = Decimal(0)
    for p in products:
        unit_price = p.get('unitPrice')
        booking_count = p.get('bookingCount')
        income = None
        if p.get('actualIncome') is not None:
            income = Decimal(str(p['actualIncome']))
        elif unit_price not in ('', None) and booking_count is not None:
            income = Decimal(str(unit_price)) * int(booking_count)
        deduction = Decimal(str(p.get('refundDeduction') or '0')) + Decimal(str(p.get('penaltyDeduction') or '0'))
        net = (income - deduction) if income is not None else None
        received = sum((Decimal(str(e['amount'])) for e in events
                        if e.get('kind') == 'payment' and e.get('confirmed') and e.get('product') == p['product']), Decimal(0))
        total_net += net or Decimal(0)
        total_received += received
        details.append({
            'product': p['product'],
            'quantity': booking_count,
            'price': None if unit_price in ('', None) else str(Decimal(str(unit_price))),
            'income': str(income) if income is not None else None,
            'refundDeduction': str(Decimal(str(p.get('refundDeduction') or '0'))),
            'penaltyDeduction': str(Decimal(str(p.get('penaltyDeduction') or '0'))),
            'net': str(net) if net is not None else None,
            'received': str(received),
            'outstanding': str(net - received) if net is not None else None,
        })
    return {'month': month, 'end': end, 'issuer': '四川中恒佳科技有限公司',
            'details': details, 'totalNet': str(total_net),
            'totalReceived': str(total_received),
            'totalOutstanding': str(total_net - total_received)}


def save_price(request):
    channel, product = text(request.get('channel', '')), text(request.get('product', ''))
    if not channel or channel == '其他' or not product:
        raise ValueError('请选择下游渠道和产品；其他自有收益无需定价')
    effective = text(request.get('effective', ''))
    parsed, _ = pricing_timestamp(effective)
    if parsed is None:
        raise ValueError('请选择有效生效日期和时间')
    effective = parsed.isoformat(sep=' ', timespec='seconds')
    amount, note = money(request.get('amount')), text(request.get('note', ''), 1000)
    storage.daily_backup()
    with storage._connection() as db:
        if any(pricing_timestamp(r[0])[0] == parsed for r in db.execute(
                'SELECT effective FROM rights_prices WHERE channel=? AND product=?', (channel, product))):
            raise ValueError('该渠道产品在此时刻已有价格；请新增另一生效时间，历史规则不覆盖')
        db.execute('INSERT INTO rights_prices VALUES(?,?,?,?,?,?,?)',
                   (uuid.uuid4().hex, channel, product, effective, amount, note, storage._now()))
    return {'prices': list_prices()}


def apply_prices(data, base, reprice=False):
    aliases = channel_alias_map()
    rules = {}
    for r in list_prices():
        # 结算价也按别名归一，别名与正式名下的价格共用同一套规则
        rules.setdefault((r['product'], canonical_channel(r['channel'], aliases)), []).append(r)
    for bucket in rules.values():
        bucket.sort(key=lambda r: r['effective'], reverse=True)
    base_by_owner = {}
    for row in base:
        base_by_owner.setdefault((row['product'], canonical_channel(row['distributor'], aliases)), []).append(row)
    for cost in data['costs']:
        if not cost.get('autoGenerated') or cost.get('channel') == '其他':
            continue
        if not reprice and not cost.pop('_newPriceRow', False):
            continue
        matching = rules.get((cost['product'], cost['channel']), [])
        if not matching:
            continue
        parts, missing, total_count = {}, 0, 0
        owner_rows = base_by_owner.get((cost['product'], cost['channel']), [])
        for row in owner_rows:
            n = int(row.get('count') or 0)
            if not n:
                continue
            total_count += n
            booked, precise = pricing_timestamp(row.get('timestamp') or row['period'])
            if booked is None or (not precise and any(
                    r['effective'][:10] == booked.date().isoformat() and r['effective'][11:] != '00:00:00'
                    for r in matching)):
                missing += n
                continue
            rule = next((r for r in matching if r['effective'] <= booked.isoformat(sep=' ', timespec='seconds')), None)
            if rule is None:
                missing += n
            else:
                key = (rule['effective'], rule['amount'])
                parts[key] = parts.get(key, 0) + n
        cost.update(mode='fixed', quantity=None, sourceQuantity=total_count,
                    amount=None if missing else str(sum((Decimal(a)*n for (_, a), n in parts.items()), Decimal(0))))
        import calendar
        from datetime import timedelta
        month = next((r['period'][:7] for r in owner_rows), None)
        cost['priceSegments'] = []
        if month:
            month_end = f'{month}-{calendar.monthrange(int(month[:4]), int(month[5:]))[1]} 23:59:59'
            chronological = sorted(matching, key=lambda r: r['effective'])
            for (effective, amount), n in sorted(parts.items()):
                next_rule = next((r for r in chronological if r['effective'] > effective), None)
                stop = min(month_end, (pricing_timestamp(next_rule['effective'])[0] - timedelta(seconds=1)).isoformat(sep=' ', timespec='seconds')) if next_rule else month_end
                cost['priceSegments'].append({'start': max(month+'-01 00:00:00', effective),
                    'end': stop, 'price': amount, 'quantity': n})
        detail = '；'.join(f'{d}起 {a}元×{n}笔' for (d, a), n in sorted(parts.items()))
        cost['note'] = ('按生效日期分段计费：' + detail + (f'；{missing}笔未匹配价格或缺少办理时间，待定价' if missing else ''))[:1000]
    for cost in data['costs']:
        cost.pop('_newPriceRow', None)
        alias_note = cost.pop('aliasNote', None)
        if alias_note:
            cost['note'] = ((cost.get('note') or '') + '；' + alias_note).strip('；')[:1000]
    return data


def generate_costs(month, data, base, reprice=False):
    """Merge automatic rows without overwriting saved prices or manually entered costs.

    渠道名会先按 channelAliases 归一，避免同一渠道因改名被拆成两行重复计费；
    本月已无办理数据的自动行标记 staleChannel，界面据此提示核对。
    """
    aliases = channel_alias_map()
    grouped = {}
    for row in base:
        key = (row['product'], canonical_channel(row['distributor'], aliases))
        grouped[key] = grouped.get(key, 0) + int(row.get('count') or 0)
    covered = {(c.get('product'), c.get('channel')) for c in data['costs'] if c.get('mode') != 'other'}
    for (product, channel), quantity in sorted(grouped.items()):
        if (product, channel) in covered or (product, '') in covered:
            continue
        data['costs'].append({'id': hashlib.sha256(f'{month}|{product}|{channel}'.encode()).hexdigest()[:32],
            'product': product, 'channel': channel, 'label': '推广费', 'mode': 'unit',
            'amount': '0.00' if channel.strip() == '其他' else None, 'quantity': None, 'sourceQuantity': quantity, 'autoGenerated': True, '_newPriceRow': True, 'note': ''})
    # 归一名并存的历史行：把旧行数据并入正式名称行，避免两行各算一遍
    data['costs'] = _merge_alias_costs(data['costs'], aliases)
    result = apply_prices(data, base, reprice)
    for cost in result['costs']:
        if cost.get('mode') == 'other' or not cost.get('autoGenerated'):
            continue
        key = (cost.get('product'), cost.get('channel'))
        cost['staleChannel'] = key not in grouped
    return result


def _merge_alias_costs(costs, aliases):
    """把别名的自动行并入正式名称行；正式名称行不存在时直接改名。"""
    if not aliases:
        return costs
    merged, seen = [], {}
    for cost in costs:
        channel = str(cost.get('channel') or '')
        canonical = aliases.get(channel.strip())
        if canonical is None or not cost.get('autoGenerated'):
            merged.append(cost)
            continue
        cost['channel'] = canonical
        cost['aliasNote'] = f'渠道名「{channel}」已按别名并入「{canonical}」'
        merged.append(cost)
    for cost in merged:
        key = (cost.get('product'), cost.get('channel'))
        if cost.get('autoGenerated'):
            seen.setdefault(key, []).append(cost)
    for key, items in seen.items():
        if len(items) < 2:
            continue
        keeper = items[0]
        for extra in items[1:]:
            keeper['sourceQuantity'] = (keeper.get('sourceQuantity') or 0) + (extra.get('sourceQuantity') or 0)
            keeper['priceSegments'] = (keeper.get('priceSegments') or []) + (extra.get('priceSegments') or [])
            merged.remove(extra)
    return merged


def cost_is_complete(cost):
    if cost.get('channel', '').strip() == '其他':
        return True
    return cost.get('amount') is not None and (cost.get('mode') != 'unit' or
        cost.get('quantity') is not None or cost.get('sourceQuantity') is not None)


def raw_cost_total(cost):
    if cost.get('channel', '').strip() == '其他':
        return Decimal(0)
    if cost.get('amount') is None:
        return Decimal(0)
    amount = Decimal(str(cost['amount']))
    return amount * (cost.get('quantity') if cost.get('quantity') is not None else cost.get('sourceQuantity') or 0) if cost['mode'] == 'unit' else amount


def cost_total(cost):
    total = raw_cost_total(cost) - Decimal(cost.get('penaltyDeduction') or '0')
    if total < 0:
        raise ValueError('渠道扣罚不能超过该项费用')
    return total


def payout_overview():
    with storage._connection() as db:
        months = [r[0] for r in db.execute('SELECT month FROM rights_ledgers ORDER BY month DESC')]
        payouts = [{**json.loads(r['payload']), 'version': r['version']} for r in db.execute('SELECT * FROM rights_payouts ORDER BY updated_at DESC')]
    costs = []
    for month in months:
        for c in load_ledger(month)['data']['costs']:
            if c.get('channel') and c['channel'].strip() != '其他':
                costs.append({**c, 'month': month, 'total': str(cost_total(c))})
    for c in costs:
        c['paid'] = str(sum((Decimal(a['amount']) for p in payouts if p.get('confirmed')
                            for a in p['allocations'] if a['month'] == c['month'] and a['costId'] == c['id']), Decimal(0)))
    return {'costs': costs, 'payouts': payouts}


def save_payout(request):
    payout_id = text(request.get('id') or uuid.uuid4().hex)
    version = request.get('version', 0)
    if type(version) is not int or version < 0:
        raise ValueError('付款版本无效')
    channel = text(request.get('channel', ''))
    if not channel:
        raise ValueError('请选择付款渠道')
    if channel == '其他':
        raise ValueError('其他为自有收益，无需向下游付款')
    payout_date = text(request.get('date', ''))
    date.fromisoformat(payout_date)
    amount = money(request.get('amount'))
    allocations = request.get('allocations', [])
    if not isinstance(allocations, list) or len(allocations) > 1000:
        raise ValueError('付款分配格式无效')
    clean_allocations = []
    seen = set()
    for a in allocations:
        month = valid_month(a.get('month'))
        cost_id = text(a.get('costId', ''))
        if (month, cost_id) in seen:
            raise ValueError('同一费用不能重复分配')
        seen.add((month, cost_id))
        clean_allocations.append({'month': month, 'costId': cost_id, 'amount': money(a.get('amount'))})
    total = sum((Decimal(a['amount']) for a in clean_allocations), Decimal(0))
    if total > Decimal(amount):
        raise ValueError('分配金额合计不能超过付款金额')
    advance = Decimal(amount) - total
    if advance and request.get('allowAdvance') is not True:
        raise ValueError('付款金额与分配合计不一致，请核对或明确记为预付款')
    voucher_ids = request.get('vouchers', [])
    if not isinstance(voucher_ids, list) or len(voucher_ids) > 20 or not all(isinstance(v, str) for v in voucher_ids):
        raise ValueError('凭证列表无效')
    clean = {'id': payout_id, 'channel': channel, 'date': payout_date, 'amount': amount,
        'confirmed': request.get('confirmed') is True, 'payee': text(request.get('payee', '')),
        'number': text(request.get('number', '')), 'note': text(request.get('note', ''), 1000),
        'allocations': clean_allocations, 'advance': str(advance), 'vouchers': list(dict.fromkeys(voucher_ids))}
    storage.daily_backup()
    with storage._connection() as db:
        db.execute('BEGIN IMMEDIATE')
        old = db.execute('SELECT version FROM rights_payouts WHERE id=?', (payout_id,)).fetchone()
        if (old['version'] if old else 0) != version:
            raise ValueError('付款记录已更新，请刷新后再操作')
        for voucher_id in voucher_ids:
            if not db.execute('SELECT 1 FROM rights_vouchers WHERE id=?', (voucher_id,)).fetchone():
                raise ValueError('找不到付款凭证')
        others = [json.loads(r[0]) for r in db.execute('SELECT payload FROM rights_payouts WHERE id!=?', (payout_id,))]
        if clean['confirmed'] and any(p.get('confirmed') and (
            (clean['number'] and clean['number'] == p.get('number')) or
            (set(voucher_ids) & set(p.get('vouchers', [])))) for p in others):
            raise ValueError('此银行流水号或回单已用于另一笔已确认付款，请编辑原付款进行分配，避免重复记账')
        for a in clean_allocations:
            cost = next((c for c in load_ledger(a['month'])['data']['costs'] if c['id'] == a['costId']), None)
            if not cost or cost.get('channel') != channel or not cost_is_complete(cost):
                raise ValueError('费用不存在、未填写价格或计费笔数、或不属于该渠道，请先保存费用核算')
            already = sum((Decimal(x['amount']) for p in others if p.get('confirmed') for x in p['allocations']
                           if x['month'] == a['month'] and x['costId'] == a['costId']), Decimal(0))
            if Decimal(a['amount']) + already > cost_total(cost):
                raise ValueError('分配金额超过该费用未付余额')
        payload = json.dumps(clean, ensure_ascii=False)
        now = storage._now()
        db.execute('INSERT INTO rights_payouts VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET '
                   'version=excluded.version,payload=excluded.payload,updated_at=excluded.updated_at',
                   (payout_id, version + 1, payload, now))
        db.execute('INSERT INTO rights_payout_history(payout_id,version,payload,saved_at) VALUES(?,?,?,?)',
                   (payout_id, version + 1, payload, now))
    return payout_overview()


def save_voucher(name, content):
    name = text(name, 250)
    if not name or not content or len(content) > 20 * 1024 * 1024:
        raise ValueError('凭证不能为空，每份最大20MB')
    if content.startswith(b'%PDF-'):
        mime = 'application/pdf'
    elif content.startswith(b'\x89PNG\r\n\x1a\n'):
        mime = 'image/png'
    elif content.startswith(b'\xff\xd8\xff'):
        mime = 'image/jpeg'
    else:
        raise ValueError('凭证仅支持PDF、PNG或JPEG文件')
    storage.daily_backup()
    digest = hashlib.sha256(content).hexdigest()
    with storage._connection() as db:
        db.execute('INSERT OR IGNORE INTO rights_vouchers VALUES(?,?,?,?,?,?)',
                   (uuid.uuid4().hex, name, mime, digest, content, storage._now()))
        row = db.execute('SELECT id,name,mime FROM rights_vouchers WHERE digest=?', (digest,)).fetchone()
    return dict(row)


def get_voucher(voucher_id):
    with storage._connection() as db:
        row = db.execute('SELECT * FROM rights_vouchers WHERE id=?', (voucher_id,)).fetchone()
    return dict(row) if row else None


def list_vouchers():
    with storage._connection() as db:
        return [dict(r) for r in db.execute('SELECT id,name,mime,created_at FROM rights_vouchers ORDER BY created_at DESC')]


def _preview_cost_sources():
    """预取结算预览所需的成本数据源（按年份缓存 rights_profit.view 的结果）。

    返回 dict: year -> {'refunds': {product: {month: amount}}, 'assumptions': {product: {month: fields}},
                       'development': {product: {month: {accountCost, unlockCost}}}}
    """
    import rights_profit
    with storage._connection() as db:
        ledger_months = [r['month'] for r in db.execute('SELECT month FROM rights_ledgers')]
    years = sorted({m[:4] for m in ledger_months})
    cache = {}
    for year in years:
        if not re.fullmatch(r'\d{4}', year):
            continue
        view = rights_profit.view(year)
        # 实际退费（元，不乘系数）
        refunds = {}
        for product, months in (view.get('actualRefunds') or {}).items():
            for month, entry in months.items():
                amount = entry.get('amount')
                if amount is not None:
                    refunds.setdefault(product, {})[month] = Decimal(str(amount))
        # 权益假设表（扣罚/破解/工号/坐席/流量包，manual_ 优先）
        assumptions = view.get('products', {})
        # 山西开发成本（工号=eligible×1，破解=eligible×0.5，单位与权益模型一致）
        development = view.get('shanxiDevelopmentCosts', {})
        cache[year] = {'refunds': refunds, 'assumptions': assumptions, 'development': development}
    return cache


def preview():
    """结算预览：按产品汇总所有已保存月份的总收入、总成本、总利润、利润率，含每月明细。

    收入口径与结算中心 compute() 一致：
    - 产品月净收入 = (actualIncome 或 unitPrice*bookingCount) - refundDeduction - penaltyDeduction

    成本口径 = 平台所有「实际录入/实际发生」的成本之和，按类别拆分：
    - 推广费（投流）= 结算中心 costs（label 含"推广"）的 cost_total
    - 破解费 = 结算中心 costs（label 含"破解"）的 cost_total
    - 退费 = 上传的实际退费登记金额（不乘系数）
    - 扣罚 = 权益假设表 penalty（manual_penalty 优先）
    - 工号成本 = 山西产品取发展单数×1（development.accountCost），其他取假设表 accountCost
    - 破解成本 = 山西产品取发展单数×0.5（development.unlockCost），其他取假设表 unlockCost
    - 坐席成本 = 权益假设表 seatCost；流量包成本 = 权益假设表 trafficCost
    均取实际录入值，不做预估、不乘系数。
    """
    with storage._connection() as db:
        ledgers = [dict(r) for r in db.execute(
            'SELECT month,payload FROM rights_ledgers ORDER BY month DESC')]
    months = sorted({r['month'] for r in ledgers}, reverse=True)
    cost_sources = _preview_cost_sources()
    products = {}   # product -> {income, cost, profit, breakdown..., months: [...]}
    totals = {'income': Decimal(0), 'cost': Decimal(0), 'profit': Decimal(0)}
    for row in ledgers:
        month = row['month']
        year = month[:4]
        src = cost_sources.get(year, {})
        refunds = src.get('refunds', {})
        assumptions = src.get('assumptions', {})
        development = src.get('development', {})
        data = json.loads(row['payload'])
        prod_list = data.get('products', [])
        costs = data.get('costs', [])
        for p in prod_list:
            name = p['product']
            income = None
            if p.get('actualIncome') is not None:
                income = Decimal(str(p['actualIncome']))
            elif p.get('unitPrice') not in ('', None) and p.get('bookingCount') is not None:
                income = Decimal(str(p['unitPrice'])) * int(p['bookingCount'])
            # 结算中心产品自身的退费/扣罚（收入侧扣减，仍单独列示）
            refund_deduction = Decimal(str(p.get('refundDeduction') or '0'))
            penalty_deduction = Decimal(str(p.get('penaltyDeduction') or '0'))
            deduction = refund_deduction + penalty_deduction
            net = (income - deduction) if income is not None else None

            # 成本拆分
            promo = Decimal(0); crack = Decimal(0); other_fee = Decimal(0); fee_penalty = Decimal(0)
            for c in costs:
                if c.get('product') != name:
                    continue
                total = cost_total(c)
                label = (c.get('label') or '').strip()
                if '破解' in label:
                    crack += total
                elif '推广' in label:
                    promo += total
                else:
                    other_fee += total
                fee_penalty += Decimal(str(c.get('penaltyDeduction') or '0'))
            # 权益假设表字段（manual_ 优先）
            asm = (assumptions.get(name) or {}).get(month, {})
            def asm_val(field):
                manual = asm.get('manual_' + field)
                if manual is not None:
                    return Decimal(str(manual))
                val = asm.get(field)
                return Decimal(str(val)) if val is not None else Decimal(0)
            penalty_cost = asm_val('penalty')
            seat_cost = asm_val('seatCost')
            traffic_cost = asm_val('trafficCost')
            # 工号/破解成本：山西取发展单数，其他取假设表
            dev = (development.get(name) or {}).get(month, {})
            if name and '山西' in name:
                account_cost = Decimal(str(dev.get('accountCost') or 0))
                unlock_cost = Decimal(str(dev.get('unlockCost') or 0))
            else:
                account_cost = asm_val('accountCost')
                unlock_cost = asm_val('unlockCost')
            # 实际退费（元）
            refund_cost = refunds.get(name, {}).get(month, Decimal(0))
            if refund_cost is None:
                refund_cost = Decimal(0)

            total_cost = (promo + crack + other_fee + refund_cost + penalty_cost
                          + account_cost + unlock_cost + seat_cost + traffic_cost)
            profit = (net - total_cost) if net is not None else None
            margin = None
            if profit is not None and net not in (None, 0):
                margin = profit / net

            entry = products.setdefault(name, {'product': name, 'income': Decimal(0),
                'cost': Decimal(0), 'profit': Decimal(0), 'marginIncome': Decimal(0),
                'marginProfit': Decimal(0), 'refund': Decimal(0), 'penalty': Decimal(0),
                'promotion': Decimal(0), 'crack': Decimal(0), 'otherCost': Decimal(0),
                'accountCost': Decimal(0), 'unlockCost': Decimal(0),
                'seatCost': Decimal(0), 'trafficCost': Decimal(0), 'months': []})
            entry['income'] += net or Decimal(0)
            entry['cost'] += total_cost
            entry['profit'] += profit or Decimal(0)
            entry['refund'] += refund_cost
            entry['penalty'] += penalty_cost + fee_penalty
            entry['promotion'] += promo
            entry['crack'] += crack
            entry['otherCost'] += other_fee
            entry['accountCost'] += account_cost
            entry['unlockCost'] += unlock_cost
            entry['seatCost'] += seat_cost
            entry['trafficCost'] += traffic_cost
            if net is not None:
                entry['marginIncome'] += net
            entry['marginProfit'] += profit or Decimal(0)
            entry['months'].append({
                'month': month,
                'income': str(net) if net is not None else None,
                'cost': str(total_cost),
                'refund': str(refund_cost),
                'penalty': str(penalty_cost + fee_penalty),
                'promotion': str(promo),
                'crack': str(crack),
                'otherCost': str(other_fee),
                'accountCost': str(account_cost),
                'unlockCost': str(unlock_cost),
                'seatCost': str(seat_cost),
                'trafficCost': str(traffic_cost),
                'profit': str(profit) if profit is not None else None,
                'margin': str(margin.quantize(Decimal('0.0001'))) if margin is not None else None,
            })
            totals['income'] += net or Decimal(0)
            totals['cost'] += total_cost
            totals['profit'] += profit or Decimal(0)
    rows = []
    for name, entry in products.items():
        margin = (entry['marginProfit'] / entry['marginIncome']) if entry['marginIncome'] not in (Decimal(0), None) and entry['marginIncome'] != Decimal(0) else None
        rows.append({
            'product': name,
            'income': str(entry['income']),
            'cost': str(entry['cost']),
            'profit': str(entry['profit']),
            'margin': str(margin.quantize(Decimal('0.0001'))) if margin is not None else None,
            'refund': str(entry['refund']),
            'penalty': str(entry['penalty']),
            'promotion': str(entry['promotion']),
            'crack': str(entry['crack']),
            'otherCost': str(entry['otherCost']),
            'accountCost': str(entry['accountCost']),
            'unlockCost': str(entry['unlockCost']),
            'seatCost': str(entry['seatCost']),
            'trafficCost': str(entry['trafficCost']),
            'months': sorted(entry['months'], key=lambda m: m['month'], reverse=True),
        })
    rows.sort(key=lambda r: Decimal(r['profit']), reverse=True)
    total_margin = (totals['profit'] / totals['income']) if totals['income'] else None
    return {'months': months, 'products': rows,
            'totals': {'income': str(totals['income']), 'cost': str(totals['cost']),
                       'profit': str(totals['profit']),
                       'margin': str(total_margin.quantize(Decimal('0.0001'))) if total_margin is not None else None}}
