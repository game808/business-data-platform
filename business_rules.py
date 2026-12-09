"""Validated local rules. File changes invalidate derived caches, never saved ledgers."""
import copy
import hashlib
import json
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import lru_cache

from app_paths import resource_path
import configuration_store
RULES_PATH = resource_path('business_rules.json')



@lru_cache(maxsize=8)
def _validated(payload):
    try:
        data = json.loads(payload)
        keywords = data['purchaseChannelKeywords']['qinghai_topup']
        if (not isinstance(keywords, list) or not keywords or
                any(not isinstance(word, str) or not re.sub(r'[\s（）()]', '', word) for word in keywords)):
            raise ValueError('进货渠道关键字必须是非空字符串列表')
        exclusions = data['managerExclusions']
        assert isinstance(exclusions, list)
        for item in exclusions:
            assert isinstance(item['name'], str) and item['name'].strip()
            date.fromisoformat(item['effective'])
        store_keywords = data.get('managerStoreKeywords') or []
        assert isinstance(store_keywords, list)
        for keyword in store_keywords:
            assert isinstance(keyword, str) and keyword.strip() and keyword == keyword.strip()
        rule = data['changchuan']
        for field in ('distributor', 'managerChannel', 'leafManager', 'leafChannel'):
            assert isinstance(rule[field], str) and rule[field].strip()
        for field in ('directChannels', 'phoneChannels'):
            assert isinstance(rule[field], list) and rule[field]
            assert all(isinstance(v, str) and v.strip() for v in rule[field])
        assert set(rule['directChannels']) <= set(rule['phoneChannels'])
        assert rule['leafChannel'] in rule['phoneChannels']
        assert type(rule['matchToleranceSeconds']) is int and 0 <= rule['matchToleranceSeconds'] <= 60
        products = data.get('rightsProducts') or {}
        assert isinstance(products, dict)
        for field in ('sheetNames', 'aliases'):
            mapping = products.get(field) or {}
            assert isinstance(mapping, dict)
            assert all(isinstance(k, str) and k.strip() and isinstance(v, str) and v.strip() for k, v in mapping.items())
        for field in ('canonical', 'excluded'):
            values = products.get(field) or []
            assert isinstance(values, list) and all(isinstance(v, str) and v.strip() for v in values)
        aliases = data.get('channelAliases') or {}
        assert isinstance(aliases, dict)
        for alias, canonical in aliases.items():
            assert isinstance(alias, str) and alias.strip() and isinstance(canonical, str) and canonical.strip()
            assert alias != canonical and len(alias) <= 200 and len(canonical) <= 200
        assert type(data).__name__ == 'dict'
        values = list(aliases.values())
        assert all(canonical not in aliases for canonical in values), '渠道别名不能链式指向另一个别名'
        assert isinstance(data['upstreamPrices'], dict) and data['upstreamPrices']
        for region, amount in data['upstreamPrices'].items():
            assert isinstance(region, str) and region.strip() and isinstance(amount, str)
            value = Decimal(amount)
            assert value.is_finite() and value >= 0 and value == value.quantize(Decimal('.01'))
        return data
    except (KeyError, TypeError, ValueError, AssertionError, InvalidOperation) as exc:
        raise ValueError('business_rules.json 业务规则配置无效，请检查后重试') from exc


_rights_config_cache: dict = {}
_RIGHTS_CONFIG_TTL_SECONDS = 5.0


def reset_rights_product_config():
    """配置保存或测试打桩后调用，立即失效缓存。"""
    _rights_config_cache.clear()


def rights_product_config():
    """权益产品映射（表名、正式名、排除名单、写法别名）。

    这个函数在逐行处理时会被高频调用（40 万行 × 2 次），因此缓存不能用
    「读一次 configuration_store 版本号」做判据——那本身就是一次数据库查询。
    改为内存缓存 + 5 秒 TTL：配置保存后最多 5 秒内生效，代价可忽略。
    """
    import time
    cached = _rights_config_cache
    if cached.get('value') is not None and time.monotonic() - cached.get('at', 0.0) < _RIGHTS_CONFIG_TTL_SECONDS:
        return cached['value']
    products = effective_rules().get('rightsProducts') or {}
    value = {
        'sheetNames': products.get('sheetNames') or {},
        'canonical': tuple(products.get('canonical') or ()),
        'excluded': frozenset(products.get('excluded') or ()),
        'aliases': products.get('aliases') or {},
    }
    _rights_config_cache.clear()
    _rights_config_cache.update({'at': time.monotonic(), 'value': value})
    return value


