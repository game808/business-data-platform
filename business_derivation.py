"""看板派生计算：把标准化记录拼成看板用的日/月/年数据结构与增长率。

从 dashboards.py 拆出：只做纯数据变换（同进度对齐、实体周期表、分销商面值、
手工录入记录等），不访问存储、不读写看板缓存。调用方仍通过 dashboards 的
再导出使用原有名称。
"""
from __future__ import annotations

import calendar
import settlement
from analytics import ROW_COUNT_METRIC, TOPUP_BUSINESS_TYPES, analyze, business_report, parse_date, parse_number, prepare_business_measures, rights_statistics_records
from business_insights import channel_movements
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from rights_retention import _month_distance, _month_key

def _refund_attention(refunds):
    unresolved = [row for row in refunds.get('audit', {}).get('rows', [])
                  if not (row.get('review') or {}).get('resolved')]
    return {'refundReviewGroups': len(unresolved),
            'overRefundGroups': sum(bool(row.get('overRefund')) for row in unresolved)}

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
    # 排除名单里的门店/商家可能仍以 0 值存在（白名单预置），无金额也无人次的实体不展示
    active_entities = {row["entity"] for row in current_year_entities
                       if (row.get("primary") or 0) != 0 or (row.get("count") or 0) != 0}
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
        if row["entity"] in active_entities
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
    yearly_rows = [row for row in yearly_rows
                   if row["period"] == latest_year and row["entity"] in active_entities]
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
