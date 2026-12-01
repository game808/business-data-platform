"""看板构建与业务口径计算核心。

自原 app.py 拆分而来：负责业务类型识别、渠道分配、青海畅传拆分、
四类看板构建、分销商/实体周期表、增长率口径。
识别、渠道分配和留存匹配分别委托给独立模块。
HTTP 路由与服务器启动保留在 app.py，本模块不依赖 app。
"""
from __future__ import annotations

import calendar
import hashlib
import json
import threading
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import settlement
from analytics import (
    ROW_COUNT_METRIC, TOPUP_BUSINESS_TYPES, analyze, business_report,
    infer_business_mapping, infer_schema, parse_date, parse_number,
    rights_statistics_records,
)
from channel_filter import FILTERED_TYPES, MIXED_TOPUP_TYPE, WHITELIST_PATH, filter_channels, whitelist_revision, manager_qinghai_channel
from dashboard_cache import DashboardCache
from refund_sync import build_cohort_overview, build_refund_summary, phone_key
from storage import get_business_revision, get_dataset, get_dataset_revision, list_datasets, list_refund_reviews
from business_rules import load_rules, rules_revision, manager_excluded, matches_purchase_channel
from business_inputs import _filename_business_type
from business_inputs import _detect_upload_business_type
from business_inputs import _dataset_mapping
from channel_allocation import _primary_order_id
from channel_allocation import _match_phone
from channel_allocation import _match_timestamp
from channel_allocation import _match_amount
from channel_allocation import _manager_subchannel
from channel_allocation import _nearest_unique_manager_match
from channel_allocation import _split_qinghai_changchuan
from channel_allocation import _unique_text
from rights_retention import _month_key
from rights_retention import _month_distance
from rights_retention import _shift_month
from rights_retention import _build_rights_retention

from business_inputs import MAPPING_VERSION
from app_paths import source_revision
from calculation_cache import ALGORITHM_VERSION as CACHE_ALGORITHM_VERSION
DASHBOARD_CACHE = DashboardCache(namespace='dashboard-result-' + CACHE_ALGORITHM_VERSION)
MONTHLY_GROUP_CACHE = DashboardCache(limit=4)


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
















def _manager_order_index(items: list[dict] | None = None) -> dict[str, dict]:
    """按最新上传优先建立订单及安全备用索引，供青海畅传历史回溯拆分。"""
    from business_rules import rule_selector
    select_rules = rule_selector()
    rules = select_rules()
    orders, phone_time_amount, time_amount = {}, defaultdict(list), defaultdict(list)
    seen_transactions = set()
    for item in items if items is not None else list_datasets(limit=None):
        if item.get("businessType") != "manager_topup":
            continue
        dataset = get_dataset(item["datasetId"])
        if not dataset:
            continue
        mapping = _dataset_mapping(dataset)
        if not mapping or mapping["businessType"] != "manager_topup":
            continue
        order_column = mapping["fields"].get("order_id")
        for row in dataset["records"]:
            order_id = _primary_order_id(row.get(order_column)) if order_column else ""
            city = str(row.get(mapping["fields"].get("city")) or "").strip()
            manager = str(row.get(mapping["fields"].get("manager")) or "").strip()
            business_date = parse_date(row.get(mapping.get("dateColumn")))
            if not manager_qinghai_channel(city, manager) and manager_excluded(manager, business_date, select_rules(business_date)):
                continue
            channel = _manager_subchannel(city, manager, select_rules(business_date)['changchuan'])
            timestamp_column = mapping["fields"].get("transaction_time") or mapping.get("dateColumn")
            amount_column = mapping["fields"].get("face_value") or mapping["fields"].get("amount")
            timestamp = _match_timestamp(row.get(timestamp_column)) if timestamp_column else None
            amount = _match_amount(row.get(amount_column)) if amount_column else None
            phone = _match_phone(row.get(mapping["fields"].get("phone")))
            token = (phone, timestamp.isoformat() if timestamp else "", amount, channel)
            if order_id:
                orders.setdefault(order_id, {"channel": channel, "token": token})
            if timestamp is None or amount is None:
                continue
            if token in seen_transactions:
                continue
            seen_transactions.add(token)
            fallback_key = (timestamp.date().isoformat(), amount)
            candidate = (timestamp, channel, token)
            time_amount[fallback_key].append(candidate)
            if phone:
                phone_time_amount[(phone, *fallback_key)].append(candidate)
    return {"orders": orders, "phoneTimeAmount": phone_time_amount,
            "timeAmount": time_amount, "consumed": set()}




def _reporting_cutoff_date():
    """所有业务统计截至北京时间昨天；原始上传记录保持完整。"""
    return datetime.now(BUSINESS_TIMEZONE).date() - timedelta(days=1)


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


def _dataset_response(dataset_id: str, dataset: dict) -> dict:
    schema = dataset.get("schema") or infer_schema(dataset["records"])
    mapping = _dataset_mapping({**dataset, "schema": schema})
    _, channel_scope = filter_channels(dataset["records"], mapping, track_source=True)
    response = {
        "datasetId": dataset_id,
        "fileName": dataset["fileName"],
        "rowCount": dataset.get("rowCount", len(dataset["records"])),
        **schema,
        "businessType": mapping["businessType"] if mapping else None,
        "channelScope": channel_scope,
    }
    if mapping and mapping['businessType'] == 'rights_product':
        observations = _embedded_rights_retention(dataset, mapping, strict=False)
        if observations:
            response['retentionImportIssues'] = observations['schema']['retentionImportIssues']
    counts = {"newRows": 0, "retentionRows": 0, "refundRows": 0, "pendingRows": 0}
    if mapping and mapping['businessType'] == 'rights_product':
        for row in dataset['records']:
            try:
                counts['retentionRows' if _rights_row_kind(row, mapping) == 'retained' else 'newRows'] += 1
            except ValueError:
                counts['pendingRows'] += 1
    elif mapping and mapping['businessType'] == 'rights_retention':
        counts['retentionRows'] = len(dataset['records'])
    elif mapping and mapping['businessType'] == 'rights_refund':
        counts['refundRows'] = len(dataset['records'])
    else:
        counts['newRows'] = len(dataset['records'])
    response['importSummary'] = counts
    if schema.get("businessType") == MIXED_TOPUP_TYPE:
        response["distribution"] = _topup_distribution(dataset)
    return response


def _build_monthly_dataset_groups() -> list[dict]:
    """历史页按业务月份聚合每日上传文件，原始数据仍保留在 SQLite 中。"""
    groups: dict[tuple[str, str], dict] = {}
    archive_before = datetime.now(ZoneInfo("Asia/Shanghai")) - timedelta(days=90)
    for item in list_datasets(limit=None):
        dataset = get_dataset(item["datasetId"])
        if dataset is None:
            continue
        schema = dataset.get("schema") or {}
        business_type = schema.get("businessType") or item.get("businessType") or "unknown"
        mapping = _dataset_mapping(dataset)
        date_column = mapping.get("dateColumn") if mapping else None
        rows_by_month: dict[str, int] = defaultdict(int)
        if date_column:
            for row in dataset.get("records", []):
                parsed = parse_date(row.get(date_column))
                if parsed is not None:
                    rows_by_month[f'{parsed.year:04d}-{parsed.month:02d}'] += 1
        if not rows_by_month:
            fallback_month = str(item.get("createdAt") or "")[:7]
            if re.fullmatch(r"\d{4}-\d{2}", fallback_month):
                rows_by_month[fallback_month] = int(item.get("rowCount") or 0)
        created_text = str(item.get("createdAt") or "")
        try:
            created_at = datetime.fromisoformat(created_text)
            if created_at.tzinfo is None:
                created_at = created_at.replace(tzinfo=ZoneInfo("Asia/Shanghai"))
            archived = created_at < archive_before
        except ValueError:
            archived = False
        original_name = item.get("fileName") or "未命名文件"
        suffix = Path(original_name).suffix.lower().lstrip(".") or "other"
        for month, row_count in rows_by_month.items():
            key = (business_type, month)
            group = groups.setdefault(key, {
                "groupId": f"{business_type}|{month}", "businessType": business_type,
                "month": month, "rowCount": 0, "fileSize": 0, "datasetIds": [],
                "originalFileNames": [], "storageNames": [], "formats": [],
                "latestCreatedAt": "", "status": "archived" if archived else "active",
            })
            group["rowCount"] += row_count
            group["fileSize"] += int(schema.get("fileSize") or 0)
            group["datasetIds"].append(item["datasetId"])
            group["originalFileNames"].append(original_name)
            group["storageNames"].append(schema.get("storageName") or item["datasetId"])
            group["formats"].append(suffix)
            group["latestCreatedAt"] = max(group["latestCreatedAt"], created_text)
            if not archived:
                group["status"] = "active"
    result = list(groups.values())
    for group in result:
        group["formats"] = sorted(set(group["formats"]))
        group["sourceFileCount"] = len(group["datasetIds"])
    return sorted(result, key=lambda group: (group["month"], group["latestCreatedAt"]), reverse=True)


