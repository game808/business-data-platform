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

from text_utils import phone_digits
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


from business_records import (BUSINESS_TIMEZONE, _business_record_key,
                              _embedded_rights_retention, _exclude_qinghai_only_distributors,
                              _records_content_hash, _rights_row_kind, _statistics_records,
                              _topup_distribution, effective_supplement,
                              validate_rights_supplement)


def _reporting_cutoff_date():
    """所有业务统计截至北京时间昨天；原始上传记录保持完整。"""
    return datetime.now(BUSINESS_TIMEZONE).date() - timedelta(days=1)


from business_derivation import (_aggregate_standardized_rows, _apply_latest_month_same_period,
                                 _apply_latest_year_same_period, _daily_entity_totals_through_day,
                                 _daily_total_through_day, _daily_total_through_year_date,
                                 _distributor_period_tables, _entity_tables, _fixed_dashboard,
                                 _growth_rate, _manual_entry_record, _micro_purchase_breakdown,
                                 _monthly_distributor_faces, _previous_month, _refund_attention,
                                 _required_number, _required_text, _standardize_analysis_rows,
                                 _standardize_business_rows)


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






































