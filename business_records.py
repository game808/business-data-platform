"""业务记录规范化与统计辅助（从 dashboards.py 拆出）。

只包含不访问存储、不做看板缓存的纯函数：记录哈希、权益留存快照读取、行类型
判定、统计行展开、去重键、省份排除等。调用方仍可通过 dashboards 的再导出使用
原有名称。
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from analytics import TOPUP_BUSINESS_TYPES, parse_date
from business_inputs import _dataset_mapping, _filename_business_type
from business_rules import matches_purchase_channel
from channel_allocation import _primary_order_id, _unique_text
from channel_filter import FILTERED_TYPES, MIXED_TOPUP_TYPE, filter_channels
from refund_sync import phone_key
from rights_retention import _month_distance, _month_key
from text_utils import phone_digits

def _records_content_hash(records: list[dict]) -> str:
    canonical = [json.dumps(row, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":")) for row in records]
    return hashlib.sha256("\n".join(sorted(canonical)).encode("utf-8")).hexdigest()

BUSINESS_TIMEZONE = ZoneInfo("Asia/Shanghai")

def _rights_row_kind(row, mapping):
    column = mapping['fields'].get('status')
    if not column:
        return 'new'
    status = str(row.get(column) or '').strip()
    if status in {'新增', '当月新增', '本月新增', '成功', '办理成功'} or re.fullmatch(r'\d{1,2}月新增', status):
        return 'new'
    if status in {'留存', '上月留存', '次月留存'} or re.fullmatch(r'\d{1,2}月留存', status):
        return 'retained'
    raise ValueError(f'权益表含无法识别的状态“{status or "空白"}”，请使用新增或留存')

def _embedded_rights_retention(dataset, mapping, strict=True):
    """Status separates new orders; retention cohorts are matched to prior new orders."""
    if not mapping['fields'].get('status'):
        return None
    rows, _ = filter_channels(dataset['records'], mapping)
    fields = mapping['fields']
    records, issues = [], []
    filename_months = re.findall(r'(?:(20\d{2})[年.\-_/ ]*)?(?<!\d)(0?[1-9]|1[0-2])月\s*留存', dataset.get('fileName', ''))
    retention_only = bool(rows) and all(_rights_row_kind(item, mapping) == 'retained' for item in rows)
    sheet_rows = defaultdict(int)
    for row in rows:
        sheet = str(row.get('__工作表__') or '')
        sheet_rows[sheet] += 1
        if _rights_row_kind(row, mapping) != 'retained':
            continue
        cohort = _month_key(row.get('原办理月份') or row.get('办理月份'))
        observed = _month_key(row.get('留存月份') or row.get('观察月份') or row.get('统计月份'))
        original_month = _month_key(row.get(mapping['dateColumn']))
        if not observed and retention_only and len(filename_months) == 1 and original_month:
            named_year, named_month = filename_months[0]
            candidate = f'{named_year or original_month[:4]}-{int(named_month):02d}'
            if not named_year and candidate < original_month:
                candidate = f'{int(original_month[:4]) + 1}-{int(named_month):02d}'
            selected_month = (dataset.get('schema') or {}).get('retentionMonth')
            # A retention-only export may retain the original order timestamp.
            # Its explicitly named observation month is separate from that timestamp.
            if not selected_month or selected_month == candidate:
                observed = candidate
                if original_month < candidate:
                    cohort = cohort or original_month
        observed = observed or original_month
        observed = observed or (dataset.get('schema') or {}).get('retentionMonth')
        issue = None
        if not observed:
            issue = '未指定留存观察月份'
        elif cohort and not 1 <= _month_distance(cohort, observed) <= 12:
            issue = '留存观察月份须在原办理月份之后的1—12个月'
        if issue:
            diagnostic = {'sheet': sheet or '未命名', 'record': sheet_rows[sheet],
                'product': str(row.get(fields['product']) or ''),
                'originalTime': str(row.get(mapping['dateColumn']) or ''),
                'cohortMonth': cohort, 'observationMonth': observed, 'reason': issue}
            issues.append(diagnostic)
            if strict:
                raise ValueError(f'{issue}；工作表：{diagnostic["sheet"]}，原办理时间：{diagnostic["originalTime"]}，观察月份：{observed or "未选择"}。请选择留存观察月份或核对该行状态')
        records.append({'办理月份': cohort, '留存月份': observed,
                        '手机号': row.get(fields.get('phone')),
                        '产品名称': row.get(fields['product']),
                        '__工作表__': row.get('__工作表__', ''),
                        '__retentionIssue__': diagnostic if issue else None})
    if not records:
        return None
    return {**dataset, 'records': records, 'rowCount': len(records),
            'schema': {'businessType': 'rights_retention',
                       'matchPriorBookings': True,
                       'retentionImportIssues': {'count': len(issues), 'samples': issues[:20]}}}

def effective_supplement(dataset):
    schema = dataset.get('schema') or {}
    return schema.get('businessType') == 'rights_product' and schema.get('rightsImportMode') == 'supplement_other'

def validate_rights_supplement(records, mapping):
    if mapping.get('businessType') != 'rights_product':
        raise ValueError('补充新增归其他仅适用于权益产品新增数据')
    for index, row in enumerate(records, 1):
        fields = mapping['fields']
        if _rights_row_kind(row, mapping) != 'new':
            raise ValueError(f'第 {index} 行不是新增，请用普通导入处理留存数据')
        raw = row.get(fields.get('phone'))
        parsed = parse_date(row.get(mapping['dateColumn']))
        product = str(row.get(fields.get('product')) or '').strip()
        if not phone_key(raw) or parsed is None or not product:
            raise ValueError(f'第 {index} 行缺少有效手机号、办理日期或产品，无法安全去重')

def _statistics_records(dataset: dict, business_type: str | None = None,
                        mapping: dict | None = None) -> tuple[list[dict], dict]:

    from business_rules import rule_selector
    select_rules = rule_selector()
    rules = select_rules()
    mapping = mapping or _dataset_mapping(dataset)
    preferred = (dataset.get("schema") or {}).get("businessType") or _filename_business_type(dataset.get("fileName", ""))
    if mapping is None and preferred in FILTERED_TYPES:
        raise ValueError("未识别到业务字段，无法按固定渠道白名单统计")
    if preferred == MIXED_TOPUP_TYPE and business_type:
        if business_type not in TOPUP_BUSINESS_TYPES:
            raise ValueError("话费总表仅支持生成小额话费或青海话费报表")
        mapping = {**mapping, "businessType": business_type}
    inputs = dataset["records"]
    if effective_supplement(dataset):
        inputs = [{**row, mapping['fields']['distributor']: '其他', '__sourceRecord__': index} for index, row in enumerate(inputs, 1)]
    records, scope = filter_channels(inputs, mapping, track_source=True)
    effective_type = mapping.get("businessType") if mapping else preferred
    retained_rows = 0
    if effective_type == 'rights_product' and mapping['fields'].get('status'):
        retained_rows = sum(_rights_row_kind(r, mapping) == 'retained' for r in records)
        records = [r for r in records if _rights_row_kind(r, mapping) == 'new']
    excluded_manager_rows = 0
    purchase_channel_excluded = 0
    missing_purchase_channel = 0
    purchase_scope = {}
    if effective_type == "qinghai_topup":
        purchase_column = mapping["fields"].get("purchase_channel")
        if not purchase_column:
            raise ValueError("未识别到进货渠道字段，无法按进货渠道配置筛选数据")
        keywords = rules['purchaseChannelKeywords']['qinghai_topup']
        qinghai_records = []
        for row in records:
            channel = str(row.get(purchase_column) or "").strip()
            row_rules = select_rules(parse_date(row.get(mapping.get('dateColumn')))) if select_rules.is_temporal else rules
            if matches_purchase_channel(channel, row_rules['purchaseChannelKeywords']['qinghai_topup']):
                qinghai_records.append(row)
            else:
                purchase_channel_excluded += 1
                if not channel:
                    missing_purchase_channel += 1
        records = qinghai_records
        purchase_scope = {
            "purchaseChannelScope": "仅统计同时包含“" + "、".join(keywords) + "”的进货渠道",
            "purchaseChannelExcludedRows": purchase_channel_excluded,
            "missingPurchaseChannelRows": missing_purchase_channel,
        }
    cutoff = _reporting_cutoff_date()
    date_column = mapping.get("dateColumn") if mapping else None
    cutoff_excluded = 0
    if date_column:
        eligible = []
        for row in records:
            parsed = parse_date(row.get(date_column))
            if parsed is not None and parsed > cutoff:
                cutoff_excluded += 1
                continue
            eligible.append(row)
        records = eligible
    return records, {
        **scope,
        "excludedRows": scope.get("excludedRows", 0) + purchase_channel_excluded,
        **purchase_scope,
        "statisticsCutoffDate": cutoff.isoformat(),
        "cutoffExcludedRows": cutoff_excluded,
        "excludedManagerRows": excluded_manager_rows,
        "retentionRowsSeparated": retained_rows,
    }

def _reporting_cutoff_date():
    """统计截止日：转发 dashboards 的实现，保持单一注入口（测试会 patch 它）。"""
    from dashboards import _reporting_cutoff_date as cutoff
    return cutoff()

def _topup_distribution(dataset: dict) -> dict:
    """分配原始行数（去重前）；共享渠道在两个业务中分别计入。"""
    mapping = _dataset_mapping(dataset)
    order_column = mapping["fields"].get("order_id") if mapping else None

    positions={id(row):i+1 for i,row in enumerate(dataset['records'])}
    def marker(row: dict) -> str:
        order_id = _primary_order_id(row.get(order_column)) if order_column else ""
        if order_id: return f"order:{order_id}"
        position=positions.get(id(row)) or row.get('__sourceRecord__')
        return f"source:{position}" if position else "row:"+json.dumps({k:v for k,v in row.items() if k!='__sourceRecord__'},ensure_ascii=False,sort_keys=True,default=str,separators=(',',':'))

    assigned = {}
    counters = {}
    for kind in ("micro_topup", "qinghai_topup"):
        records, _ = _statistics_records(dataset, kind, mapping=mapping)
        assigned[kind] = records
        counters[kind] = Counter(marker(row) for row in records)
    shared = sum((counters["micro_topup"] & counters["qinghai_topup"]).values())
    included = sum((counters["micro_topup"] | counters["qinghai_topup"]).values())
    return {kind: len(records) for kind, records in assigned.items()} | {
        "sharedRows": shared,
        "includedRows": included,
        "excludedRows": max(0, len(dataset["records"]) - included),
    }

def _business_record_key(business_type: str, row: dict) -> tuple[str, ...] | None:
    if business_type in TOPUP_BUSINESS_TYPES | {"manager_topup"}:
        order_id = _unique_text(row.get("__order_id__"))
        return (business_type, order_id) if order_id else None
    if business_type == "rights_product":
        raw_phone = _unique_text(row.get("__phone__"))
        if not raw_phone:
            return None
        phone = phone_digits(raw_phone) or raw_phone
        # 同一号码同一业务在同一月份可能办理两次（两条独立订单），月份粒度的键会把
        # 第二行当重复丢掉，导致办理量与退费额度都少算；改用办理时间（含秒）区分。
        # 不含渠道：补充导入会把渠道统一改成「其他」，带上会让同一行无法去重。
        # 只精确到秒：导出的办理时间常带 1 微秒级浮动（Excel 浮点误差），同一笔记录
        # 在两次导出里会变成 08:36:17 与 08:36:17.000001，按完整时间比对就漏去重。
        return (business_type, str(row.get("__product__") or "").strip(), phone,
                str(row.get("__date__") or "")[:19])
    return None

def _exclude_qinghai_only_distributors(datasets):
    from business_rules import rule_selector
    select_rules = rule_selector()
    eligible, other = set(), set()
    for dataset in datasets:
        mapping = _dataset_mapping(dataset)
        if not mapping:
            continue
        fields = mapping['fields']
        for row in dataset['records']:
            name = str(row.get(fields.get('distributor')) or '').strip()
            if not name:
                continue
            channel = str(row.get(fields.get('purchase_channel')) or '').strip()
            rules = select_rules(parse_date(row.get(mapping['dateColumn'])))
            if channel and matches_purchase_channel(channel, rules['purchaseChannelKeywords']['qinghai_topup']):
                eligible.add(name)
            else:
                other.add(name)
    excluded = eligible - other
    result, excluded_rows = [], 0
    for dataset in datasets:
        mapping = _dataset_mapping(dataset)
        column = mapping['fields'].get('distributor') if mapping else None
        records = [row for row in dataset['records']
                   if str(row.get(column) or '').strip() not in excluded]
        excluded_rows += len(dataset['records']) - len(records)
        if records:
            result.append({**dataset, 'records': records, 'rowCount': len(records)})
    return result, sorted(excluded), excluded_rows