def _monthly_dataset_groups() -> list[dict]:
    """按数据版本及自然日缓存历史页月度聚合结果。"""
    def revision():
        return (get_dataset_revision(), rules_revision(), whitelist_revision(WHITELIST_PATH),
                datetime.now(BUSINESS_TIMEZONE).date().isoformat())

    return MONTHLY_GROUP_CACHE.get("monthly-dataset-groups", revision, _build_monthly_dataset_groups)




_NON_DIGITS = re.compile(r"\D")


def _business_record_key(business_type: str, row: dict) -> tuple[str, ...] | None:
    if business_type in TOPUP_BUSINESS_TYPES | {"manager_topup"}:
        order_id = _unique_text(row.get("__order_id__"))
        return (business_type, order_id) if order_id else None
    if business_type == "rights_product":
        raw_phone = _unique_text(row.get("__phone__"))
        if not raw_phone:
            return None
        digits = _NON_DIGITS.sub("", raw_phone)
        phone = digits[2:] if len(digits) == 13 and digits.startswith("86") else digits or raw_phone
        # 同一号码同一业务在同一月份可能办理两次（两条独立订单），月份粒度的键会把
        # 第二行当重复丢掉，导致办理量与退费额度都少算；改用办理时间（含秒）区分。
        # 不含渠道：补充导入会把渠道统一改成「其他」，带上会让同一行无法去重。
        # 只精确到秒：导出的办理时间常带 1 微秒级浮动（Excel 浮点误差），同一笔记录
        # 在两次导出里会变成 08:36:17 与 08:36:17.000001，按完整时间比对就漏去重。
        return (business_type, str(row.get("__product__") or "").strip(), phone,
                str(row.get("__date__") or "")[:19])
    return None


def _standard_dates(dataset,mapping):
    """Upload-time date/timestamp normalization reused by every business view."""
    def build():
        result=[]
        for row in dataset['records']:
            value=row.get(mapping['dateColumn']);parsed=parse_date(value)
            if parsed is None:
                result.append(None);continue
            booked,precise=settlement.pricing_timestamp(value)
            result.append(booked.isoformat(sep=' ') if booked and precise else parsed.isoformat())
        return result
    if not dataset.get('sourceHash'): return build()
    from calculation_cache import get_or_build
    return get_or_build('standard-dates',[dataset['id'],dataset['sourceHash'],mapping['dateColumn']],build)


def _canonical_dataset(dataset, mapping):
    def build():
        rows_by_year, fields = defaultdict(list), set()
        original = get_dataset(dataset['id']) if dataset.get('createdAt') and dataset.get('id') else None
        source_positions = dataset.get('sourcePositions') or {id(row):i+1 for i,row in enumerate((original or dataset)['records'])}
        dates=_standard_dates(original or dataset,mapping)
        for index, row in enumerate(dataset['records']):
            source_position=(source_positions.get(id(row)) or row.get('__sourceRecord__') or index+1) if original else index+1
            normalized_date=dates[source_position-1] if 0 < source_position <= len(dates) else None
            if normalized_date is None: continue
            parsed_year=int(normalized_date[:4])
            normalized = {'__date__':normalized_date}
            for key, column in mapping['fields'].items():
                if column:
                    normalized[f'__{key}__'] = '其他' if key == 'distributor' and effective_supplement(dataset) else row.get(column)
                    fields.add(key)
            normalized['__source__'] = {'datasetId':dataset.get('id',''), 'fileName':dataset.get('fileName',''), 'sourceHash':dataset.get('sourceHash',''), 'record':source_position}
            rows_by_year[parsed_year].append(normalized)
        canonical = [json.dumps({k:v for k,v in row.items() if k != '__source__'},ensure_ascii=False,sort_keys=True,default=str,separators=(',',':')) for rows in rows_by_year.values() for row in rows]
        return {'years':dict(rows_by_year),'fields':sorted(fields),
                'fingerprint':hashlib.sha256('\n'.join(sorted(canonical)).encode()).hexdigest()}
    return build()


def preprocess_upload(dataset):
    """Persist disposable normalized facts after upload; raw workbook data stays intact."""
    mapping = _dataset_mapping(dataset)
    if not mapping: return {'status':'not-applicable'}
    _standard_dates(dataset,mapping)
    return {'status':'ready','records':len(dataset['records'])}


def _combine_business_datasets(datasets: list[dict], business_type: str, target_year: int | None = None) -> tuple[dict, dict] | None:
    """累计同类增量文件，并叠加可单独追溯的手动录入记录。"""
    rows_by_year: dict[int, list[dict]] = defaultdict(list)
    sources_by_year: dict[int, list[str]] = defaultdict(list)
    manual_rows_by_year: dict[int, list[dict]] = defaultdict(list)
    duplicate_uploads_by_year: dict[int, int] = defaultdict(int)
    duplicate_rows_by_year: dict[int, int] = defaultdict(int)
    seen_upload_fingerprints: set[str] = set()
    seen_record_keys: set[tuple[str, ...]] = set()
    canonical_fields: set[str] = set()
    ordered = sorted(datasets, key=effective_supplement) if business_type == 'rights_product' else datasets
    for dataset in ordered:
        mapping = _dataset_mapping(dataset)
        if not mapping or mapping["businessType"] != business_type:
            continue
        prepared = _canonical_dataset(dataset,mapping)
        dataset_rows_by_year = {int(year):rows for year,rows in prepared['years'].items()}
        canonical_fields.update(prepared['fields'])
        if not dataset_rows_by_year:
            continue
        is_manual = (dataset.get("schema") or {}).get("entryMode") == "manual"
        if not is_manual:
            fingerprint = prepared['fingerprint']
            if fingerprint in seen_upload_fingerprints:
                for year in dataset_rows_by_year:
                    duplicate_uploads_by_year[year] += 1
                continue
            seen_upload_fingerprints.add(fingerprint)
        for year, rows in dataset_rows_by_year.items():
            unique_rows = []
            for normalized in rows:
                record_key = _business_record_key(business_type, normalized)
                if record_key and record_key in seen_record_keys:
                    duplicate_rows_by_year[year] += 1
                    continue
                if record_key:
                    seen_record_keys.add(record_key)
                unique_rows.append(normalized)
            if is_manual:
                manual_rows_by_year[year].extend(unique_rows)
            else:
                rows_by_year[year].extend(unique_rows)
                sources_by_year[year].append(dataset["fileName"])

    available_year_set = set(rows_by_year) | set(manual_rows_by_year)
    if not available_year_set:
        return None
    available_years = sorted(available_year_set)
    display_year = target_year if target_year in available_year_set else max(available_year_set)
    selected_years = [year for year in (display_year - 1, display_year) if year in available_year_set]
    combined_records = [row for year in selected_years for row in rows_by_year.get(year, []) + manual_rows_by_year.get(year, [])]
    source_labels = []
    for year in selected_years:
        upload_files = sources_by_year.get(year, [])
        sources = []
        if len(upload_files) == 1:
            sources.append(upload_files[0])
        elif upload_files:
            sources.append(f"上传文件 {len(upload_files)} 份")
        if manual_rows_by_year.get(year):
            sources.append(f"手动录入 {len(manual_rows_by_year[year])} 条")
        if duplicate_uploads_by_year.get(year):
            sources.append(f"重复文件已忽略 {duplicate_uploads_by_year[year]} 份")
        if duplicate_rows_by_year.get(year):
            sources.append(f"重复明细已剔除 {duplicate_rows_by_year[year]} 行")
        source_labels.append(f"{' + '.join(sources)}（{year}{'同比' if year < display_year else '当前'}）")
    combined_dataset = {
        "id": f"combined-{business_type}-{display_year}",
        "calculationPersistent": all(bool(d.get("createdAt")) for d in datasets),
        "fileName": " + ".join(source_labels),
        "rowCount": len(combined_records),
        "records": combined_records,
        "schema": {"businessType": business_type},
        "displayYear": str(display_year),
        "availableYears": [str(year) for year in available_years],
        "uploadFileCount": len(sources_by_year.get(display_year, [])),
        "manualRowCount": len(manual_rows_by_year.get(display_year, [])),
        "skippedDuplicateFileCount": duplicate_uploads_by_year.get(display_year, 0),
        "skippedDuplicateRowCount": duplicate_rows_by_year.get(display_year, 0),
        "syncUpdatedAt": max(
            (str(dataset.get("createdAt") or "") for dataset in datasets),
            default="",
        ),
    }
    combined_mapping = {
        "businessType": business_type,
        "dateColumn": "__date__",
        "fields": {key: f"__{key}__" for key in canonical_fields},
    }
    return combined_dataset, combined_mapping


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


