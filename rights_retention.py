"""Rights retention observation matching and cohort computation."""
from __future__ import annotations

from collections import defaultdict
import re
from analytics import (excluded_rights_product, normalize_rights_product,
                       parse_date, parse_number, infer_business_mapping)
from refund_sync import phone_key
from business_inputs import _dataset_mapping


def _month_key(value) -> str | None:
    parsed = parse_date(value)
    return f'{parsed.year:04d}-{parsed.month:02d}' if parsed else None


def _month_distance(start: str, end: str) -> int:
    start_year, start_month = map(int, start.split("-"))
    end_year, end_month = map(int, end.split("-"))
    return (end_year - start_year) * 12 + end_month - start_month


def _shift_month(month: str, offset: int) -> str:
    year, number = map(int, month.split("-"))
    absolute = year * 12 + number - 1 + offset
    return f"{absolute // 12:04d}-{absolute % 12 + 1:02d}"


def _build_rights_retention(datasets: list[dict], rights_dashboard: dict) -> dict:
    """按手机号匹配次月留存，同时兼容旧版产品汇总留存文件。"""
    display_year = str(rights_dashboard.get("displayYear") or rights_dashboard["daily"]["latestPeriod"][:4])
    base_counts = {
        (row["period"], row["entity"]): float(row.get("primary") or 0)
        for row in rights_dashboard.get("entityMonthlyRows", [])
        if row["period"].startswith(display_year + "-") and (row.get("primary") or 0) > 0
    }
    aggregate_observations: dict[tuple[str, str, str], float] = {}
    phone_observations: dict[tuple[str, str, str], set[str]] = defaultdict(set)
    fallback_bases: dict[tuple[str, str], float] = {}
    valid_rows = invalid_rows = 0
    source_files = []
    source_sheets = []

    booking_index = defaultdict(set)
    booking_candidates: dict[str, list[tuple[str, str]]] = defaultdict(list)
    ambiguous_booking_keys: set[tuple[str, str]] = set()
    for dataset in datasets:
        mapping = _dataset_mapping(dataset)
        if not mapping or mapping["businessType"] != "rights_product":
            continue
        fields = mapping["fields"]
        phone_column = fields.get("phone")
        if not phone_column:
            continue
        for row in dataset["records"]:
            cohort = _month_key(row.get(mapping["dateColumn"]))
            raw_product = row.get(fields.get("product"))
            if excluded_rights_product(raw_product):
                continue
            product = normalize_rights_product(str(raw_product or "").strip())
            phone = phone_key(row.get(phone_column))
            if not cohort or not product or not phone:
                continue
            key = (cohort, phone)
            if product in booking_index[key]:
                continue
            booking_index[key].add(product)
            if len(booking_index[key]) > 1:
                ambiguous_booking_keys.add(key)
            booking_candidates[phone].append((cohort, product))
    for phone in booking_candidates:
        booking_candidates[phone].sort(reverse=True)

    quality = {
        "validRows": 0, "invalidRows": 0, "unmatchedBaseRows": 0,
        "phoneDetailRows": 0, "matchedPhoneRows": 0, "duplicatePhoneRows": 0,
        "missingPhoneRows": 0, "unmatchedPhoneRows": 0, "ambiguousPhoneRows": 0,
        "inferredCohortRows": 0, "productMismatchRows": 0,
        "basePhoneConflictRows": len(ambiguous_booking_keys),
        "monthConflictRows": 0,
        "monthConflictSamples": [],
    }

    for dataset in datasets:
        mapping = _dataset_mapping(dataset)
        if not mapping or mapping["businessType"] != "rights_retention":
            continue
        source_files.append(dataset["fileName"])
        sheet_groups: dict[str, list[dict]] = defaultdict(list)
        for row in dataset["records"]:
            sheet_groups[str(row.get("__工作表__") or "")].append(row)
        source_sheets.extend(name for name in sheet_groups if name)
        for sheet_records in sheet_groups.values():
            sheet_mapping = infer_business_mapping(sheet_records, "rights_retention")
            if not sheet_mapping:
                quality["invalidRows"] += len(sheet_records)
                continue
            fields = sheet_mapping["fields"]
            for row in sheet_records:
                if row.get('__retentionIssue__'):
                    quality['invalidRows'] += 1
                    quality['phoneDetailRows'] += 1
                    quality['monthConflictRows'] += 1
                    if len(quality['monthConflictSamples']) < 20:
                        quality['monthConflictSamples'].append({'fileName': dataset.get('fileName', ''), **row['__retentionIssue__']})
                    continue
                phone_column = fields.get("phone")
                if phone_column:
                    quality["phoneDetailRows"] += 1
                    phone = phone_key(row.get(phone_column))
                    if not phone:
                        quality["missingPhoneRows"] += 1
                        quality["invalidRows"] += 1
                        continue
                    cohort = _month_key(row.get(fields.get("cohort_month"))) if fields.get("cohort_month") else None
                    observed = _month_key(row.get(fields.get("retention_month"))) if fields.get("retention_month") else None
                    supplied_product = normalize_rights_product(str(row.get(fields.get('product')) or '').strip()) if fields.get('product') else ''
                    prior_match = bool((dataset.get('schema') or {}).get('matchPriorBookings'))
                    if prior_match and not cohort and observed:
                        candidates = sorted({(m, p) for m, p in booking_candidates.get(phone, [])
                            if p == supplied_product and 1 <= _month_distance(m, observed) <= 12}, reverse=True)
                        if not candidates:
                            quality['unmatchedPhoneRows'] += 1
                            quality['invalidRows'] += 1
                            continue
                        cohort = candidates[0][0]
                        quality['inferredCohortRows'] += 1
                    if not observed:
                        observed = (dataset.get('schema') or {}).get('retentionMonth')
                    if not observed:
                        filename = dataset.get('fileName', '')
                        full_month = re.search(r'(20\d{2})[年.\-_/ ]+(0?[1-9]|1[0-2])(?:月|\D|$)', filename)
                        short_month = re.search(r'(?<!\d)(0?[1-9]|1[0-2])月', filename)
                        if full_month:
                            observed = f'{full_month[1]}-{int(full_month[2]):02d}'
                        elif short_month:
                            possible = {_shift_month(c, step) for c, item_product in booking_candidates.get(phone, [])
                                        if not supplied_product or item_product == supplied_product
                                        for step in range(1, 13)
                                        if int(_shift_month(c, step)[5:]) == int(short_month[1])}
                            if cohort:
                                possible = {_shift_month(cohort, step) for step in range(1, 13)
                                            if int(_shift_month(cohort, step)[5:]) == int(short_month[1])}
                            if not cohort:
                                in_display_year = {month for month in possible if month.startswith(display_year + '-')}
                                if in_display_year:
                                    possible = in_display_year
                            if len(possible) == 1:
                                observed = next(iter(possible))
                            else:
                                quality['invalidRows'] += 1
                                quality['unmatchedPhoneRows'] += 1
                                continue
                    if not cohort and observed:
                        candidates = sorted({(m, p) for m, p in booking_candidates.get(phone, [])
                            if (not supplied_product or p == supplied_product) and 1 <= _month_distance(m, observed) <= 12}, reverse=True)
                        if not candidates:
                            quality['unmatchedPhoneRows'] += 1
                            quality['invalidRows'] += 1
                            continue
                        cohort = candidates[0][0]
                        quality['inferredCohortRows'] += 1
                    if cohort and not observed:
                        observed = _shift_month(cohort, 1)
                    if not cohort:
                        candidates = booking_candidates.get(phone, [])
                        if len(candidates) == 1:
                            cohort = candidates[0][0]
                            observed = _shift_month(cohort, 1)
                            quality["inferredCohortRows"] += 1
                        else:
                            quality["unmatchedPhoneRows"] += 1
                            quality["invalidRows"] += 1
                            continue
                    if not cohort or not observed or not 1 <= _month_distance(cohort, observed) <= 12:
                        quality["invalidRows"] += 1
                        continue
                    booking_key = (cohort, phone)
                    supplied_product = str(row.get(fields.get("product")) or "").strip() if fields.get("product") else ""
                    choices = booking_index.get(booking_key, set())
                    if len(choices) > 1 and supplied_product not in choices:
                        quality["ambiguousPhoneRows"] += 1
                        quality["invalidRows"] += 1
                        continue
                    product = supplied_product if supplied_product in choices else next(iter(choices), None)
                    if not product:
                        quality["unmatchedPhoneRows"] += 1
                        quality["invalidRows"] += 1
                        continue
                    if supplied_product and supplied_product != product:
                        quality["productMismatchRows"] += 1
                        quality["invalidRows"] += 1
                        continue
                    observation_key = (cohort, product, observed)
                    if phone in phone_observations[observation_key]:
                        quality["duplicatePhoneRows"] += 1
                        continue
                    phone_observations[observation_key].add(phone)
                    quality["matchedPhoneRows"] += 1
                    quality["validRows"] += 1
                    continue

                cohort = _month_key(row.get(fields["cohort_month"]))
                observed = _month_key(row.get(fields["retention_month"]))
                raw_product = row.get(fields["product"])
                if excluded_rights_product(raw_product):
                    quality["invalidRows"] += 1
                    continue
                product = normalize_rights_product(str(raw_product or "").strip())
                retained = parse_number(row.get(fields["retained_count"]))
                stage = _month_distance(cohort, observed) if cohort and observed else 0
                if (not cohort or not observed or not product or retained is None or
                        retained < 0 or not retained.is_integer() or not 1 <= stage <= 12):
                    quality["invalidRows"] += 1
                    continue
                supplied_base = parse_number(row.get(fields.get('base_count'))) if fields.get('base_count') else None
                known_base = base_counts.get((cohort, product), supplied_base)
                if known_base is not None and retained > known_base:
                    quality['invalidRows'] += 1
                    continue
                key = (cohort, product, observed)
                if key not in aggregate_observations:
                    aggregate_observations[key] = retained
                base_column = fields.get("base_count")
                supplied_base = parse_number(row.get(base_column)) if base_column else None
                if supplied_base is not None and supplied_base >= 0:
                    fallback_bases.setdefault((cohort, product), supplied_base)
                quality["validRows"] += 1

    observations = dict(aggregate_observations)
    observations.update({key: float(len(phones)) for key, phones in phone_observations.items()})
    cohort_keys = set(base_counts) | {key[:2] for key in observations if key[0].startswith(display_year + "-")}
    rows = []
    unmatched = 0
    for cohort, product in cohort_keys:
        if not cohort.startswith(display_year + "-"):
            continue
        base = base_counts.get((cohort, product), fallback_bases.get((cohort, product)))
        if base is None:
            unmatched += 1
        stages = {}
        # T1 = 办理当月（原始办理，恒为基数本身）；T2 = 办理后第 1 个月，以此类推。
        if base is not None:
            stages["T1"] = {
                "retainedCount": base,
                "retentionRate": 1.0,
                "retentionMonth": cohort,
            }
        for (item_cohort, item_product, observed), retained in observations.items():
            if item_cohort != cohort or item_product != product:
                continue
            stage = _month_distance(cohort, observed)
            stages[f"T{stage + 1}"] = {
                "retainedCount": retained,
                "retentionRate": retained / base if base not in (None, 0) else None,
                "retentionMonth": observed,
            }
        rows.append({"cohortMonth": cohort, "product": product, "baseCount": base, "stages": stages})
    rows.sort(key=lambda row: (row["cohortMonth"], row["baseCount"] or 0, row["product"]), reverse=True)
    quality["unmatchedBaseRows"] = unmatched
    return {
        "definition": "新增按办理时间归月；留存按同产品、同手机号向前匹配最近一次新增月份，支持T1—T12。T1 为办理当月（即原始办理量本身），T2 为办理后第 1 个月，依次类推。留存行的时间为观察时间，不计入新增。留存率＝已匹配留存量÷对应月份原办理量；未匹配记录单独列示。",
        "rows": rows,
        "products": sorted({row["product"] for row in rows}),
        "sourceFiles": list(dict.fromkeys(source_files)),
        "sourceSheets": list(dict.fromkeys(source_sheets)),
        "quality": quality,
    }



def rights_billing_counts(cohorts, month):
    """Actual upstream billable users, separate from downstream acquisition orders."""
    result = {}
    for row in cohorts:
        cohort, product = row['cohortMonth'], row['product']
        if cohort > month:
            continue
        item = result.setdefault(product, {'newCount': 0, 'retainedCount': 0, 'pendingCohorts': []})
        age = _month_distance(cohort, month)
        if age >= (6 if '上海' in product else 12):
            continue
        if age == 0:
            count = row.get('baseCount')
            if count is None:
                item['pendingCohorts'].append(cohort)
            else:
                item['newCount'] += int(count)
        else:
            observed = next((stage for stage in row.get('stages', {}).values() if stage['retentionMonth'] == month), None)
            if observed is None or observed.get('retainedCount') is None:
                item['pendingCohorts'].append(cohort)
            else:
                item['retainedCount'] += int(observed['retainedCount'])
    for item in result.values():
        item['billableCount'] = None if item['pendingCohorts'] else item['newCount'] + item['retainedCount']
    return result
