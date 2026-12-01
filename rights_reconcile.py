"""权益三项核对（只做精确匹配，不做任何模糊匹配）。

三块核对：
1. 留存核对：表C（留存快照）↔ 上月表A（办理明细）
2. 当月退费关联：表B（退费登记）↔ 表A（办理明细）
3. 充值校验：表B（退费登记）↔ 表D（话费充值）

订单主键：有订单号优先用订单号；否则 手机号 + 产品名称 + 办理时间(精确到日)。
同键重复 → 标记「重复办理」，指标按去重计数，原始行全部保留供追溯。
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date

RETENTION_STATUS_DEFAULT = {
    '生效': '留存',
    '正常': '留存',
    '已下发': '留存',
    '留存': '留存',
    '已退订': '流失',
    '失效': '流失',
    '未下发': '流失',
    '暂停': '流失',
}

DEFAULT_CONFIG = {
    'retentionStatus': RETENTION_STATUS_DEFAULT,
    'unknownStatus': '留存',      # 状态值不在枚举里时的处理口径（可在界面改）
    'snapshotDate': None,         # 留存快照日期；None = 取表C 权益下发时间最大值（缺列时取留存月最后一天）
    'topupWindow': 'booking_refund',  # 充值时间 ∈ [办理时间, 退费时间]；可选 'any'
}


def order_key(phone: str, product: str, day: date | None, order_id: str = '') -> tuple:
    """订单主键：有订单号用订单号，否则用 手机号 + 产品名称 + 办理时间(日)。"""
    if order_id:
        return ('order', order_id)
    return ('natural', phone or '', (product or '').strip(), day.isoformat() if day else '')


def build_orders(rows: list[dict]) -> dict:
    """按订单主键去重：同键多行标记「重复办理」，指标只算一次，原始行全部保留。"""
    groups = defaultdict(list)
    for row in rows:
        key = order_key(row.get('phone', ''), row.get('product', ''), row.get('date'), row.get('orderId', ''))
        groups[key].append(row)

    orders, duplicates = [], []
    for key, items in groups.items():
        first = items[0]
        orders.append({**first, 'key': key, 'duplicateCount': len(items) - 1})
        if len(items) > 1:
            duplicates.append({
                'key': key,
                'phone': first.get('phone', ''),
                'product': first.get('product', ''),
                'date': first.get('date'),
                'distributor': first.get('distributor', ''),
                'count': len(items),
                'rows': items,
            })
    return {
        'orders': orders,
        'duplicates': duplicates,
        'rawCount': len(rows),
        'uniqueCount': len(orders),
        'duplicateRowCount': len(rows) - len(orders),
    }


def _statuses(config: dict) -> dict:
    return {**RETENTION_STATUS_DEFAULT, **(config.get('retentionStatus') or {})}


def retention_check(orders: list[dict], retention_rows: list[dict], config: dict | None = None) -> dict:
    """表C ↔ 上月表A：手机号 + 产品名称 精确匹配。

    - 命中且有状态：按状态枚举判留存/流失；无状态列视为留存（口径可配）。
    - 未命中：流失。
    - 权益下发时间只做合法性校验（不早于办理时间、不晚于快照日），不参与匹配键。
    - 分母 = 上月表A 去重订单数，分子 = 留存订单数。
    """
    config = {**(config or {})}
    statuses = _statuses(config)
    unknown_status = config.get('unknownStatus') or '留存'

    snapshot = defaultdict(list)
    dispatch_dates = []
    for row in retention_rows:
        snapshot[(row.get('phone', ''), (row.get('product') or '').strip())].append(row)
        if row.get('dispatch'):
            dispatch_dates.append(row['dispatch'])

    snapshot_date = config.get('snapshotDate')
    if isinstance(snapshot_date, str):
        snapshot_date = date.fromisoformat(snapshot_date)
    if snapshot_date is None and dispatch_dates:
        snapshot_date = max(dispatch_dates)

    retained, non_retained, lost, invalid = [], [], [], []
    unknown_status_values = defaultdict(int)
    for order in orders:
        key = (order.get('phone', ''), (order.get('product') or '').strip())
        hits = snapshot.get(key) or []
        if not hits:
            lost.append(order)
            continue
        statuses_found = [str(hit.get('status') or '').strip() for hit in hits]
        bucket = None
        known = [status for status in statuses_found if status in statuses]
        for status in known:
            unknown = statuses[status]
            bucket = '留存' if (bucket == '留存' or unknown == '留存') else unknown
        if bucket is None:
            for status in statuses_found:
                if status:
                    unknown_status_values[status] += 1
            bucket = unknown_status if unknown_status in ('留存', '流失') else '留存'
        record = {**order, 'matches': hits, 'statuses': statuses_found, 'retention': bucket}
        (retained if bucket == '留存' else non_retained).append(record)

        for hit in hits:
            dispatch = hit.get('dispatch')
            if not dispatch:
                continue
            problems = []
            booking = order.get('date')
            if booking and dispatch < booking:
                problems.append('下发时间早于办理时间')
            if snapshot_date and dispatch > snapshot_date:
                problems.append('下发时间晚于快照日')
            if problems:
                invalid.append({'phone': order.get('phone'), 'product': order.get('product'),
                                'bookingDate': booking, 'dispatch': dispatch, 'problems': problems})

    order_keys = {(order.get('phone', ''), (order.get('product') or '').strip()) for order in orders}
    orphans = [
        {'phone': phone, 'product': product, 'rows': rows,
         'distributors': sorted({str(r.get('distributor') or '') for r in rows if r.get('distributor')})}
        for (phone, product), rows in snapshot.items()
        if (phone, product) not in order_keys
    ]

    base = len(orders)
    return {
        'snapshotDate': snapshot_date,
        'snapshotDateSource': '配置指定' if config.get('snapshotDate') else (
            '表C 权益下发时间最大值' if dispatch_dates else '表C 无下发时间列，取留存月最后一天'),
        'base': base,
        'retained': len(retained),
        'nonRetained': len(non_retained),
        'lost': len(lost),
        'retentionRate': round(len(retained) / base * 100, 2) if base else None,
        'retainedRows': retained,
        'nonRetainedRows': non_retained,
        'lostRows': lost,
        'orphans': orphans,
        'invalidDispatches': invalid,
        'unknownStatus': dict(unknown_status_values),
    }


def _month_index(orders: list[dict]) -> dict:
    index = defaultdict(list)
    for order in orders:
        day = order.get('date')
        month = f'{day.year:04d}-{day.month:02d}' if day else ''
        index[(order.get('phone', ''), (order.get('product') or '').strip(), month)].append(order)
    return index


def refund_link(refunds: list[dict], orders: list[dict]) -> dict:
    """表B ↔ 表A：办理号码 + 产品名称 + 办理时间月份一致（只比年月）。

    - 命中后带回办理记录的 手机号、办理时间、分销商；退费归属维度以表A 为准。
    - 一对多：列出全部候选订单及匹配数，交人工复核，禁止自动取第一条。
    - 未命中：进「无法关联退费」清单，不丢弃、不做模糊匹配。
    """
    index = _month_index(orders)
    linked, ambiguous, unmatched = [], [], []
    for refund in refunds:
        day = refund.get('bookingDate')
        month = f'{day.year:04d}-{day.month:02d}' if day else ''
        candidates = index.get((refund.get('bookingPhone', ''), (refund.get('product') or '').strip(), month)) or []
        if not candidates:
            unmatched.append(refund)
            continue
        row = {**refund, 'candidates': candidates, 'candidateCount': len(candidates)}
        if len(candidates) == 1:
            order = candidates[0]
            row.update({'phone': order.get('phone'), 'bookingDate': order.get('date'),
                        'distributor': order.get('distributor')})
            linked.append(row)
        else:
            ambiguous.append(row)
    return {'linked': linked, 'ambiguous': ambiguous, 'unmatched': unmatched,
            'linkedCount': len(linked), 'ambiguousCount': len(ambiguous), 'unmatchedCount': len(unmatched)}


def distributor_diff(refunds: list[dict], orders: list[dict]) -> list[dict]:
    """表B 的分销商与表A 不一致时列差异清单（以表A 为准）。"""
    index = {}
    for order in orders:
        day = order.get('date')
        month = f'{day.year:04d}-{day.month:02d}' if day else ''
        index.setdefault((order.get('phone', ''), (order.get('product') or '').strip(), month), order)
    diffs = []
    for refund in refunds:
        day = refund.get('bookingDate')
        month = f'{day.year:04d}-{day.month:02d}' if day else ''
        order = index.get((refund.get('bookingPhone', ''), (refund.get('product') or '').strip(), month))
        if not order:
            continue
        left = str(refund.get('distributor') or '').strip()
        right = str(order.get('distributor') or '').strip()
        if left != right:
            diffs.append({'phone': refund.get('bookingPhone'), 'product': refund.get('product'),
                          'month': month, 'refundDistributor': left, 'bookingDistributor': right})
    return diffs


def topup_check(refunds: list[dict], topups: dict, config: dict | None = None) -> list[dict]:
    """表B ↔ 表D：办理号码、退费号码 分别匹配，两列展示。

    时间窗口：充值时间 ∈ [办理时间, 退费时间]（可配置为 'any' 不限）。
    多次命中：只要存在一条「充值成功」即 充值成功=是，同时给命中笔数、成功笔数、成功金额合计。
    """
    config = config or {}
    window = config.get('topupWindow') or 'booking_refund'
    rows = []
    for refund in refunds:
        record = {}
        for label, phone in (('办理号码', refund.get('bookingPhone')), ('退费号码', refund.get('refundPhone'))):
            hits = []
            for topup in (topups.get(phone) or []):
                when = topup.get('date')
                if window == 'booking_refund' and when is not None:
                    start, end = refund.get('bookingDate'), refund.get('refundDate')
                    if start and when < start:
                        continue
                    if end and when > end:
                        continue
                hits.append(topup)
            successes = [hit for hit in hits if hit.get('result') == '成功']
            record[label] = {
                'hitCount': len(hits),
                'successCount': len(successes),
                'successAmount': sum((hit.get('amount') or 0) for hit in successes),
                'success': bool(successes),
                'hits': hits,
            }
        record.update({'phone': refund.get('bookingPhone'), 'refundPhone': refund.get('refundPhone'),
                       'product': refund.get('product'), 'bookingDate': refund.get('bookingDate'),
                       'refundDate': refund.get('refundDate'), 'amount': refund.get('amount')})
        record['anySuccess'] = record['办理号码']['success'] or record['退费号码']['success']
        rows.append(record)
    return rows