def _business_sources(business_type):
    datasets = []
    channel_scope = {
        "enabled": False,
        "excludedRows": 0,
        "cutoffExcludedRows": 0,
        "statisticsCutoffDate": _reporting_cutoff_date().isoformat(),
    }
    items = list_datasets(limit=None)
    manager_index = _manager_order_index(items) if business_type == "qinghai_topup" else {}
    for item in items:
        stored_type = item.get("businessType")
        if stored_type and stored_type != business_type:
            if not (stored_type == MIXED_TOPUP_TYPE and business_type in TOPUP_BUSINESS_TYPES) and not (
                stored_type in {"rights_retention", "rights_refund"} and business_type == "rights_product"
            ):
                continue
        dataset = get_dataset(item["datasetId"])
        if dataset is not None:
            dataset={**dataset,'sourcePositions':{id(row):i+1 for i,row in enumerate(dataset['records'])}}
            if (dataset.get("schema") or {}).get("businessType") == MIXED_TOPUP_TYPE and business_type in TOPUP_BUSINESS_TYPES:
                dataset = {**dataset, "schema": {**dataset["schema"], "businessType": business_type}}
            enrichment = {}
            if business_type == "qinghai_topup":
                dataset, enrichment = _split_qinghai_changchuan(dataset, manager_index)
            mapping = _dataset_mapping(dataset)
            if mapping and business_type == 'rights_product' and mapping['businessType'] == 'rights_product':
                observation = _embedded_rights_retention(dataset, mapping, strict=False)
                if observation:
                    datasets.append(observation)
            if mapping and mapping["businessType"] == business_type:
                records, scope = _statistics_records(dataset, mapping=mapping)
                for key, value in enrichment.items():
                    channel_scope[key] = channel_scope.get(key, 0) + value
                channel_scope = {**channel_scope, **scope,
                                 **{key: channel_scope.get(key, 0) + scope.get(key, 0)
                                    for key in ("excludedRows", "missingChannelRows", "unlistedChannelRows",
                                                "unlistedIncludedRows",
                                                "purchaseChannelExcludedRows", "missingPurchaseChannelRows",
                                                "cutoffExcludedRows")}}
                if not records:
                    continue
                dataset = {**dataset, "records": records, "rowCount": len(records)}
            elif mapping and business_type == "rights_product" and mapping["businessType"] in {"rights_retention", "rights_refund"}:
                records, scope = _statistics_records(dataset, mapping=mapping)
                channel_scope["cutoffExcludedRows"] += scope.get("cutoffExcludedRows", 0)
                if not records:
                    continue
                dataset = {**dataset, "records": records, "rowCount": len(records)}
            datasets.append(dataset)
    if business_type == 'qinghai_topup':
        # Terminal-company manager exports are also authoritative recharge sources.
        # Append after the bill sources so their order IDs win deduplication.
        for item in items:
            if item.get('businessType') != 'manager_topup':
                continue
            source = get_dataset(item['datasetId'])
            mapping = _dataset_mapping(source) if source else None
            if not mapping:
                continue
            fields = mapping['fields']
            terminal = []
            for index, row in enumerate(source['records'], 1):
                city = str(row.get(fields.get('city')) or '').strip()
                manager = str(row.get(fields.get('manager')) or '').strip()
                date = parse_date(row.get(mapping['dateColumn']))
                if manager_qinghai_channel(city, manager) != '终端公司' or not date or date > _reporting_cutoff_date():
                    continue
                normalized = {**row, '__terminal_channel__': '终端公司', '__sourceRecord__': index}
                if fields.get('order_id'):
                    # Manager exports may append a payment order or quote the ID.
                    # Match the same recharge identity used by channel allocation.
                    normalized[fields['order_id']] = _primary_order_id(row.get(fields['order_id']))
                terminal.append(normalized)
            if terminal:
                amount = fields.get('face_value') or fields.get('amount')
                terminal_mapping = {'businessType': 'qinghai_topup', 'dateColumn': mapping['dateColumn'],
                    'fields': {'distributor': '__terminal_channel__', 'amount': amount, 'face_value': amount,
                               'order_id': fields.get('order_id'), 'phone': fields.get('phone')}}
                datasets.append({**source, 'records': terminal, 'rowCount': len(terminal),
                    'schema': {**source['schema'], 'businessType': 'qinghai_topup',
                               'mapping': terminal_mapping, 'mappingVersion': MAPPING_VERSION}})
    if business_type == 'micro_topup':
        datasets, excluded, excluded_rows = _exclude_qinghai_only_distributors(datasets)
        channel_scope['qinghaiOnlyDistributors'] = excluded
        channel_scope['qinghaiOnlyExcludedRows'] = excluded_rows
        channel_scope['excludedRows'] += excluded_rows
    return datasets, channel_scope


def _refund_attention(refunds):
    unresolved = [row for row in refunds.get('audit', {}).get('rows', [])
                  if not (row.get('review') or {}).get('resolved')]
    return {'refundReviewGroups': len(unresolved),
            'overRefundGroups': sum(bool(row.get('overRefund')) for row in unresolved)}


PREFIX_CACHE = DashboardCache(limit=3, namespace='dashboard-prefix-' + CACHE_ALGORITHM_VERSION)


def _business_prefix(business_type: str, target_year: int | None = None, owner: str = ""):
    """昂贵且与月份无关的前半段：口径过滤 + 合并；换月份只重算后半段。"""
    def revision():
        return (get_business_revision(business_type), rules_revision(), whitelist_revision(WHITELIST_PATH))
    def build():
        datasets, channel_scope = _business_sources(business_type)
        if owner:
            from owner_assignments import select_datasets
            datasets = select_datasets(datasets, business_type, owner)
        combined = _combine_business_datasets(datasets, business_type, target_year)
        if not combined:
            return None
        return {'combined': combined, 'channel_scope': channel_scope}
    return PREFIX_CACHE.get((business_type, target_year, owner), revision, build)


PREWARM_TYPES = ('qinghai_topup', 'micro_topup', 'manager_topup', 'rights_product')
_PREWARM_LOCK = threading.Lock()


