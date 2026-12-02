"""Read-only day-over-day highlights from the dashboard's filtered measures."""
from datetime import date, timedelta
from decimal import Decimal

from text_utils import decimal_amount


def channel_movements(points, business_type, latest):
    previous = (date.fromisoformat(latest) - timedelta(days=1)).isoformat()
    days, groups = set(), {}
    count_metric = business_type == 'rights_product'
    for point in points:
        day = point['date'].isoformat()[:10]
        if day not in (latest, previous):
            continue
        days.add(day)
        dims = point['dimensions']
        entity = dims[1] if business_type == 'manager_topup' else point['distributor']
        context = dims[0] if business_type in ('rights_product', 'manager_topup') else ''
        group = groups.setdefault((entity, context), {latest: [Decimal(0), 0], previous: [Decimal(0), 0]})
        count = point.get('count', 1)
        value = Decimal(count) if count_metric else point.get('amount')
        if value is None or (not count_metric and point.get('invalidAmountRows', 0)):
            group[day][0] = None
        elif group[day][0] is not None:
            amount = decimal_amount(value)
            group[day][0] = None if amount is None else group[day][0] + amount
        group[day][1] += count
    result = {'date': latest, 'previousDate': previous, 'unit': '笔' if count_metric else '元',
              'minimumChange': 30 if count_metric else 1000, 'minimumRate': .5, 'selectionMode': 'largest_changes', 'rows': []}
    if not {latest, previous}.issubset(days):
        return {**result, 'status': 'insufficient'}
    rows = []
    for (entity, context), values in groups.items():
        current, before = values[latest][0], values[previous][0]
        if current is None or before is None:
            continue
        delta = current - before
        rate = delta / before if before > 0 else None
        if abs(delta) < result['minimumChange'] or delta == 0:
            continue
        rows.append({'entity': entity, 'context': context, 'current': float(current), 'previous': float(before),
                     'delta': float(delta), 'rate': float(rate) if rate is not None else None,
                     'significant': rate is None or abs(rate) >= Decimal('.5'),
                     'count': values[latest][1], 'previousCount': values[previous][1]})
    rows.sort(key=lambda row: (-abs(row['delta']), row['entity'], row['context']))
    return {**result, 'status': 'ready', 'rows': rows[:3]}
