"""Separate, versioned assumptions for the rights profit worksheet."""
import json
import math
import re
import storage

FIELDS = {'price', 'reward', 'accountCost', 'penalty', 'unlockCost', 'trafficCost',
          'refundCost', 'advertisingCost', 'seatCost', 'newUsers', 'retentionRate'}
FIELDS |= {'manual_' + field for field in FIELDS | {'billable'}}


def _init(db):
    db.execute('''CREATE TABLE IF NOT EXISTS rights_profit_assumptions (
        scope TEXT PRIMARY KEY, version INTEGER NOT NULL, payload TEXT NOT NULL)''')


def assumptions(year):
    if not re.fullmatch(r'\d{4}', str(year)):
        raise ValueError('请选择年度')
    with storage._connection() as db:
        _init(db)
        row = db.execute('SELECT version,payload FROM rights_profit_assumptions WHERE scope=?', (str(year),)).fetchone()
    return {'version': row['version'], 'products': json.loads(row['payload'])} if row else {'version': 0, 'products': {}}


def save(body):
    if not isinstance(body, dict):
        raise ValueError('请求格式无效')
    year = str(body.get('year', ''))
    assumptions(year)
    products = body.get('products')
    if not isinstance(products, dict) or len(products) > 200:
        raise ValueError('产品参数无效')
    clean = {}
    for product, months in products.items():
        if not isinstance(product, str) or not product.strip() or len(product) > 240 or not isinstance(months, dict) or len(months) > 48:
            raise ValueError('产品参数无效')
        clean[product] = {}
        for month, fields in months.items():
            if not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', month) or not isinstance(fields, dict) or set(fields) - FIELDS:
                raise ValueError('月份或费用项目无效')
            clean[product][month] = {}
            for field, value in fields.items():
                if value is None or value == '':
                    continue
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0 or value > 1e12:
                    raise ValueError('参数应为非负数字')
                if field in {'retentionRate', 'manual_retentionRate'} and value > 100:
                    raise ValueError('留存率不能超过100%')
                if field in {'newUsers', 'manual_newUsers', 'manual_billable'} and value != int(value):
                    raise ValueError('用户数应为整数')
                clean[product][month][field] = value
    storage.daily_backup()
    with storage._connection() as db:
        _init(db)
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT version FROM rights_profit_assumptions WHERE scope=?', (year,)).fetchone()
        version = row['version'] if row else 0
        if type(body.get('version')) is not int or body['version'] != version:
            raise ValueError('参数已在其他窗口更新，请重新加载后保存')
        db.execute('INSERT OR REPLACE INTO rights_profit_assumptions VALUES(?,?,?)',
                   (year, version + 1, json.dumps(clean, ensure_ascii=False)))
    return assumptions(year)


def settlement_prices(cohorts):
    from business_rules import load_rules
    from rights_retention import _shift_month
    products = sorted({c['product'] for c in cohorts})
    months = sorted({_shift_month(c['cohortMonth'], age) for c in cohorts for age in range(12)})
    with storage._connection() as db:
        has_ledgers = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='rights_ledgers'").fetchone()
        snapshots = {r['month']: json.loads(r['payload']) for r in db.execute('SELECT month,payload FROM rights_ledgers')} if has_ledgers else {}
    prices = {product: {} for product in products}
    for month in months:
        defaults = load_rules(month + '-01')['upstreamPrices']
        saved = {p['product']: p.get('unitPrice') for p in snapshots.get(month, {}).get('products', [])}
        for product in products:
            value = saved.get(product)
            source = '结算中心已保存单价'
            if value is None or value == '':
                region = next((key for key in sorted(defaults, key=len, reverse=True) if key in product), None)
                value = defaults.get(product, defaults.get(region))
                source = '结算中心默认单价'
            prices[product][month] = {'price': float(value) if value is not None and value != '' else None, 'source': source}
    return prices