def prewarm(business_types=None, reason=''):
    """后台预热看板缓存：上传/改配置后主动算好，避免首次打开等几十秒。"""
    import logging
    log = logging.getLogger(__name__)
    if isinstance(business_types, str):
        business_types, reason = None, business_types
    if not _PREWARM_LOCK.acquire(blocking=False):
        log.info('缓存预热已在进行，跳过（%s）', reason)
        return
    try:
        for business_type in (business_types or PREWARM_TYPES):
            latest = _cached_latest_dashboard(business_type)
            if not latest:
                continue
            year = latest.get('displayYear')
            target_year = int(year) if str(year or '').isdigit() else None
            months = sorted({row.get('period') for row in (latest.get('monthlyRows') or []) if row.get('period')})
            for month in months[-2:]:
                _cached_latest_dashboard(business_type, target_year, month)
    except Exception:
        log.warning('缓存预热失败，不影响已保存的数据（%s）', reason, exc_info=True)
    finally:
        _PREWARM_LOCK.release()


def _latest_dashboard(business_type: str, target_year: int | None = None, target_month: str | None = None, owner: str = "", use_prefix_cache: bool = False) -> dict | None:
    if use_prefix_cache and business_type in TOPUP_BUSINESS_TYPES:
        prefix = _business_prefix(business_type, target_year, owner)
        if not prefix:
            return None
        combined, channel_scope = prefix['combined'], prefix['channel_scope']
        datasets = ()
    else:
        datasets, channel_scope = _business_sources(business_type)
        if owner:
            from owner_assignments import select_datasets
            datasets = select_datasets(datasets, business_type, owner)
        combined = _combine_business_datasets(datasets, business_type, target_year)
        if not combined:
            return None
    dashboard = _fixed_dashboard(*combined, target_month=target_month)
    from calculation_cache import ALGORITHM_VERSION
    source_dataset, source_mapping = combined
    dashboard['calculationInfo'] = {'algorithmVersion':ALGORITHM_VERSION,'moneyPolicy':'十进制逐笔计算，不在逐笔利润中舍入；已保存结算快照不自动改变','rules':rules_revision(),'sourceFiles':source_dataset.get('uploadFileCount',0),'includedRows':len(source_dataset['records'])}
    dashboard["channelScope"] = channel_scope
    dashboard["statisticsCutoffDate"] = channel_scope["statisticsCutoffDate"]
    dashboard["cutoffExcludedRows"] = channel_scope["cutoffExcludedRows"]
    if business_type in TOPUP_BUSINESS_TYPES:
        dashboard["channelOverlapNote"] = "总表中的共享渠道分别纳入小额话费和青海话费；两个看板金额不可直接相加作为去重总额。"
    if business_type == "rights_product":
        dashboard["retention"] = _build_rights_retention(datasets, dashboard)
        dashboard["refunds"] = build_refund_summary(datasets, dashboard["displayYear"])
        reviews = list_refund_reviews()
        for row in dashboard['refunds']['audit']['rows']:
            row['review'] = reviews.get(row['auditKey'])
        dashboard['attention'] = _refund_attention(dashboard['refunds'])
        current_month = dashboard.get("currentMonthDailyPeriod")
        refund_counts_by_booking_day = defaultdict(int)
        for row in dashboard["refunds"].get("cohortDailyRows", []):
            if row.get("cohortMonth") == current_month:
                refund_counts_by_booking_day[row["period"]] += int(row.get("refundCount") or 0)
        for row in dashboard.get("currentMonthDailyRows", []):
            row["refundCount"] = refund_counts_by_booking_day.get(row["period"], 0)
        dashboard["refundDailyAsOf"] = dashboard["refunds"].get("asOfDate")
        dashboard["cohortOverview"] = build_cohort_overview(dashboard)
    return dashboard










def _cached_latest_dashboard(business_type: str, target_year: int | None = None, target_month: str | None = None, owner: str = "") -> dict | None:
    def revision():
        return (
            get_business_revision(business_type),
            rules_revision(),
            whitelist_revision(WHITELIST_PATH),
            _reporting_cutoff_date().isoformat(),
        )
    if owner:
        return DASHBOARD_CACHE.get((business_type, target_year, target_month, owner), revision,
                                   lambda: _latest_dashboard(business_type, target_year, target_month, owner, use_prefix_cache=True))
    return DASHBOARD_CACHE.get((business_type, target_year, target_month) if target_month else (business_type, target_year), revision,
                               lambda: _latest_dashboard(business_type, target_year, target_month, use_prefix_cache=True) if target_month else _latest_dashboard(business_type, target_year, use_prefix_cache=True))


def _cached_business_analysis(business_type: str) -> dict | None:
    dashboard = _cached_latest_dashboard(business_type)
    if dashboard is None:
        return None
    keys = (
        "businessType", "displayYear", "availableYears", "availableMonths", "daily", "monthly", "yearly", "monthlyRows", "currentMonthDailyRows",
        "latestDayScope", "monthlyComparisonScope", "yearlyComparisonScope",
        "statisticsCutoffDate", "channelOverlapNote", "channelMovements",
    )
    result = {key: dashboard[key] for key in keys if key in dashboard}
    if business_type == 'rights_product':
        if "rightsDailyFilterRows" in dashboard:
            month = dashboard["monthly"]["latestPeriod"]
            product_counts = defaultdict(int)
            for row in dashboard["rightsDailyFilterRows"]:
                if row["period"].startswith(month + "-"):
                    product_counts[(row["period"], row["product"])] += row["count"]
            result["rightsDailyFilterRows"] = [
                {"period": period, "product": product, "count": count}
                for (period, product), count in sorted(product_counts.items())
            ]
        result['attention'] = _refund_attention(dashboard.get('refunds', {}))
    latest = dashboard["daily"]["latestPeriod"]
    cutoff = _reporting_cutoff_date().isoformat()
    days = {row["period"] for row in dashboard.get("currentMonthDailyRows", [])}
    last_date = date.fromisoformat(latest)
    absent = [f"{last_date.year:04d}-{last_date.month:02d}-{day:02d}" for day in range(1, last_date.day + 1)
              if f"{last_date.year:04d}-{last_date.month:02d}-{day:02d}" not in days]
    result["completenessNote"] = f"业务数据更新至 {latest}；统计截止 {cutoff}。"
    if latest < cutoff:
        result["completenessNote"] += "最新业务日早于统计截止日，请核对是否漏传。"
    if absent:
        result["completenessNote"] += "当月无记录日期：" + "、".join(absent) + "（可能无业务或未上传，不能直接认定为零）。"
    return result


def _daily_total_through_day(rows: list[dict], period: str, cutoff_day: int, field: str) -> float | None:
    """汇总指定月份从 1 日到同一日序的值，短月份自动取月末。"""
    try:
        year, month = map(int, period.split("-"))
    except (TypeError, ValueError):
        return None
    effective_cutoff = min(cutoff_day, calendar.monthrange(year, month)[1])
    values = []
    for row in rows:
        parsed = parse_date(row.get("period"))
        if parsed is None or parsed.year != year or parsed.month != month or parsed.day > effective_cutoff:
            continue
        value = row.get(field)
        if value is not None:
            values.append(float(value))
    return sum(values) if values else None


