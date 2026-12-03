"""腾讯退费登记表的链接导出快照同步；不保存浏览器凭据。"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import uuid
from collections import defaultdict
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from text_utils import phone_key

from analytics import (excluded_rights_product, infer_business_mapping, infer_schema,
                       normalize_rights_product, parse_date, read_table)
from storage import get_dataset, init_storage, list_datasets, save_dataset

SOURCE_URL = "https://docs.qq.com/sheet/DUGZJQWhVZUpiQUxE"
PRODUCT_NAMES = {
    "龙腾出行机场随心行联合会员": "山西移动-龙腾出行机场随心行联合会员",
    "锦江荟金卡会员联合会员": "山西移动-锦江荟金卡会员联合会员",
    # 退费表里出现过漏字的写法，归到同一产品，避免多出一条产品线
    "江荟金卡会员联合会员": "山西移动-锦江荟金卡会员联合会员",
}


def month_distance(start: str, end: str) -> int:
    start_year, start_month = map(int, start.split("-"))
    end_year, end_month = map(int, end.split("-"))
    return (end_year - start_year) * 12 + end_month - start_month


def shift_month(month: str, offset: int) -> str:
    year, number = map(int, month.split("-"))
    absolute = year * 12 + number - 1 + offset
    return f"{absolute // 12:04d}-{absolute % 12 + 1:02d}"

REFUND_OPTIONAL_ALIASES = {
    "退费号码": ("退费号码", "退款号码", "退费手机号", "退费账号", "退款账号", "退费充值号码"),
}

REFUND_COLUMN_ALIASES = {
    "统计日期": ("统计日期", "受理日期", "退费登记日期", "退款登记日期", "退费时间", "退费日期", "退款时间", "退款日期"),
    "受理号码（业务号码）": ("受理号码（业务号码）", "受理号码", "业务号码", "办理号码", "手机号", "手机号码", "用户号码", "退费号码", "退款号码"),
    "办理业务名称": ("办理业务名称", "业务名称", "产品名称"),
    "充值金额": ("充值金额", "退费金额"),
    "办理时间": ("办理时间", "原办理时间"),
}


def normalize_refund_columns(records):
    """兼容腾讯文档表头改名，并在入库前统一为稳定的内部字段名。"""
    if not records:
        return []
    columns = set(records[0])
    resolved = {}
    for canonical, aliases in REFUND_COLUMN_ALIASES.items():
        source = next((name for name in aliases if name in columns), None)
        if source is None:
            raise ValueError(f"退费表缺少必要字段：{canonical}，未保存")
        resolved[canonical] = source
    optional = {}
    for canonical, aliases in REFUND_OPTIONAL_ALIASES.items():
        source = next((name for name in aliases if name in columns), None)
        if source:
            optional[canonical] = source
    normalized = []
    for row in records:
        item = dict(row)
        for canonical, source in resolved.items():
            item[canonical] = row.get(source)
            if source != canonical:
                item.pop(source, None)
        for canonical, source in optional.items():
            item[canonical] = row.get(source)
            if source != canonical:
                item.pop(source, None)
        normalized.append(item)
    return normalized




def refund_date(value):
    text = str(value or "").strip()
    parsed = parse_date(text)
    if parsed:
        return parsed
    for fmt in ("%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    return None


def refund_amount_precise(value):
    text = str(value if value is not None else "").strip()
    if text.endswith("元"):
        text = text[:-1].strip()
    if not re.fullmatch(r"\d+(?:\.\d{1,2})?", text):
        return None
    try:
        return Decimal(text).quantize(Decimal('0.01'))
    except InvalidOperation:
        return None


def refund_amount(value):
    amount = refund_amount_precise(value)
    return amount.quantize(Decimal('1'), rounding=ROUND_HALF_UP) if amount is not None else None


def booking_stamp(value):
    """办理时间归一到「YYYY-MM-DD HH:MM:SS」，用于把退费行精确归属到具体办理记录。"""
    text = str(value or "").strip()
    parsed = parse_date(text)
    if parsed is None:
        return None
    match = re.search(r"(\d{1,2}):(\d{2})(?::(\d{2}))?", text)
    if not match:
        return parsed.isoformat()
    hour, minute, second = int(match.group(1)), match.group(2), match.group(3) or "00"
    return f"{parsed.isoformat()} {hour:02d}:{minute}:{second}"


def build_refund_audit(events, bookings, booking_timestamps=None, booking_records=None, booking_dates=None):
    """All registrations, including supplements, consume one shared monthly allowance."""
    groups = {}
    booking_candidates = defaultdict(list)
    for (phone, product, month), dates in bookings.items():
        booking_candidates[(phone, product)].append({'month': month, 'dates': sorted(dates)})
    booking_timestamps = booking_timestamps or {}
    booking_records = booking_records or {}
    booking_dates = booking_dates or {}
    for index, event in enumerate(events):
        phone, product, original = event['phone'], event['product'], event['original']
        # 同一号码可能办了多个业务；退费表的业务名称有时写错/笼统。若退费行的办理时间
        # 能唯一对上某条办理记录，就以那条记录的业务名称与办理月份为准，避免把两笔
        # 不同业务的退费并到同一额度里误判多退。
        stamp = booking_stamp(event.get('rawOriginal'))
        matched = booking_timestamps.get(phone, {}).get(stamp) if phone and stamp else None
        if not matched and phone and stamp:
            # 退费表常只填到日期（时间部分 00:00:00），与办理记录的精确时间对不上；
            # 此时退回「日期级」匹配，仍要求唯一，避免把多产品误并。
            matched = booking_dates.get(phone, {}).get(stamp[:10])
        if matched and len(matched) == 1:
            product, matched_month = next(iter(matched))
            product, original = product, (parse_date(matched_month + '-01') or original)
        # 匹配只看号码 + 产品名称；办理月份优先用退费表填写的原办理时间（若可匹配），
        # 否则回退到该号码该产品最早的办理月份，避免「时间对不上」误报为未匹配。
        candidates = booking_candidates.get((phone, product), [])
        original_month = original.isoformat()[:7] if original else None
        cohort = None
        if phone and product:
            if original_month and bookings.get((phone, product, original_month)):
                cohort = original_month
            elif candidates:
                cohort = min((item['month'] for item in candidates), default=None)
        key = (phone, product, cohort) if phone and cohort else ('invalid', index)
        group = groups.setdefault(key, {'phone': phone, 'product': product, 'cohortMonth': cohort,
            'originalDates': set(), 'months': {}, 'issues': set(), 'registrationCount': 0, 'evidence': []})
        group['registrationCount'] += 1
        group['evidence'].append({
            **event.get('source', {}),
            'originalDate': event.get('rawOriginal', original.isoformat() if original else ''),
            'refundDate': event.get('rawRegistered', event['registered'].isoformat() if event['registered'] else ''),
            'refundAmount': event.get('rawAmount', str(event['amount']) if event['amount'] is not None else ''),
            'matchedBookingDates': sorted(bookings.get((phone, product, cohort), set())) if cohort else [],
            'candidateBookings': sorted(candidates, key=lambda item: item['month']),
        })

        if original:
            group['originalDates'].add(original.isoformat())
        # 只有号码 + 产品完全没有办理记录，才算真正的「未匹配」；时间对不上不再视为异常。
        if not phone or not product or not candidates:
            group['issues'].add('未匹配原办理记录')
        if event['registered'] is None:
            group['issues'].add('退费日期无法识别')
        month = event['registered'].isoformat()[:7] if event['registered'] else ''
        bucket = group['months'].setdefault(month, {'amount': Decimal(0), 'count': 0})
        bucket['count'] += 1
        if event['amount'] is None:
            group['issues'].add('退费金额待核对')
        else:
            bucket['amount'] += event['amount']
    evidence_by_row = {}
    rows, over_count, pending_count = [], 0, 0
    for group in groups.values():
        cumulative, peak_excess = Decimal(0), Decimal(0)
        months = []
        reliable_base = not (group['issues'] - {'退费金额待核对'})
        for month, bucket in sorted(group['months'].items()):
            cumulative += bucket['amount']
            age = month_distance(group['cohortMonth'], month) + 1 if group['cohortMonth'] and month else 0
            # 该办理月同一业务办了 N 次，就有 N 份 30 元/月 的额度。
            allowance_per_month = Decimal(30) * max(1, booking_records.get(
                (group['phone'], group['product'], group['cohortMonth']), 1))
            allowance = allowance_per_month * age if reliable_base and age > 0 else None
            excess = max(Decimal(0), cumulative - allowance) if allowance is not None else None
            peak_excess = max(peak_excess, excess or Decimal(0))
            months.append({'month': month, 'registrationCount': bucket['count'],
                'refundAmount': str(bucket['amount']), 'cumulativeAmount': str(cumulative),
                'allowance': str(allowance) if allowance is not None else None,
                'excessAmount': str(excess) if excess is not None else None})
        over, pending = peak_excess > 0, bool(group['issues'])
        over_count += over
        pending_count += pending
        if over or pending:
            last = months[-1]
            rows.append({'phone': group['phone'], 'product': group['product'],
                'cohortMonth': group['cohortMonth'], 'bookingDates': sorted(group['originalDates']),
                'registrationCount': group['registrationCount'], 'refundMonth': last['month'],
                'totalAmount': str(cumulative), 'allowance': last['allowance'],
                'excessAmount': last['excessAmount'], 'maxExcessAmount': str(peak_excess),
                'overRefund': over, 'issues': sorted(group['issues']), 'months': months})
            evidence_by_row[id(rows[-1])] = group['evidence']
    for row in rows:
        row['auditKey'] = hashlib.sha256(json.dumps(row, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        row['evidence'] = evidence_by_row[id(row)]
    rows.sort(key=lambda r: (-Decimal(r['maxExcessAmount']), r['product'], r['phone'] or ''))
    return {'monthlyAllowance': '30.00', 'checkedGroups': len(groups),
        'overRefundGroups': over_count, 'pendingGroups': pending_count,
        'rows': rows,
        'definition': '按产品、手机号核对：号码与办理产品名称一致即视为匹配；能被办理时间唯一对上的退费行，以该条办理记录的业务与月份为准。每笔办理当月30元、次月累计60元、第三个月累计90元，同号同业务同月办理多次则额度按条数叠加。同号补退全部累计；逐月检查历史累计是否超额，后续月份额度增长不消除历史超退提醒。仅超退及金额/日期无法识别需人工核实，不自动修改退费或结算。'}


def sync_export(path):
    path = Path(path)
    payload = path.read_bytes()
    records = normalize_refund_columns(read_table(payload, path.name))
    digest = hashlib.sha256(payload).hexdigest()
    dataset_id = "refund-" + hashlib.sha256((SOURCE_URL + digest).encode()).hexdigest()[:32]
    existing = get_dataset(dataset_id)
    if existing:
        latest = next((item for item in list_datasets(limit=None) if item.get("sourceKey") == SOURCE_URL), None)
        if latest and latest.get("sourceHash") == digest:
            return {"datasetId": latest["datasetId"], "rowCount": existing["rowCount"], "unchanged": True}
        dataset_id += "-" + uuid.uuid4().hex[:8]
    schema = infer_schema(records)
    mapping = infer_business_mapping(records, "rights_refund")
    schema.update({"businessType": "rights_refund", "sourceUrl": SOURCE_URL,
                   "sourceKey": SOURCE_URL, "sourceHash": digest, "sourceProvince": "山西",
                   "productAliases": PRODUCT_NAMES, "syncMode": "browser_export_snapshot",
                   "syncedAt": datetime.now().astimezone().isoformat(timespec="seconds")})
    if mapping:
        schema.update({"mapping": mapping, "mappingVersion": 2})
    save_dataset(dataset_id, "腾讯退费登记-山西（中恒佳）.csv", records, schema)
    return {"datasetId": dataset_id, "rowCount": len(records), "unchanged": False}


def product_aliases(schema: dict) -> dict:
    """入库时记录的别名 + 内置别名；老文件缺新别名时也能归一。"""
    return {**PRODUCT_NAMES, **((schema or {}).get('productAliases') or {})}


def build_refund_summary(datasets, display_year):
    """只用每个来源最新完整快照。关联失败/金额异常保留并计入质量提示，不伪造退费率。"""
    bookings = defaultdict(set)
    booking_records = defaultdict(int)
    booking_timestamps = defaultdict(dict)
    booking_dates = defaultdict(dict)
    booking_channels = defaultdict(set)
    booking_months = defaultdict(set)
    booking_datasets = datasets if any(d.get('schema', {}).get('businessType') == 'rights_refund' for d in datasets) else ()
    for dataset in booking_datasets:
        if dataset.get("schema", {}).get("businessType") != "rights_product":
            continue
        mapping = infer_business_mapping(dataset["records"], "rights_product")
        if not mapping:
            continue
        columns = {re.sub(r"\s", "", column): column for column in dataset["records"][0]}
        phone_column = mapping["fields"].get("phone") or columns.get("充值账号")
        channel_column = mapping["fields"].get("distributor")
        if not phone_column:
            continue
        for row in dataset["records"]:
            phone = phone_key(row.get(phone_column))
            date = parse_date(row.get(mapping["dateColumn"]))
            raw_product = row.get(mapping["fields"]["product"])
            if excluded_rights_product(raw_product):
                continue
            product = normalize_rights_product(str(raw_product or "").strip())
            if phone and date:
                booking_key = (phone, product, f'{date.year:04d}-{date.month:02d}')
                bookings[booking_key].add(date.isoformat())
                booking_records[booking_key] += 1
                stamp = booking_stamp(row.get(mapping["dateColumn"]))
                if stamp:
                    booking_timestamps[phone].setdefault(stamp, set()).add((product, f'{date.year:04d}-{date.month:02d}'))
                    booking_dates[phone].setdefault(date.isoformat(), set()).add((product, f'{date.year:04d}-{date.month:02d}'))
                booking_months[(phone, product)].add(f'{date.year:04d}-{date.month:02d}')
                channel = str(row.get(channel_column) or "").strip() if channel_column else ""
                booking_channels[booking_key].add(channel or "未填写渠道")

    booking_channel_by_key = {}
    channel_booking_keys = defaultdict(set)
    for booking_key in bookings:
        channels = booking_channels.get(booking_key) or {"未填写渠道"}
        channel = next(iter(channels)) if len(channels) == 1 else "渠道待核对"
        booking_channel_by_key[booking_key] = channel
        phone, product, cohort_month = booking_key
        channel_booking_keys[(cohort_month, product, channel)].add(phone)

    seen_sources = set()
    sources, groups, cohorts = [], {}, {}
    audit_events = []
    cohort_daily_counts = defaultdict(int)
    as_of_date = None
    quality = {"sourceRows": 0, "matchedRows": 0, "unmatchedRows": 0,
               "invalidAmountRows": 0, "invalidDateRows": 0, "repeatedPhoneRows": 0}
    for dataset in datasets:
        schema = dataset.get("schema") or {}
        if schema.get("businessType") != "rights_refund":
            continue
        mapping = infer_business_mapping(dataset.get("records") or [], "rights_refund")
        if not mapping:
            continue
        fields = mapping["fields"]
        key = schema.get("sourceKey") or dataset.get("id") or dataset["fileName"]
        if key in seen_sources:
            continue
        seen_sources.add(key)
        sources.append({"fileName": dataset["fileName"], "syncedAt": schema.get("syncedAt"),
                        "sourceUrl": schema.get("sourceUrl"), "rowCount": len(dataset["records"]),
                        "mode": "一次性快照同步"})
        phones_seen = set()
        for record_index, row in enumerate(dataset["records"], start=1):
            evidence = {
                'source': {'fileName': dataset['fileName'], 'recordNumber': record_index},
                'rawOriginal': str(row.get(fields['original_date']) or ''),
                'rawRegistered': str(row.get(fields['registered_date']) or ''),
                'rawAmount': str(row.get(fields['amount']) if row.get(fields['amount']) is not None else ''),
            }
            registered = refund_date(row.get(fields["registered_date"]))
            if not registered:
                quality["invalidDateRows"] += 1
                product = str(row.get(fields['product']) or '').strip()
                audit_events.append({**evidence, 'phone': phone_key(row.get(fields['phone'])),
                    'product': normalize_rights_product(product_aliases(schema).get(product, product)),
                    'original': refund_date(row.get(fields['original_date'])), 'registered': None,
                    'amount': refund_amount_precise(row.get(fields['amount']))})
                continue
            as_of_date = max(as_of_date, registered) if as_of_date else registered
            phone = phone_key(row.get(fields["phone"]))
            original = refund_date(row.get(fields["original_date"]))
            product = str(row.get(fields["product"]) or "").strip()
            canonical = normalize_rights_product(product_aliases(schema).get(product, product))
            amount = refund_amount(row.get(fields["amount"]))
            if registered.year == int(display_year) or (original and original.year == int(display_year)):
                audit_events.append({**evidence, 'phone': phone, 'product': canonical, 'original': original,
                    'registered': registered, 'amount': refund_amount_precise(row.get(fields['amount'])),
                    'refundPhone': phone_key(row.get('退费号码')) or phone})
            # 匹配只看号码 + 产品名称：优先用退费表原办理时间的月份（若可匹配），
            # 否则回退到该号码该产品最早的办理月份，时间对不上不视为未匹配。
            original_month = f'{original.year:04d}-{original.month:02d}' if original else None
            resolved_month = None
            if phone and canonical:
                if original_month and (phone, canonical, original_month) in bookings:
                    resolved_month = original_month
                elif booking_months.get((phone, canonical)):
                    resolved_month = min(booking_months[(phone, canonical)])
            matched = bool(phone and canonical and resolved_month)
            if original and original <= registered and resolved_month:
                cohort_key = (resolved_month, canonical)
                cohort = cohorts.setdefault(cohort_key, {
                    "cohortMonth": cohort_key[0], "product": canonical, "events": [],
                    "registrationCount": 0, "unmatchedCount": 0, "invalidAmountCount": 0,
                    "amount": Decimal(0), "asOf": registered.isoformat()})
                cohort["asOf"] = max(cohort["asOf"], registered.isoformat())
                month_age = month_distance(cohort_key[0], f'{registered.year:04d}-{registered.month:02d}')
                stage_number = month_age + 1
                if matched and 0 <= month_age <= 11:
                    booking_key = (phone, canonical, cohort_key[0])
                    cohort["events"].append({"phone": phone, "registered": registered,
                                             "original": original, "stage": stage_number, "amount": amount,
                                             "channel": booking_channel_by_key.get(
                                                 booking_key, "未填写渠道")})
                    cohort_daily_counts[(cohort_key[0], original.isoformat(), canonical)] += 1
                    cohort["registrationCount"] += 1
                    cohort["amount"] += amount or Decimal(0)
                    cohort["invalidAmountCount"] += int(amount is None)
                elif not matched and 0 <= month_age <= 11:
                    cohort["unmatchedCount"] += 1
                    cohort["events"].append({"phone": None, "registered": registered,
                                             "stage": stage_number, "amount": amount,
                                             "unmatched": True})
            if registered.year != int(display_year):
                continue
            quality["sourceRows"] += 1
            quality["matchedRows" if matched else "unmatchedRows"] += 1
            if amount is None:
                quality["invalidAmountRows"] += 1
            if phone and phone in phones_seen:
                quality["repeatedPhoneRows"] += 1
            if phone:
                phones_seen.add(phone)
            group_key = (f'{registered.year:04d}-{registered.month:02d}', schema.get("sourceProvince", "待确认"), canonical)
            group = groups.setdefault(group_key, {"month": group_key[0], "province": group_key[1],
                "product": canonical, "registrationCount": 0, "matchedCount": 0, "amount": Decimal(0),
                "invalidAmountCount": 0})
            group["registrationCount"] += 1
            group["matchedCount"] += int(matched)
            group["amount"] += amount or Decimal(0)
            group["invalidAmountCount"] += int(amount is None)
    rows = sorted(groups.values(), key=lambda row: (row["month"], row["registrationCount"]), reverse=True)
    for row in rows:
        row["amount"] = float(row["amount"])
    cohort_rows = []
    for cohort in cohorts.values():
        events = sorted(cohort.pop("events"), key=lambda item: (item["registered"], item.get("phone") or ""))
        seen_phones, stages = set(), {}
        for event in events:
            key = f"M{event['stage']}"
            stage = stages.setdefault(key, {"stage": key, "refundMonth": shift_month(cohort["cohortMonth"], event["stage"] - 1),
                "phones": set(), "registrationCount": 0, "refundAmount": Decimal(0),
                "unmatchedCount": 0, "invalidAmountCount": 0, "repeatedCount": 0})
            if event.get("unmatched"):
                stage["unmatchedCount"] += 1
                continue
            stage["registrationCount"] += 1
            stage["phones"].add(event["phone"])
            stage["refundAmount"] += event["amount"] or Decimal(0)
            stage["invalidAmountCount"] += int(event["amount"] is None)
            if event["phone"] in seen_phones:
                stage["repeatedCount"] += 1
            seen_phones.add(event["phone"])
        cumulative_count = 0
        stage_rows = {}
        for number in range(1, 13):
            key = f"M{number}"
            if key not in stages:
                continue
            stage = stages[key]
            stage["refundPhoneCount"] = len(stage.pop("phones"))
            stage["supplementRegistrationCount"] = stage["registrationCount"]-stage["refundPhoneCount"]
            cumulative_count += stage["registrationCount"]
            stage_rows[key] = {**stage, "refundCount": stage["registrationCount"],
                "cumulativeRefundCount": cumulative_count,
                "refundAmount": float(stage["refundAmount"])}
        count = cohort["registrationCount"]
        channel_events = defaultdict(list)
        for event in events:
            if not event.get("unmatched"):
                channel_events[event.get("channel") or "未填写渠道"].append(event)
        channel_names = {
            channel for (month, product, channel), keys in channel_booking_keys.items()
            if month == cohort["cohortMonth"] and product == cohort["product"] and keys
        } | set(channel_events)
        channels = []
        for channel in channel_names:
            channel_key = (cohort["cohortMonth"], cohort["product"], channel)
            base_count = len(channel_booking_keys.get(channel_key, set()))
            channel_event_rows = channel_events.get(channel, [])
            refund_total = sum(
                (event["amount"] or Decimal(0) for event in channel_event_rows),
                Decimal(0),
            )
            invalid_count = sum(
                event["amount"] is None for event in channel_event_rows
            )
            channels.append({
                "channel": channel,
                "bookingCount": base_count,
                "refundCount": len(channel_event_rows),
                "refundAmount": float(refund_total),
                "invalidAmountCount": invalid_count,
                "refundPhoneCount": len({event["phone"] for event in channel_event_rows}),
                "supplementRegistrationCount": len(channel_event_rows)-len({event["phone"] for event in channel_event_rows}),
                "repeatedCount": len(channel_event_rows) - len({event["phone"] for event in channel_event_rows}),
            })
        channels.sort(key=lambda item: (-item["refundCount"], -item["bookingCount"], item["channel"]))
        cohort_rows.append({**cohort, "refundCount": count, "refundPhoneCount":len(seen_phones),
                            "supplementRegistrationCount":count-len(seen_phones), "amount": float(cohort["amount"]),
                            "repeatedCount": cohort["registrationCount"] - len(seen_phones),
                            "stages": stage_rows, "channels": channels})
    booking_channel_rows = [
        {"cohortMonth": month, "product": product, "channel": channel,
         "bookingCount": len(keys)}
        for (month, product, channel), keys in channel_booking_keys.items()
        if month.startswith(str(display_year) + "-")
    ]
    booking_channel_rows.sort(
        key=lambda item: (item["cohortMonth"], item["product"], -item["bookingCount"], item["channel"])
    )
    cohort_daily_rows = [
        {"cohortMonth": cohort_month, "period": period, "product": product,
         "refundCount": refund_count}
        for (cohort_month, period, product), refund_count in sorted(cohort_daily_counts.items())
    ]
    return {"rows": rows, "cohortRows": cohort_rows,
            "audit": build_refund_audit(audit_events, bookings, booking_timestamps, booking_records, booking_dates),
            "cohortDailyRows": cohort_daily_rows,
            "bookingChannelRows": booking_channel_rows,
            "sources": sources, "quality": quality,
            "asOfMonth": f'{as_of_date.year:04d}-{as_of_date.month:02d}' if as_of_date else None,
            "asOfDate": as_of_date.isoformat() if as_of_date else None,
            "definition": "本表按退费登记月份汇总全部登记记录，不筛选充值结果；顶部看板按原办理月份归属已匹配退费，并按办理后 M1 至 M12 自然月追踪。退费笔数按登记明细逐条计算，同一受理号码重复登记也全部计入；登记金额逐条四舍五入取整数后汇总，不代表已到账退款。"}


def build_cohort_overview(dashboard):
    """办理量沿用主看板去重口径，退费/次月留存都除以同一原办理月基数。"""
    refunds = {(row["cohortMonth"], row["product"]): row
               for row in dashboard.get("refunds", {}).get("cohortRows", [])}
    retention = {(row["cohortMonth"], row["product"]): row
                 for row in dashboard.get("retention", {}).get("rows", [])}
    booking_channels = defaultdict(list)
    for row in dashboard.get("refunds", {}).get("bookingChannelRows", []):
        booking_channels[(row["cohortMonth"], row["product"])].append(row)
    rows = []
    for base in dashboard.get("entityMonthlyRows", []):
        count = base.get("primary") or 0
        if count <= 0 or not base["period"].startswith(str(dashboard["displayYear"]) + "-"):
            continue
        key = (base["period"], base["entity"])
        refund = refunds.get(key)
        t1 = retention.get(key, {}).get("stages", {}).get("T2")
        year, month = map(int, key[0].split("-"))
        next_month = f"{year + (month == 12):04d}-{month % 12 + 1:02d}"
        as_of_month = dashboard.get("refunds", {}).get("asOfMonth")
        first_stage_due = bool(as_of_month and key[0] <= as_of_month)
        refund_count = refund["refundCount"] if refund else (0 if first_stage_due else None)
        retained = t1["retainedCount"] if t1 else None
        issues = []
        refund_stages = []
        cumulative_count = 0
        cumulative_amount = 0.0
        for stage_number in range(1, 13):
            stage_key = f"M{stage_number}"
            target_month = shift_month(key[0], stage_number - 1)
            due = bool(as_of_month and target_month <= as_of_month)
            source_stage = (refund or {}).get("stages", {}).get(stage_key, {})
            stage_count = source_stage.get("refundCount", 0) if due else None
            stage_amount = source_stage.get("refundAmount", 0) if due else None
            cumulative_count = source_stage.get("cumulativeRefundCount", cumulative_count) if due else cumulative_count
            cumulative_amount += stage_amount or 0
            stage_issues = []
            if source_stage.get("unmatchedCount"):
                stage_issues.append(f"{source_stage['unmatchedCount']} 条未匹配")
            if source_stage.get("invalidAmountCount"):
                stage_issues.append(f"{source_stage['invalidAmountCount']} 条金额待核对")
            refund_stages.append({"stage": stage_key, "refundMonth": target_month,
                "status": "observed" if due else "not_due", "refundCount": stage_count,
                "refundPhoneCount":source_stage.get("refundPhoneCount",0) if due else None,
                "supplementRegistrationCount":source_stage.get("supplementRegistrationCount",0) if due else None,
                "refundRate": stage_count / count if due else None,
                "refundAmount": stage_amount, "cumulativeRefundCount": cumulative_count if due else None,
                "cumulativeRefundRate": cumulative_count / count if due else None,
                "cumulativeRefundAmount": cumulative_amount if due else None, "issues": stage_issues})
        if refund:
            if refund["unmatchedCount"]:
                issues.append(f"{refund['unmatchedCount']} 条退费未匹配，未计入")
            if refund["invalidAmountCount"]:
                issues.append(f"{refund['invalidAmountCount']} 条金额待核对，金额为已识别部分")
        if retained is not None and not 0 <= retained <= count:
            issues.append("留存量超出原办理量范围，留存率待核对")
        refund_channels = []
        channel_refunds_by_name = {
            channel.get("channel") or "未填写渠道": channel
            for channel in (refund or {}).get("channels", [])
        }
        channel_bases = {
            channel.get("channel") or "未填写渠道": channel.get("bookingCount") or 0
            for channel in booking_channels.get(key, [])
        }
        for channel_name in set(channel_bases) | set(channel_refunds_by_name):
            channel = channel_refunds_by_name.get(channel_name, {})
            channel_count = channel_bases.get(channel_name, channel.get("bookingCount") or 0)
            channel_refunds = channel.get("refundCount") or 0
            channel_issues = []
            if channel.get("invalidAmountCount"):
                channel_issues.append(f"{channel['invalidAmountCount']} 条金额待核对")
            if channel_name == "渠道待核对":
                channel_issues.append("同一号码存在多个办理渠道")
            refund_channels.append({
                "channel": channel_name,
                "bookingCount": channel_count,
                "refundCount": channel_refunds,
                "refundPhoneCount":channel.get("refundPhoneCount",0),
                "supplementRegistrationCount":channel.get("supplementRegistrationCount",0),
                "refundRate": channel_refunds / channel_count if channel_count else None,
                "refundAmount": channel.get("refundAmount") or 0,
                "issues": channel_issues,
            })
        refund_channels.sort(
            key=lambda item: (-item["refundCount"], -item["bookingCount"], item["channel"])
        )
        rows.append({"cohortMonth": key[0], "product": key[1], "bookingCount": count,
                     "refundCount": refund_count,
                     "refundPhoneCount":refund.get("refundPhoneCount",0) if refund else (0 if first_stage_due else None),
                     "supplementRegistrationCount":refund.get("supplementRegistrationCount",0) if refund else (0 if first_stage_due else None),
                     "refundRate": refund_count / count if refund_count is not None else None,
                     "refundAmount": refund["amount"] if refund else (0 if first_stage_due else None),
                     "refundAsOf": refund["asOf"] if refund else None,
                     "retentionMonth": next_month, "retainedCount": retained,
                     "retentionRate": retained / count if retained is not None and 0 <= retained <= count else None,
                     "refundStages": refund_stages, "refundChannels": refund_channels,
                     "issues": issues})
    rows.sort(key=lambda row: (row["cohortMonth"], row["bookingCount"]), reverse=True)
    return {"rows": rows, "definition": "按原办理月份归属并固定原办理量为分母：M1 为办理当月，M2 为办理次月，依次追踪至 M12。每个月的退费率＝该月已匹配退费登记笔数÷原办理量；退费登记逐条计算，不按号码去重。最新同步月份之前无退费显示 0，尚未发生的月份显示未到期。登记金额逐条四舍五入取整数后汇总，非到账金额。"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="同步指定腾讯退费表的完整 CSV 导出快照")
    parser.add_argument("file")
    args = parser.parse_args()
    init_storage()
    print(json.dumps(sync_export(args.file), ensure_ascii=False))