def load_rules(business_date=None):
    current = configuration_store.for_date(business_date) if business_date is not None else configuration_store.current()
    return effective_rules(current['settings'].get('rules'))


def effective_rules(override=None):
    data = copy.deepcopy(_validated(RULES_PATH.read_bytes()))
    if override is not None:
        data.update(copy.deepcopy(override))
    _validated(json.dumps(data, ensure_ascii=False).encode())
    validate_calculation(data)
    return data


def validate_calculation(data):
    def names(values):
        if not isinstance(values, list) or any(not isinstance(v, str) or not v.strip() or len(v) > 200 for v in values):
            raise ValueError('名单必须填写非空名称')
        if len(values) != len(set(values)):
            raise ValueError('名单中存在重复名称')
    names(data['managerWhitelist'])
    profit = data['profitRules']
    names(profit['directDistributors'])
    names(profit['directChannelKeywords'])
    names(profit.get('profitExcludedDistributors') or [])
    if type(profit['qinghaiExempt']) is not bool:
        raise ValueError('青海渠道利润规则无效')
    try:
        rate = Decimal(str(profit['deductionRate']))
        if not rate.is_finite() or not 0 <= rate <= 1:
            raise ValueError()
        amounts = data['qinghaiAmounts']
        sources = {'face_value', 'sales_price', 'raw_amount'}
        if amounts['defaultSource'] not in sources or not isinstance(amounts['distributors'], list):
            raise ValueError()
        seen = set()
        for row in amounts['distributors']:
            name = row['distributor']
            names([name])
            if name in seen or row['source'] not in sources:
                raise ValueError()
            seen.add(name)
            factor = Decimal(str(row['multiplier']))
            if not factor.is_finite() or not 0 <= factor <= 100:
                raise ValueError()
    except (KeyError, TypeError, InvalidOperation, ValueError) as exc:
        raise ValueError('扣费比例应为0–100%；青海金额规则须填写唯一分销商、有效取数口径及0–100倍系数') from exc


def rules_revision(business_date=None):
    value = load_rules(business_date) if business_date is not None else [load_rules(), configuration_store.Timeline().rows]
    payload = json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(payload).hexdigest()


def manager_excluded(name, business_date, rules=None):
    """客户经理排除：名单项为关键字，名称完全相等或包含该关键字即排除（如「示例门店甲」含「示例门店」）。"""
    rules = rules if rules is not None else load_rules()
    text = str(name or '').strip()
    if not text:
        return False
    if bool(rules.get('managerWhitelist')) and text not in rules['managerWhitelist']:
        return True
    for item in rules['managerExclusions']:
        keyword = str(item['name']).strip()
        if business_date is not None and business_date < date.fromisoformat(item['effective']):
            continue
        if keyword and (text == keyword or keyword in text):
            return True
    return False


def matches_purchase_channel(value, keywords):
    return _matches_purchase_channel(str(value or ''),tuple(keywords))


@lru_cache(maxsize=4096)
def _matches_purchase_channel(value,keywords):
    normalized = re.sub(r'[\s（）()]', '', value).casefold()
    return bool(keywords) and all(re.sub(r'[\s（）()]', '', word).casefold() in normalized for word in keywords)


def rule_selector():
    timeline = configuration_store.Timeline()
    cache = {}
    def select(day=None):
        snapshot = timeline.at(day)
        version = snapshot['version']
        if version not in cache:
            cache[version] = effective_rules(snapshot['settings'].get('rules'))
        return cache[version]
    select.version = lambda day: timeline.at(day)['version']
    select.is_temporal = any(row['effectiveFrom'] for row in timeline.rows)
    return select