def _apply_latest_month_same_period(monthly: dict, daily: dict, latest_day: str) -> None:
    """把最新月环比/同比改为 MTD 对 MTD；历史完整月份仍保留整月口径。"""
    latest_date = parse_date(latest_day)
    if latest_date is None:
        return
    current_period = latest_date.strftime("%Y-%m")
    if monthly.get("summary", {}).get("latestPeriod") != current_period:
        return
    previous_period = _previous_month(current_period)
    yoy_period = f"{latest_date.year - 1:04d}-{latest_date.month:02d}"
    daily_totals = daily.get("periodTotals") or []
    field_definitions = {
        "count": ("previousCount", "countPeriodRate", "yoyCount", "countYoyRate"),
        "amount": ("previousAmount", "amountPeriodRate", "yoyAmount", "amountYoyRate"),
        "profit": ("previousProfit", "profitPeriodRate", "yoyProfit", "profitYoyRate"),
    }
    targets = [monthly["summary"]] + [
        row for row in monthly.get("periodTotals", []) if row.get("period") == current_period
    ]
    for field, (previous_key, period_rate_key, yoy_key, yoy_rate_key) in field_definitions.items():
        if field not in monthly["summary"]:
            continue
        previous_value = _daily_total_through_day(daily_totals, previous_period, latest_date.day, field)
        yoy_value = _daily_total_through_day(daily_totals, yoy_period, latest_date.day, field)
        for target in targets:
            current_value = target.get(field)
            target.update({
                previous_key: previous_value,
                period_rate_key: _growth_rate(current_value, previous_value),
                yoy_key: yoy_value,
                yoy_rate_key: _growth_rate(current_value, yoy_value),
            })
    primary = "amount" if "amount" in monthly["summary"] else "count"
    previous_key, period_rate_key, yoy_key, yoy_rate_key = field_definitions[primary]
    monthly["summary"].update({
        "previousValue": monthly["summary"].get(previous_key),
        "momRate": monthly["summary"].get(period_rate_key),
        "yoyValue": monthly["summary"].get(yoy_key),
        "yoyRate": monthly["summary"].get(yoy_rate_key),
    })


def _daily_total_through_year_date(rows: list[dict], year: int, cutoff_month: int,
                                   cutoff_day: int, field: str) -> float | None:
    """汇总指定年份截至同月同日的值；2 月 29 日在平年自动按 2 月 28 日比较。"""
    effective_day = min(cutoff_day, calendar.monthrange(year, cutoff_month)[1])
    cutoff = date(year, cutoff_month, effective_day)
    values = []
    for row in rows:
        parsed = parse_date(row.get("period"))
        if parsed is None or parsed.year != year or parsed > cutoff:
            continue
        value = row.get(field)
        if value is not None:
            values.append(float(value))
    return sum(values) if values else None


def _apply_latest_year_same_period(yearly: dict, daily: dict, latest_day: str) -> None:
    """把最新年同比改为 YTD 对去年同月同日，避免用未完结年度对比去年全年。"""
    latest_date = parse_date(latest_day)
    if latest_date is None:
        return
    current_period = str(latest_date.year)
    if yearly.get("summary", {}).get("latestPeriod") != current_period:
        return
    daily_totals = daily.get("periodTotals") or []
    field_definitions = {
        "count": ("previousCount", "countPeriodRate", "yoyCount", "countYoyRate"),
        "amount": ("previousAmount", "amountPeriodRate", "yoyAmount", "amountYoyRate"),
        "profit": ("previousProfit", "profitPeriodRate", "yoyProfit", "profitYoyRate"),
    }
    targets = [yearly["summary"]] + [
        row for row in yearly.get("periodTotals", []) if row.get("period") == current_period
    ]
    for field, (previous_key, period_rate_key, yoy_key, yoy_rate_key) in field_definitions.items():
        if field not in yearly["summary"]:
            continue
        comparable = _daily_total_through_year_date(
            daily_totals, latest_date.year - 1, latest_date.month, latest_date.day, field
        )
        for target in targets:
            current_value = target.get(field)
            comparison_rate = _growth_rate(current_value, comparable)
            target.update({
                previous_key: comparable,
                period_rate_key: comparison_rate,
                yoy_key: comparable,
                yoy_rate_key: comparison_rate,
            })
    primary = "amount" if "amount" in yearly["summary"] else "count"
    previous_key, period_rate_key, yoy_key, yoy_rate_key = field_definitions[primary]
    yearly["summary"].update({
        "previousValue": yearly["summary"].get(previous_key),
        "momRate": yearly["summary"].get(period_rate_key),
        "yoyValue": yearly["summary"].get(yoy_key),
        "yoyRate": yearly["summary"].get(yoy_rate_key),
    })


def _monthly_distributor_faces(monthly):
    period = monthly['summary']['latestPeriod']
    groups = {}
    for row in monthly['sections'].get('distributorFaces', []):
        if row['period'] != period:
            continue
        name = row.get('distributor') or '未分类'
        raw = str(row.get('face_value') or '未分类')
        value = parse_number(raw)
        key = format(value, 'g') if value is not None else raw
        group = groups.setdefault(name, {'distributor': name, 'period': period, 'count': 0, 'amount': 0, 'faces': {}})
        face = group['faces'].setdefault(key, {'label': key, 'faceValue': value, 'count': 0, 'amount': 0})
        for metric in ('count', 'amount'):
            face[metric] += row.get(metric) or 0
            group[metric] += row.get(metric) or 0
    result = []
    for group in groups.values():
        faces = list(group['faces'].values())
        for face in faces:
            face['amountShare'] = face['amount'] / group['amount'] if group['amount'] > 0 else None
        group['faces'] = sorted(faces, key=lambda f: (-f['count'], f['faceValue'] is None, f['faceValue'] or 0, f['label']))
        result.append(group)
    return sorted(result, key=lambda g: (-g['amount'], g['distributor']))


def _micro_purchase_breakdown(points, period):
    from decimal import Decimal
    groups = {name: {'name': name, 'count': 0, 'amount': None, 'profit': None}
              for name in ('工号', '快快', '美成', '青海移动（文航）', '其他')}
    for point in points:
        if not point['date'].isoformat().startswith(period):
            continue
        channel = str(point.get('channel') or '')
        if '全国移动小额' in channel:
            name = '工号'
        elif '快快' in channel:
            name = '快快'
        elif '润普' in channel or '润谱' in channel:
            name = '美成'
        elif '青海' in channel and '文航' in channel:
            name = '青海移动（文航）'
        else:
            name = '其他'
        group = groups[name]
        group['count'] += point.get('count', 1)
        for metric in ('amount', 'profit'):
            if point.get(metric) is not None:
                group[metric] = (group[metric] or Decimal(0)) + Decimal(str(point[metric]))
    result = []
    for name, group in groups.items():
        if name == '其他' and not group['count']:
            continue
        result.append({**group, **{metric: float(group[metric]) if group[metric] is not None else (0 if not group['count'] else None)
                                  for metric in ('amount', 'profit')}})
    return result


