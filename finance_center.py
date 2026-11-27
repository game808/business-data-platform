"""Read-only finance worklists built from the existing saved settlement records."""
import json
import hashlib
from decimal import Decimal
import settlement
import storage


def overview():
    with storage._connection() as db:
        ledgers = [dict(r) for r in db.execute('SELECT month,version,payload,updated_at FROM rights_ledgers ORDER BY month DESC')]
        payouts = [json.loads(r[0]) for r in db.execute('SELECT payload FROM rights_payouts')]
        vouchers = [dict(r) for r in db.execute('SELECT id,name,mime,created_at FROM rights_vouchers ORDER BY created_at DESC')]
    paid = {}
    links = {}
    for p in payouts:
        for ident in p.get('vouchers', []):
            links.setdefault(ident, set()).add(p.get('channel', '')+' · 付款')
        if p.get('confirmed'):
            for a in p.get('allocations', []):
                key = (a['month'], a['costId'])
                paid[key] = paid.get(key, Decimal(0)) + Decimal(a['amount'])
    rows = []
    total_income = Decimal(0)
    total_received = Decimal(0)
    total_cost = Decimal(0)
    total_allocated = Decimal(0)
    for row in ledgers:
        data = json.loads(row['payload'])
        income_known = all(p.get('actualIncome') is not None or (p.get('unitPrice') not in ('', None) and p.get('bookingCount') is not None) for p in data.get('products', []))
        income = sum((Decimal(p['actualIncome']) if p.get('actualIncome') is not None else Decimal(p.get('unitPrice') or '0')*(p.get('bookingCount') or 0)) - Decimal(p.get('refundDeduction') or '0') - Decimal(p.get('penaltyDeduction') or '0') for p in data.get('products', []))
        received = sum((Decimal(e['amount']) for e in data.get('events', []) if e['kind']=='payment' and e.get('confirmed')), Decimal(0))
        costs = data.get('costs', [])
        for i, cost in enumerate(costs):
            cost.setdefault('id', hashlib.sha256(f"{row['month']}|legacy|{i}".encode()).hexdigest()[:32])
        known_cost = sum((settlement.cost_total(c) for c in costs), Decimal(0))
        allocated = sum((paid.get((row['month'], c.get('id')), Decimal(0)) for c in costs), Decimal(0))
        pending = sum(not settlement.cost_is_complete(c) for c in costs)
        total_income += income
        total_received += received
        total_cost += known_cost
        total_allocated += allocated
        for e in data.get('events', []):
            for ident in e.get('vouchers', []):
                links.setdefault(ident, set()).add(row['month']+' · '+(e.get('channel') or e.get('product') or '公共')+' · '+{'invoice':'我司发票','payment':'回款','supplier_invoice':'渠道来票'}.get(e['kind'],e['kind']))
        rows.append({'month':row['month'],'version':row['version'],'updatedAt':row['updated_at'],
                     'status':data.get('workflowStatus','saved'), 'pendingCosts':pending,
                     'receivable':str(income-received) if income_known else None,'payable':str(known_cost-allocated),
                     'estimatedIncome':any(p.get('actualIncome') is None for p in data.get('products', []))})
    return {'months':rows,'vouchers':[{**v,'links':sorted(links.get(v['id'],set()))} for v in vouchers],
            'totals':{'income':str(total_income),'received':str(total_received),
                      'cost':str(total_cost),'allocated':str(total_allocated)},
            'attention':{'pendingCosts':sum(r['pendingCosts'] for r in rows),
                         'draftMonths':sum(r['status']=='draft' for r in rows),
                         'receivableMonths':sum(r['receivable'] is not None and Decimal(r['receivable'])>0 for r in rows),
                         'payableMonths':sum(Decimal(r['payable'])>0 for r in rows),
                         'unlinkedVouchers':sum(not links.get(v['id']) for v in vouchers)}}


def history(month):
    settlement.valid_month(month)
    with storage._connection() as db:
        records = db.execute('SELECT version,payload,saved_at FROM rights_ledger_history WHERE month=? ORDER BY version DESC',(month,)).fetchall()
    return {'month':month,'rows':[{'version':r['version'],'savedAt':r['saved_at'],
            'status':json.loads(r['payload']).get('workflowStatus','saved')} for r in records]}


def version(month, number):
    settlement.valid_month(month)
    try: number=int(number)
    except (TypeError,ValueError): raise ValueError('版本无效')
    with storage._connection() as db:
        row=db.execute('SELECT payload,saved_at FROM rights_ledger_history WHERE month=? AND version=?',(month,number)).fetchone()
    if row is None: raise ValueError('未找到此核算版本')
    return {'month':month,'version':number,'savedAt':row['saved_at'],'data':json.loads(row['payload'])}
