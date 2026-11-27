"""Pure one-to-one channel allocation; never mutates uploaded records."""
from __future__ import annotations

import re
from datetime import datetime
from analytics import parse_number
from refund_sync import phone_key
from business_inputs import _dataset_mapping
from business_rules import load_rules


def _unique_text(value) -> str:
    """统一 Excel 数字型编号与文本型编号，保留订单号中的有效标点。"""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip().casefold()


def _primary_order_id(value) -> str:
    """客户经理导出可能把充值订单号和微信订单号放在同一单元格，只取首个订单号。"""
    return re.split(r"[,，]", _unique_text(value), maxsplit=1)[0].strip().strip("'\"")


def _match_phone(value) -> str:
    return phone_key(str(value or "").strip().strip("'\"")) or ""


def _match_timestamp(value) -> datetime | None:
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text).replace(tzinfo=None)
    except ValueError:
        return None


def _match_amount(value) -> float | None:
    number = parse_number(value)
    return round(float(number), 4) if number is not None else None


def _manager_subchannel(city: str, manager: str, rule=None) -> str:
    rule = rule if rule is not None else load_rules()['changchuan']
    from channel_filter import manager_qinghai_channel
    channel = manager_qinghai_channel(city, manager)
    if channel:
        return channel
    if city in rule['directChannels']:
        return city
    return rule['leafChannel'] if manager == rule['leafManager'] else rule['managerChannel']


def _nearest_unique_manager_match(candidates: list[tuple], target: datetime,
                                  consumed: set[tuple], tolerance=None) -> tuple[str, tuple | None] | None:
    """选取尚未使用的最近客户经理明细，保证一条明细最多匹配一笔话费订单。"""
    tolerance = load_rules()['changchuan']['matchToleranceSeconds'] if tolerance is None else tolerance
    nearby = [candidate for candidate in candidates
              if (len(candidate) < 3 or candidate[2] not in consumed)
              and abs((candidate[0] - target).total_seconds()) <= tolerance]
    if not nearby:
        return None
    distance = min(abs((candidate[0] - target).total_seconds()) for candidate in nearby)
    nearest = [candidate for candidate in nearby
               if abs((candidate[0] - target).total_seconds()) == distance]
    channels = {candidate[1] for candidate in nearest}
    if len(channels) != 1:
        return None
    candidate = nearest[0]
    return candidate[1], candidate[2] if len(candidate) >= 3 else None


def _split_qinghai_changchuan(dataset: dict, manager_index: dict[str, dict]) -> tuple[dict, dict]:
    """按客户经理明细一对一拆分青海畅传，原始入库记录保持不变。"""
    from business_rules import rule_selector
    from analytics import parse_date
    select_rules = rule_selector()
    rule = select_rules()['changchuan']
    mapping = _dataset_mapping(dataset)
    if not mapping:
        return dataset, {"changchuanRows": 0, "changchuanMatchedRows": 0, "changchuanUnmatchedRows": 0}
    distributor_column = mapping["fields"].get("distributor")
    order_column = mapping["fields"].get("order_id")
    if not distributor_column or not order_column:
        return dataset, {"changchuanRows": 0, "changchuanMatchedRows": 0, "changchuanUnmatchedRows": 0}
    rows, total, matched, order_matched, phone_matched, fallback_matched, ambiguous, defaulted = [], 0, 0, 0, 0, 0, 0, 0
    structured_index = "orders" in manager_index
    order_index = manager_index.get("orders", {}) if structured_index else manager_index
    consumed = manager_index.setdefault("consumed", set()) if structured_index else set()
    business_date_column = mapping['dateColumn']
    temporal_rules = {}
    for source_index, row in enumerate(dataset["records"]):
        if select_rules.is_temporal:
            parsed_date = parse_date(row.get(business_date_column))
            rule = temporal_rules.get(parsed_date)
            if rule is None:
                rule = select_rules(parsed_date)['changchuan']
                temporal_rules[parsed_date] = rule
        original_channel = str(row.get(distributor_column) or "").strip()
        if original_channel != rule['distributor']:
            rows.append(row)
            continue
        total += 1
        row_phone_matched = False
        row_ambiguous = False
        manager_row = order_index.get(_primary_order_id(row.get(order_column)))
        manager_token = None
        if isinstance(manager_row, dict) and "channel" in manager_row:
            channel = manager_row["channel"]
            manager_token = manager_row.get("token")
            if manager_token in consumed:
                channel = None
        elif isinstance(manager_row, dict):
            channel = _manager_subchannel(manager_row.get("city", ""), manager_row.get("manager", ""), rule)
        else:
            channel = manager_row
        if channel:
            order_matched += 1
            if manager_token is not None:
                consumed.add(manager_token)
        elif structured_index:
            timestamp = _match_timestamp(row.get(mapping["dateColumn"]))
            amount = _match_amount(row.get(mapping["fields"].get("face_value")))
            phone = _match_phone(row.get(mapping["fields"].get("phone")))
            if timestamp is not None and amount is not None:
                fallback_key = (timestamp.date().isoformat(), amount)
                candidates = manager_index["phoneTimeAmount"].get((phone, *fallback_key), []) if phone else []
                match = _nearest_unique_manager_match(candidates, timestamp, consumed, rule['matchToleranceSeconds'])
                if match:
                    channel, manager_token = match
                    phone_matched += 1
                    row_phone_matched = True
                else:
                    match = _nearest_unique_manager_match(
                        manager_index["timeAmount"].get(fallback_key, []), timestamp, consumed, rule['matchToleranceSeconds']
                    )
                    if match:
                        channel, manager_token = match
                        fallback_matched += 1
                if channel:
                    if manager_token is not None:
                        consumed.add(manager_token)
                elif candidates or manager_index["timeAmount"].get(fallback_key):
                    row_ambiguous = True
            if row_ambiguous:
                ambiguous += 1
        if not channel:
            channel = rule['managerChannel']
            defaulted += 1
        elif (channel not in set(rule['phoneChannels']) | {rule['managerChannel'], '刘述伟', '青海金拇指', '终端公司'}
              and not channel.startswith('铁通')):
            channel = rule['managerChannel']
        rows.append({**row, distributor_column: channel, '__sourceRecord__':source_index+1})
        matched += 1
    return {**dataset, "records": rows, "rowCount": len(rows)}, {
        "changchuanRows": total,
        "changchuanMatchedRows": matched,
        "changchuanUnmatchedRows": total - matched,
        "changchuanOrderMatchedRows": order_matched,
        "changchuanPhoneMatchedRows": phone_matched,
        "changchuanFallbackMatchedRows": fallback_matched,
        "changchuanAmbiguousRows": ambiguous,
        "changchuanDefaultedRows": defaulted,
    }