def _fixed_dashboard(dataset: dict, mapping: dict, target_month: str | None = None) -> dict:
    business_type = mapping["businessType"]
    common = {
        "business_type": business_type,
        "date_column": mapping["dateColumn"],
        "fields": mapping["fields"],
    }
    from analytics import prepare_business_measures
    prepared = prepare_business_measures(dataset["records"], business_type, mapping["dateColumn"], mapping["fields"], persistent=bool(dataset.get("calculationPersistent")), aggregate=True)
    common["prepared"] = prepared
    daily = business_report(dataset["records"], grain="day", **common)
    monthly = business_report(dataset["records"], grain="month", **common)
    yearly = business_report(dataset["records"], grain="year", **common)
    latest_day = daily["summary"]["latestPeriod"]
    from business_insights import channel_movements
    movements = channel_movements(prepared, business_type, latest_day)
    _apply_latest_month_same_period(monthly, daily, latest_day)
    _apply_latest_year_same_period(yearly, daily, latest_day)
    display_year = daily["summary"]["latestPeriod"][:4]
    available_months = sorted((r["period"] for r in monthly["periodTotals"] if r["period"].startswith(display_year)), reverse=True)
    if target_month:
        if target_month not in available_months:
            raise ValueError("所选月份没有已纳入统计的数据，请选择其他月份")
        monthly["summary"] = dict(next(r for r in monthly["periodTotals"] if r["period"] == target_month))
        daily["summary"] = dict(max((r for r in daily["periodTotals"] if r["period"].startswith(target_month)), key=lambda r: r["period"]))
        monthly["summary"]["latestPeriod"] = target_month
        daily["summary"]["latestPeriod"] = daily["summary"]["period"]
    result = {
        "businessType": business_type,
        "availableMonths": available_months,
        "annualAsOfDate": latest_day,
        "monthlyComparisonScope": "按截至最新业务日的同进度累计对比" if monthly["summary"]["latestPeriod"] == available_months[0] else "所选月份按整月累计对比",
        "datasetId": dataset["id"],
        "fileName": dataset["fileName"],
        "rowCount": dataset["rowCount"],
        "displayYear": dataset.get("displayYear", display_year),
        "availableYears": dataset.get("availableYears", [display_year]),
        "uploadFileCount": dataset.get("uploadFileCount", 1),
        "manualRowCount": dataset.get("manualRowCount", 0),
        "skippedDuplicateFileCount": dataset.get("skippedDuplicateFileCount", 0),
        "skippedDuplicateRowCount": dataset.get("skippedDuplicateRowCount", 0),
        "syncUpdatedAt": dataset.get("syncUpdatedAt", ""),
        "daily": daily["summary"],
        "monthly": monthly["summary"],
        "yearly": yearly["summary"],
        "monthlyRows": [row for row in monthly["periodTotals"] if row["period"].startswith(display_year)],
        "yearlyRows": [row for row in yearly["periodTotals"] if row["period"] == display_year],
        "quality": daily["quality"],
        "latestDayScope": "所选年份全部已累计数据中的最大业务日期，汇总该日所有渠道",
        "yearlyComparisonScope": "最新年按截至最新业务日的同月同日累计同比；已结束年份按全年对比",
    }
    current_month = monthly["summary"]["latestPeriod"]
    if business_type == 'micro_topup':
        result['purchaseChannelBreakdown'] = {
            'monthly': _micro_purchase_breakdown(prepared, current_month),
            'yearly': _micro_purchase_breakdown(prepared, display_year),
        }
    running_amount = 0.0
    running_count = 0.0
    running_profit = 0.0
    current_month_daily_rows = []
    for row in sorted(
        (item for item in daily["periodTotals"] if item["period"].startswith(current_month)),
        key=lambda item: item["period"],
    ):
        running_count += row.get("count") or 0.0
        item = {
            "period": row["period"],
            "count": row.get("count") or 0.0,
            "previousCount": row.get("previousCount"),
            "countPeriodRate": row.get("countPeriodRate"),
            "cumulativeCount": running_count,
        }
        if "amount" in row:
            running_amount += row.get("amount") or 0.0
            item.update({
                "amount": row.get("amount") or 0.0,
                "previousAmount": row.get("previousAmount"),
                "amountPeriodRate": row.get("amountPeriodRate"),
                "cumulativeAmount": running_amount,
            })
        if "profit" in row:
            running_profit += row.get("profit") or 0.0
            item.update({
                "profit": row.get("profit"),
                "previousProfit": row.get("previousProfit"),
                "profitPeriodRate": row.get("profitPeriodRate"),
                "cumulativeProfit": running_profit,
            })
        current_month_daily_rows.append(item)
    result["channelMovements"] = movements
    result["currentMonthDailyRows"] = current_month_daily_rows
    result["currentMonthDailyPeriod"] = current_month
    result["comparisonDetails"] = {"month": current_month, "previousMonth": _previous_month(current_month), "yoyMonth": f"{int(current_month[:4])-1:04d}{current_month[4:]}", "sameProgress": current_month == available_months[0], "throughDay": daily["summary"]["latestPeriod"][-2:]}
    if business_type == "rights_product":
        latest_day = daily["summary"]["latestPeriod"]
        latest_month = monthly["summary"]["latestPeriod"]
        product_daily_counts = {
            str(row.get("product") or "未分类").strip() or "未分类": int(row.get("count") or 0)
            for row in daily["detail"]
            if row["period"] == latest_day
        }
        product_monthly_counts = {
            str(row.get("product") or "未分类").strip() or "未分类": int(row.get("count") or 0)
            for row in monthly["detail"]
            if row["period"] == latest_month
        }
        products = set(product_monthly_counts) | set(product_daily_counts)
        result["rightsProductKpis"] = [
            {
                "product": product,
                "dailyCount": product_daily_counts.get(product, 0),
                "monthlyCount": product_monthly_counts.get(product, 0),
            }
            for product in sorted(
                products,
                key=lambda product: (
                    -product_monthly_counts.get(product, 0),
                    -product_daily_counts.get(product, 0),
                    product,
                ),
            )
        ]
    if business_type in TOPUP_BUSINESS_TYPES:
        result['distributorMonthlyFaces'] = _monthly_distributor_faces(monthly)
        monthly_source = monthly["sections"]["distributorTotals"]
        yearly_source = yearly["sections"]["distributorTotals"]
        daily_source = daily["sections"]["distributorTotals"]
        result.update(_distributor_period_tables(
            monthly_source, yearly_source, latest_day[:7],
            daily_rows=daily_source, latest_day=latest_day,
        ))
    elif business_type == "rights_product" and mapping["fields"].get("distributor"):
        distributor_column = mapping["fields"]["distributor"]
        product_column = mapping["fields"]["product"]
        statistics_records = rights_statistics_records(dataset["records"], product_column)
        rights_daily = analyze(statistics_records, date_column=mapping["dateColumn"], metric_column=ROW_COUNT_METRIC, dimensions=[distributor_column], grain="day", aggregation="count")
        rights_monthly = analyze(statistics_records, date_column=mapping["dateColumn"], metric_column=ROW_COUNT_METRIC, dimensions=[product_column], grain="month", aggregation="count")
        rights_yearly = analyze(statistics_records, date_column=mapping["dateColumn"], metric_column=ROW_COUNT_METRIC, dimensions=[product_column], grain="year", aggregation="count")
        result.update(_entity_tables(
            _standardize_analysis_rows(rights_daily["detail"], [distributor_column], count_mode=True),
            _standardize_analysis_rows(rights_monthly["detail"], [product_column], count_mode=True),
            _standardize_analysis_rows(rights_yearly["detail"], [product_column], count_mode=True),
            rights_monthly["summary"]["latestPeriod"],
            entity_label="产品类型",
            primary_label="办理笔数",
            count_mode=True,
        ))
        result["entityDailyLabel"] = "分销商"
        grouped_rights_daily: dict[tuple[str, str, str], int] = defaultdict(int)
        grouped_rights_settlement = defaultdict(int)
        for row in statistics_records:
            parsed_date = parse_date(row.get(mapping["dateColumn"]))
            if parsed_date is None:
                continue
            distributor = str(row.get(distributor_column) or "未分类").strip() or "未分类"
            product = str(row.get(product_column) or "未分类").strip() or "未分类"
            grouped_rights_daily[(parsed_date.isoformat(), distributor, product)] += 1
            booked, precise = settlement.pricing_timestamp(row.get(mapping['dateColumn']))
            timestamp = booked.isoformat(sep=' ', timespec='seconds') if booked and precise else ''
            grouped_rights_settlement[(parsed_date.isoformat(), timestamp, distributor, product)] += 1
        result["rightsDailyFilterRows"] = [
            {"period": period, "distributor": distributor, "product": product, "count": count}
            for (period, distributor, product), count in sorted(grouped_rights_daily.items())
        ]
        result["rightsDailyDistributors"] = sorted({key[1] for key in grouped_rights_daily})
        result['rightsSettlementRows'] = [
            {'period': day, 'timestamp': timestamp, 'distributor': channel, 'product': product, 'count': count}
            for (day, timestamp, channel, product), count in sorted(grouped_rights_settlement.items())]
        result["rightsDailyProducts"] = sorted({key[2] for key in grouped_rights_daily})
    elif business_type == "manager_topup":
        dimensions = ["city", "manager"]
        manager_daily_rows = _standardize_business_rows(daily["detail"], dimensions)
        manager_monthly_rows = _standardize_business_rows(monthly["detail"], dimensions)
        manager_yearly_rows = _standardize_business_rows(yearly["detail"], dimensions)
        result.update(_entity_tables(
            manager_daily_rows,
            manager_monthly_rows,
            manager_yearly_rows,
            latest_day[:7],
            entity_label="地市 / 客户经理",
            primary_label="充值金额",
            count_mode=False,
            latest_day=latest_day,
        ))
        city_tables = _entity_tables(
            _aggregate_standardized_rows(manager_daily_rows, "city"),
            _aggregate_standardized_rows(manager_monthly_rows, "city"),
            _aggregate_standardized_rows(manager_yearly_rows, "city"),
            latest_day[:7],
            entity_label="地市",
            primary_label="充值金额",
            count_mode=False,
            latest_day=latest_day,
        )
        result["cityMonthlyRows"] = city_tables["entityMonthlyRows"]
        result.pop("entityDailyRows", None)
        result["managerCities"] = sorted({
            row["city"] for row in result["entityMonthlyRows"] if row.get("city")
        })
    return result


