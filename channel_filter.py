"""固定业务范围名单：只过滤统计输入，永不改写原始上传记录。"""
import json
import hashlib
import configuration_store
from pathlib import Path


from app_paths import resource_path
WHITELIST_PATH = resource_path("channel_whitelist.json")
MICRO_EXCLUDED_DISTRIBUTORS = (
    "海萍燕流量", "北京中益", "南京欣网", "海萍燕2", "山东博纳", "顺丰小哥端", "号卡在线",
    "2026-08-21 16:38:29", "杭州向上流量B", "内部测试账号", "杭州向上流量A",
    "河北美成四川联通.成都电信.江西电信",
)
MIXED_TOPUP_TYPE = "topup_total"
FILTERED_TYPES = {"rights_product", "micro_topup", "qinghai_topup", "manager_topup", MIXED_TOPUP_TYPE}


def load_whitelist(path=None):
    return configuration_store.current()['settings'].get('whitelist') or json.loads((path or WHITELIST_PATH).read_text(encoding='utf-8'))


def whitelist_revision(path=None):
    override = configuration_store.current()['settings'].get('whitelist')
    payload = json.dumps([json.loads((path or WHITELIST_PATH).read_text(encoding="utf-8")), override, configuration_store.Timeline().rows], sort_keys=True, ensure_ascii=False).encode() if override is not None or configuration_store.Timeline().rows else (path or WHITELIST_PATH).read_bytes()
    return hashlib.sha256(payload).hexdigest()


def filter_channels(records, mapping, track_source=False):
    business_type = mapping["businessType"] if mapping else None
    if business_type not in FILTERED_TYPES:
        return records, {"enabled": False, "excludedRows": 0}
    import configuration_store
    from analytics import parse_date
    timeline = configuration_store.Timeline()
    default_config = json.loads(WHITELIST_PATH.read_text(encoding='utf-8'))
    config = load_whitelist()
    types = ("micro_topup", "qinghai_topup") if business_type == MIXED_TOPUP_TYPE else (business_type,)
    allowed = set()
    aliases = {}
    for kind in types:
        names = config.get(kind)
        if not isinstance(names, list) or not names or not all(isinstance(name, str) and name.strip() for name in names):
            raise ValueError("渠道白名单配置缺失或无效，请检查 channel_whitelist.json")
        allowed.update(name.strip() for name in names)
        business_aliases = config.get("aliases", {}).get(kind, {})
        if not isinstance(business_aliases, dict) or any(
            not isinstance(alias, str) or not alias.strip() or target not in names
            for alias, target in business_aliases.items()
        ):
            raise ValueError("渠道别名配置无效，请检查 channel_whitelist.json")
        aliases.update(business_aliases)
    dimension_key = "city" if business_type == "manager_topup" else "distributor"
    scope_label = "固定统计范围" if business_type == "manager_topup" else "固定渠道白名单"
    include_unlisted = business_type in {"qinghai_topup", "rights_product", "micro_topup", "manager_topup"}
    if business_type in {'micro_topup', 'manager_topup'}:
        scope_label = '全部地市' if business_type == 'manager_topup' else '全部渠道'
    if business_type == 'rights_product':
        scope_label = '全部权益渠道（仅统一名称）'
    column = mapping["fields"].get(dimension_key)
    if not column:
        raise ValueError(f"未识别到{'地市' if dimension_key == 'city' else '分销商'}字段，无法按{scope_label}统计")
    kept = []
    unlisted_included = 0
    scope_versions = {}
    for source_index, row in enumerate(records):
        snapshot = timeline.at(parse_date(row.get(mapping.get('dateColumn'))))
        v = snapshot['version']
        if v not in scope_versions:
            source = snapshot['settings'].get('whitelist') or default_config
            excluded_names = source.get('excludedChannels', default_config.get('excludedChannels', []))
            if not isinstance(excluded_names, list) or any(not isinstance(n, str) or not n.strip() for n in excluded_names):
                raise ValueError('排除统计渠道配置无效')
            scope_versions[v] = (set(n.strip() for kind in types for n in source[kind]),
                                 {alias:target for kind in types for alias,target in source.get('aliases',{}).get(kind,{}).items()}, set(excluded_names))
        allowed, aliases, excluded_names = scope_versions[v]
        if business_type == 'micro_topup':
            source = snapshot['settings'].get('whitelist') or default_config
            micro_excluded = source.get('microExcludedDistributors', MICRO_EXCLUDED_DISTRIBUTORS)
        else:
            micro_excluded = ()
        name = str(row.get(column) or "").strip()
        canonical = aliases.get(name, name)
        if name in micro_excluded or canonical in micro_excluded:
            continue
        if business_type not in {'micro_topup', 'manager_topup'} and (name in excluded_names or canonical in excluded_names):
            continue
        if canonical in allowed or include_unlisted:
            kept.append({**row, column: canonical, **({'__sourceRecord__':source_index+1} if track_source else {})} if name in aliases else row)
            if canonical not in allowed:
                unlisted_included += 1
    missing = sum(not str(row.get(column) or "").strip() for row in records)
    excluded = len(records) - len(kept)
    return kept, {"enabled": business_type != 'rights_product', "channelCount": len(allowed), "excludedRows": excluded,
                  "includesAllChannels": business_type in {'rights_product', 'micro_topup', 'manager_topup'},
                  "missingChannelRows": missing, "unlistedChannelRows": max(0, excluded - missing),
                  "unlistedIncludedRows": unlisted_included,
                  "scopeLabel": scope_label, "dimensionLabel": "地市/特殊项" if dimension_key == "city" else "渠道"}