def downstream_costs(cohorts, base):
    import settlement
    from decimal import Decimal
    from rights_retention import _shift_month
    products = sorted({c['product'] for c in cohorts})
    months = sorted({_shift_month(c['cohortMonth'], age) for c in cohorts for age in range(12)})
    with storage._connection() as db:
        has_ledgers = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='rights_ledgers'").fetchone()
        snapshots = {r['month']: json.loads(r['payload']) for r in db.execute('SELECT month,payload FROM rights_ledgers')} if has_ledgers else {}
    result = {product: {} for product in products}
    for month in months:
        data = snapshots.get(month, {'products': [], 'costs': [], 'events': []})
        saved = month in snapshots
        settlement.generate_costs(month, data, [row for row in base if row['period'].startswith(month)])
        for product in products:
            rows = [c for c in data['costs'] if c.get('product') == product and c.get('channel') and c['channel'].strip() != '其他']
            pending = [c for c in rows if not settlement.cost_is_complete(c)]
            known_amount = float(sum((settlement.cost_total(c) for c in rows if settlement.cost_is_complete(c)), Decimal(0)))
            result[product][month] = {
                'amount': known_amount if not pending else None, 'knownAmount': known_amount,
                'pendingItems': [{'channel': c['channel'], 'label': c.get('label') or '下游费用',
                                  'quantity': c.get('quantity') if c.get('quantity') is not None else c.get('sourceQuantity'),
                                  'missingPrice': c.get('amount') is None,
                                  'missingQuantity': c.get('mode') == 'unit' and c.get('quantity') is None and c.get('sourceQuantity') is None}
                                 for c in pending],
                'source': '结算中心下游费用' if saved else '按下游结算价计算'}
    return result


def shanxi_development_costs(cohorts, base):
    from rights_retention import _shift_month
    excluded = {'杭州翔宇', '北京九星时代'}
    grouped = {}
    for row in base:
        product = row['product']
        if '山西' not in product:
            continue
        month = row['period'][:7]
        counts = grouped.setdefault((product, month), [0, 0])
        count = int(row.get('count') or 0)
        counts[0] += count
        if re.sub(r'\s+', '', row.get('distributor') or '') in excluded:
            counts[1] += count
    result = {}
    for cohort in cohorts:
        product, month = cohort['product'], cohort['cohortMonth']
        if '山西' not in product:
            continue
        months = result.setdefault(product, {})
        for age in range(12):
            months.setdefault(_shift_month(month, age), {'accountCost': 0, 'unlockCost': 0, 'eligibleCount': 0, 'excludedCount': 0})
        total, removed = grouped.get((product, month), [0, 0])
        # Incomplete channel attribution must not silently produce a zero cost.
        expected = cohort.get('baseCount')
        eligible = total - removed if expected is not None and total == expected else None
        months[month] = {'accountCost': eligible, 'unlockCost': eligible * 0.5 if eligible is not None else None,
                         'eligibleCount': eligible, 'excludedCount': removed}
    return result


def view(year):
    if year and not re.fullmatch(r'[1-9]\d{3}', str(year)):
        raise ValueError('请选择有效年度')
    from dashboards import _cached_latest_dashboard
    latest = _cached_latest_dashboard('rights_product', int(year) if year else None)
    if not latest:
        return {'year': str(year or ''), 'cohorts': [], 'version': 0, 'products': {}, 'latestMonth': ''}
    year = str(year or latest['displayYear'])
    cohorts = []
    refund_cohorts = []
    actual_refunds = {}
    settlement_base = []
    refund_as_of = None
    for item_year in latest.get('availableYears', [year]):
        if int(item_year) <= int(year):
            dashboard = latest if str(item_year) == year else _cached_latest_dashboard('rights_product', int(item_year))
            cohorts.extend((dashboard or {}).get('retention', {}).get('rows', []))
            settlement_base.extend(row for row in (dashboard or {}).get('rightsSettlementRows', []) if row['period'].startswith(str(item_year)+'-'))
            refunds = (dashboard or {}).get('refunds', {})
            refund_cohorts.extend(refunds.get('cohortRows', []))
            for row in refunds.get('rows', []):
                if not row['month'].startswith(str(item_year)+'-'):
                    continue
                amounts = actual_refunds.setdefault(row['product'], {})
                entry = amounts.setdefault(row['month'], {'amount': 0.0, 'invalidAmountCount': 0})
                entry['invalidAmountCount'] += row.get('invalidAmountCount', 0)
                entry['amount'] += row['amount']

            if refunds.get('asOfMonth'):
                refund_as_of = max(refund_as_of or '', refunds['asOfMonth'])
    for product_months in actual_refunds.values():
        for entry in product_months.values():
            # 单条金额无法识别时仍给出已识别部分的合计，异常条数由 invalidAmountCount 透出，
            # 避免整月退费成本被一条脏数据清空。
            entry['amount'] = round(entry['amount'], 2)
    return {**assumptions(year), 'year': year, 'cohorts': cohorts,
            'settlementPrices': settlement_prices(cohorts), 'downstreamCosts': downstream_costs(cohorts, settlement_base), 'shanxiDevelopmentCosts': shanxi_development_costs(cohorts, settlement_base), 'actualRefunds': actual_refunds, 'refundCohorts': refund_cohorts, 'refundAsOfMonth': refund_as_of,
            'latestMonth': latest.get('daily', {}).get('latestPeriod', '')[:7]}