def _standardize_analysis_rows(rows: list[dict], dimension_columns: list[str], *, count_mode: bool) -> list[dict]:
    return [
        {
            "period": row["period"],
            "entity": " / ".join(str(row.get(column) or "未分类") for column in dimension_columns),
            "primary": row["value"],
            "count": row["value"] if count_mode else None,
            "previousPrimary": row.get("previousValue"),
            "periodRate": row.get("momRate"),
            "yoyPrimary": row.get("yoyValue"),
            "yoyRate": row.get("yoyRate"),
        }
        for row in rows
    ]


def _standardize_business_rows(rows: list[dict], dimension_keys: list[str]) -> list[dict]:
    return [
        {
            "period": row["period"],
            "entity": " / ".join(str(row.get(key) or "未分类") for key in dimension_keys),
            **{key: row.get(key) or "未分类" for key in dimension_keys},
            "primary": row.get("amount", 0.0),
            "count": row.get("count", 0.0),
            "previousPrimary": row.get("previousAmount"),
            "periodRate": row.get("amountPeriodRate"),
            "yoyPrimary": row.get("yoyAmount"),
            "yoyRate": row.get("amountYoyRate"),
        }
        for row in rows
    ]


def _aggregate_standardized_rows(rows: list[dict], dimension_key: str) -> list[dict]:
    """把地市/客户经理明细汇总为单一维度，并重新计算汇总后的同比环比。"""
    grouped: dict[tuple[str, str], dict[str, float]] = {}
    for row in rows:
        period = row["period"]
        entity = str(row.get(dimension_key) or "未分类")
        current = grouped.setdefault((period, entity), {"primary": 0.0, "count": 0.0})
        current["primary"] += row.get("primary") or 0.0
        current["count"] += row.get("count") or 0.0

    result = []
    for (period, entity), measures in grouped.items():
        if len(period) == 10:
            current_date = parse_date(period)
            previous_period = (current_date - timedelta(days=1)).isoformat() if current_date else ""
            if current_date:
                try:
                    yoy_period = current_date.replace(year=current_date.year - 1).isoformat()
                except ValueError:
                    yoy_period = current_date.replace(year=current_date.year - 1, day=28).isoformat()
            else:
                yoy_period = ""
        elif len(period) == 7:
            previous_period = _previous_month(period)
            yoy_period = f"{int(period[:4]) - 1:04d}{period[4:]}"
        else:
            previous_period = str(int(period) - 1)
            yoy_period = previous_period
        previous = grouped.get((previous_period, entity))
        yoy = grouped.get((yoy_period, entity))
        result.append({
            "period": period,
            "entity": entity,
            dimension_key: entity,
            "primary": measures["primary"],
            "count": measures["count"],
            "previousPrimary": previous["primary"] if previous else None,
            "periodRate": _growth_rate(measures["primary"], previous["primary"] if previous else None),
            "yoyPrimary": yoy["primary"] if yoy else None,
            "yoyRate": _growth_rate(measures["primary"], yoy["primary"] if yoy else None),
        })
    return result


def _daily_entity_totals_through_day(
    rows: list[dict], period: str, cutoff_day: int, entity_key: str, fields: tuple[str, ...]
) -> dict[str, dict[str, float | None]]:
    try:
        year, month = map(int, period.split("-"))
    except (TypeError, ValueError):
        return {}
    effective_cutoff = min(cutoff_day, calendar.monthrange(year, month)[1])
    grouped: dict[str, dict[str, float]] = {}
    present: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        parsed = parse_date(row.get("period"))
        if parsed is None or parsed.year != year or parsed.month != month or parsed.day > effective_cutoff:
            continue
        entity = str(row.get(entity_key) or "未分类")
        target = grouped.setdefault(entity, {field: 0.0 for field in fields})
        for field in fields:
            value = row.get(field)
            if value is not None:
                target[field] += float(value)
                present[entity].add(field)
    return {
        entity: {field: values[field] if field in present[entity] else None for field in fields}
        for entity, values in grouped.items()
    }


def _entity_tables(
    daily_rows: list[dict], monthly_rows: list[dict], yearly_rows: list[dict], latest_month: str,
    *, entity_label: str, primary_label: str, count_mode: bool, latest_day: str | None = None,
) -> dict:
    latest_year = latest_month[:4]
    latest_month_number = int(latest_month[5:7])
    month_lookup = {(row["period"], row["entity"]): row for row in monthly_rows}
    latest_date = parse_date(latest_day) if latest_day else None
    previous_same_period: dict[str, dict[str, float | None]] = {}
    yoy_same_period: dict[str, dict[str, float | None]] = {}
    if latest_date and latest_date.strftime("%Y-%m") == latest_month:
        previous_same_period = _daily_entity_totals_through_day(
            daily_rows, _previous_month(latest_month), latest_date.day, "entity", ("primary", "count")
        )
        yoy_same_period = _daily_entity_totals_through_day(
            daily_rows, f"{latest_date.year - 1:04d}-{latest_date.month:02d}",
            latest_date.day, "entity", ("primary", "count")
        )
    current_year_entities = [row for row in yearly_rows if row["period"] == latest_year]
    entities = [
        row["entity"]
        for row in sorted(
            current_year_entities,
            key=lambda row: (
                (month_lookup.get((latest_month, row["entity"])) or {}).get("primary") or 0,
                (month_lookup.get((latest_month, row["entity"])) or {}).get("count") or 0,
                row["primary"],
            ),
            reverse=True,
        )
    ]
    measure_keys = {"period", "entity", "primary", "count", "previousPrimary", "periodRate", "yoyPrimary", "yoyRate"}
    entity_meta = {}
    for row in daily_rows + monthly_rows + yearly_rows:
        entity_meta.setdefault(row["entity"], {key: value for key, value in row.items() if key not in measure_keys})
    expanded_months = []
    for entity in entities:
        for month in range(1, 13):
            period = f"{latest_year}-{month:02d}"
            current = month_lookup.get((period, entity))
            if period == latest_month and latest_date:
                previous = previous_same_period.get(entity)
                yoy = yoy_same_period.get(entity)
            else:
                previous = None if month > latest_month_number else month_lookup.get((_previous_month(period), entity))
                yoy = None if month > latest_month_number else month_lookup.get((f"{int(latest_year) - 1:04d}-{month:02d}", entity))
            primary = current["primary"] if current else 0.0
            expanded_months.append({
                "entity": entity,
                **entity_meta.get(entity, {}),
                "period": period,
                "primary": primary,
                "count": (current.get("count") if current else 0.0),
                "previousPrimary": previous["primary"] if previous else None,
                "periodRate": _growth_rate(primary, previous["primary"] if previous else None),
                "yoyPrimary": yoy["primary"] if yoy else None,
                "yoyRate": _growth_rate(primary, yoy["primary"] if yoy else None),
            })
    daily_rows.sort(key=lambda row: (row["period"], row["primary"], row["entity"]), reverse=True)
    yearly_rows = [row for row in yearly_rows if row["period"] == latest_year]
    yearly_rows.sort(key=lambda row: (row["period"], row["primary"], row["entity"]), reverse=True)
    return {
        "entityLabel": entity_label,
        "entityPrimaryLabel": primary_label,
        "entityCountMode": count_mode,
        "entityYear": latest_year,
        "entityDailyRows": daily_rows,
        "entityMonthlyRows": expanded_months,
        "entityYearlyRows": yearly_rows,
    }


def _growth_rate(current: float | None, base: float | None) -> float | None:
    if current is None or base in (None, 0):
        return None
    return (current - base) / abs(base)


def _previous_month(period: str) -> str:
    year, month = map(int, period.split("-"))
    return f"{year - 1:04d}-12" if month == 1 else f"{year:04d}-{month - 1:02d}"


def _distributor_period_tables(
    monthly_rows: list[dict], yearly_rows: list[dict], latest_month: str,
    *, daily_rows: list[dict] | None = None, latest_day: str | None = None,
) -> dict:
    """生成最新业务年度内每个分销商完整12个月及各年度汇总。"""
    month_lookup = {(row["period"], row["distributor"]): row for row in monthly_rows}
    year_lookup = {(row["period"], row["distributor"]): row for row in yearly_rows}
    latest_year = latest_month[:4]
    latest_month_number = int(latest_month[5:7])
    latest_date = parse_date(latest_day) if latest_day else None
    previous_same_period: dict[str, dict[str, float | None]] = {}
    yoy_same_period: dict[str, dict[str, float | None]] = {}
    if latest_date and latest_date.strftime("%Y-%m") == latest_month:
        previous_same_period = _daily_entity_totals_through_day(
            daily_rows or [], _previous_month(latest_month), latest_date.day,
            "distributor", ("amount", "count", "profit")
        )
        yoy_same_period = _daily_entity_totals_through_day(
            daily_rows or [], f"{latest_date.year - 1:04d}-{latest_date.month:02d}", latest_date.day,
            "distributor", ("amount", "count", "profit")
        )
    current_year_rows = [row for row in yearly_rows if row["period"] == latest_year]
    distributors = [
        row["distributor"]
        for row in sorted(
            current_year_rows,
            key=lambda row: (
                (month_lookup.get((latest_month, row["distributor"])) or {}).get("amount") or 0,
                (month_lookup.get((latest_month, row["distributor"])) or {}).get("count") or 0,
                row["amount"],
            ),
            reverse=True,
        )
    ]
    if not distributors:
        distributors = sorted({row["distributor"] for row in monthly_rows})

    distributor_monthly_rows = []
    for distributor in distributors:
        for month in range(1, 13):
            period = f"{latest_year}-{month:02d}"
            current = month_lookup.get((period, distributor), {"amount": 0.0, "count": 0.0})
            future_month = month > latest_month_number
            if period == latest_month and latest_date:
                previous = previous_same_period.get(distributor)
                yoy = yoy_same_period.get(distributor)
            else:
                previous = None if future_month else month_lookup.get((_previous_month(period), distributor))
                yoy = None if future_month else month_lookup.get((f"{int(latest_year) - 1:04d}-{month:02d}", distributor))
            amount = current["amount"]
            profit = current.get("profit")
            distributor_monthly_rows.append({
                "distributor": distributor,
                "period": period,
                "amount": amount,
                "count": current["count"],
                "previousAmount": previous["amount"] if previous else None,
                "amountPeriodRate": _growth_rate(amount, previous["amount"] if previous else None),
                "yoyAmount": yoy["amount"] if yoy else None,
                "amountYoyRate": _growth_rate(amount, yoy["amount"] if yoy else None),
                "profit": profit,
                "previousProfit": previous.get("profit") if previous else None,
                "profitPeriodRate": _growth_rate(profit, previous.get("profit") if previous else None),
                "yoyProfit": yoy.get("profit") if yoy else None,
                "profitYoyRate": _growth_rate(profit, yoy.get("profit") if yoy else None),
            })

    distributor_yearly_rows = []
    for row in yearly_rows:
        if row["period"] != latest_year:
            continue
        previous = year_lookup.get((str(int(row["period"]) - 1), row["distributor"]))
        distributor_yearly_rows.append({
            **row,
            "yoyAmount": previous["amount"] if previous else None,
            "amountYoyRate": _growth_rate(row["amount"], previous["amount"] if previous else None),
            "yoyProfit": previous.get("profit") if previous else None,
            "profitYoyRate": _growth_rate(row.get("profit"), previous.get("profit") if previous else None),
        })
    distributor_yearly_rows.sort(key=lambda row: (row["period"], row["amount"], row["count"]), reverse=True)
    return {
        "distributorMonthlyRows": distributor_monthly_rows,
        "distributorYearlyRows": distributor_yearly_rows,
        "distributorYear": latest_year,
    }


def _required_text(payload: dict, key: str, label: str) -> str:
    value = str(payload.get(key) or "").strip()
    if not value:
        raise ValueError(f"请填写{label}")
    return value


def _required_number(payload: dict, key: str, label: str, *, positive: bool = False) -> float:
    value = parse_number(payload.get(key))
    if value is None or value < 0 or (positive and value <= 0):
        raise ValueError(f"{label}必须是{'大于 0' if positive else '不小于 0'}的数字")
    return value


def _manual_entry_record(payload: dict) -> tuple[str, dict]:
    """把网页手动输入转换为与批量文件一致的固定表头记录。"""
    business_type = str(payload.get("businessType") or "")
    if business_type == "rights_retention":
        if str(payload.get("phone") or "").strip():
            retained_month = _required_text(payload, "retentionMonth", "留存月份")
            retained_key = _month_key(retained_month)
            if not retained_key:
                raise ValueError("留存月份格式不正确")
            return business_type, {
                "留存月份": retained_key,
                "手机号": _required_text(payload, "phone", "手机号"),
            }
        cohort = _required_text(payload, "cohortMonth", "办理月份")
        retained_month = _required_text(payload, "retentionMonth", "留存月份")
        cohort_key, retained_key = _month_key(cohort), _month_key(retained_month)
        if not cohort_key or not retained_key:
            raise ValueError("办理月份和留存月份格式不正确")
        distance = _month_distance(cohort_key, retained_key)
        if not 1 <= distance <= 12:
            raise ValueError("留存月份必须在办理月份之后的 1—12 个月内")
        record = {
            "办理月份": cohort_key,
            "留存月份": retained_key,
            "产品名称": _required_text(payload, "product", "产品名称"),
            "留存量": _required_number(payload, "retainedCount", "留存量"),
        }
        if str(payload.get("baseCount") or "").strip():
            record["办理量"] = _required_number(payload, "baseCount", "办理量")
        return business_type, record

    date_text = _required_text(payload, "date", "日期")
    parsed_date = parse_date(date_text)
    if parsed_date is None:
        raise ValueError("日期格式不正确")
    if business_type == "rights_product":
        record = {
            "接单时间": parsed_date.isoformat(),
            "分销商": _required_text(payload, "distributor", "分销商"),
            "产品名称": _required_text(payload, "product", "产品名称"),
        }
        if str(payload.get("phone") or "").strip():
            record["手机号"] = str(payload["phone"]).strip()
        return business_type, record
    if business_type in TOPUP_BUSINESS_TYPES:
        record = {
            "接单时间": parsed_date.isoformat(),
            "分销商": _required_text(payload, "distributor", "分销商"),
            "充值金额": _required_number(payload, "amount", "充值金额"),
            "面值(元)": _required_number(payload, "faceValue", "面值", positive=True),
            "进货渠道": _required_text(payload, "purchaseChannel", "进货渠道"),
        }
        if business_type == "micro_topup":
            record["进货价"] = _required_number(payload, "purchasePrice", "进货价")
        if str(payload.get("orderNumber") or "").strip():
            record["订单号"] = str(payload["orderNumber"]).strip()
        return business_type, record
    if business_type == "manager_topup":
        record = {
            "接单时间": parsed_date.isoformat(),
            "地市": _required_text(payload, "city", "地市"),
            "客户经理": _required_text(payload, "manager", "客户经理"),
            "充值金额": _required_number(payload, "amount", "充值金额"),
        }
        if str(payload.get("orderNumber") or "").strip():
            record["订单号"] = str(payload["orderNumber"]).strip()
        return business_type, record
    raise ValueError("请选择手动录入的数据分类")


