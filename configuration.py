"""Configuration center application service; calculation code consumes the same values."""
import copy
import json
import business_rules
import channel_filter
import configuration_store
import owner_assignments


def view(month=None):
    if month:
        from datetime import date
        try:
            if len(month) != 7: raise ValueError()
            date.fromisoformat(month + '-01')
        except (ValueError, TypeError): raise ValueError('规则生效月份无效')
    latest = configuration_store.current()
    current = configuration_store.for_date(month + '-01') if month else latest
    settings = current['settings']
    return {**current, 'version': latest['version'], 'baseVersion': current['version'], 'editingMonth': month, 'settings': {'rules': business_rules.effective_rules(settings.get('rules')),
                                  'ownerAssignments': latest['settings'].get('ownerAssignments', {}),
                                  'whitelist': {**(settings.get('whitelist') or json.loads(channel_filter.WHITELIST_PATH.read_text(encoding='utf-8'))), 'microExcludedDistributors': channel_filter.micro_exclusion_names(settings.get('whitelist') or {}), 'microExclusionVersion': channel_filter.MICRO_EXCLUSION_VERSION, 'excludedChannels': (settings.get('whitelist') or {}).get('excludedChannels', json.loads(channel_filter.WHITELIST_PATH.read_text(encoding='utf-8')).get('excludedChannels', []))}},
            'ownerOptions': owner_assignments.options(),
            'ownerCandidates': owner_assignments.recognized_names(),
            'history': configuration_store.history()}



def _merge_changes(before, after, target):
    if isinstance(before, dict) and isinstance(after, dict) and isinstance(target, dict):
        result = copy.deepcopy(target)
        for key in before.keys() | after.keys():
            if key not in after:
                result.pop(key, None)
            elif key not in before:
                result[key] = copy.deepcopy(after[key])
            elif before[key] != after[key]:
                result[key] = _merge_changes(before[key], after[key], target.get(key))
        return result
    return copy.deepcopy(after)


def _validate_settings(settings):
    try:
        rules = business_rules.effective_rules(settings['rules'])
        whitelist = settings['whitelist']
        if not isinstance(whitelist, dict):
            raise ValueError('名单格式无效')
        excluded = whitelist.get('excludedChannels', [])
        if not isinstance(excluded, list) or len(set(excluded)) != len(excluded) or any(not isinstance(n,str) or not n.strip() or n != n.strip() for n in excluded):
            raise ValueError('排除统计渠道必须填写不重复的完整名称')
        micro_excluded = whitelist.get('microExcludedDistributors', list(channel_filter.MICRO_EXCLUDED_DISTRIBUTORS))
        if (not isinstance(micro_excluded, list)
                or any(not isinstance(name, str) or not name.strip() or name != name.strip() for name in micro_excluded)
                or len(micro_excluded) != len(set(micro_excluded))):
            raise ValueError('小额话费排除名单必须填写不重复的完整名称')
        version = whitelist.get('microExclusionVersion', 1)
        if type(version) is not int or not 1 <= version <= channel_filter.MICRO_EXCLUSION_VERSION:
            raise ValueError('小额话费排除名单版本无效')
        whitelist['microExcludedDistributors'] = channel_filter.micro_exclusion_names({**whitelist, 'microExcludedDistributors': micro_excluded})
        whitelist['microExclusionVersion'] = channel_filter.MICRO_EXCLUSION_VERSION
        aliases = whitelist.get('aliases', {})
        if not isinstance(aliases, dict):
            raise ValueError('名称映射格式无效')
        for kind in ('rights_product', 'micro_topup', 'qinghai_topup', 'manager_topup'):
            names = whitelist[kind]
            if (not isinstance(names, list) or not names or
                    any(not isinstance(n, str) or not n.strip() or len(n) > 200 or n != n.strip() for n in names)
                    or len(names) != len(set(names))):
                raise ValueError('白名单不能为空，且名称不能重复或包含首尾空格')
            mapping = aliases.get(kind, {})
            if not isinstance(mapping, dict) or any(not isinstance(k, str) or not k.strip() or v not in names for k, v in mapping.items()):
                raise ValueError('名称映射的目标必须在对应名单中；删除名单前请先调整名称映射')
        settings = {'rules': rules, 'whitelist': whitelist,
                    'ownerAssignments': owner_assignments.validate(settings.get('ownerAssignments', {}))}
        json.dumps(settings, allow_nan=False)
    except (KeyError, TypeError) as exc:
        raise ValueError('配置字段缺失或格式错误，请重新载入') from exc
    return settings


def save(request):
    if not isinstance(request, dict) or not isinstance(request.get('settings'), dict):
        raise ValueError('配置内容无效')
    note = request.get('note', '')
    if not isinstance(note, str) or not note.strip() or len(note) > 1000:
        raise ValueError('请填写修改说明（最多1000字）')
    settings = copy.deepcopy(request['settings'])
    settings = _validate_settings(settings)
    effective = request.get('effectiveFrom', '')
    if not isinstance(effective,str): raise ValueError('规则生效月份无效')
    if effective:
        from datetime import date
        if not isinstance(effective, str) or len(effective) != 7:
            raise ValueError('请选择规则生效月份')
        try: date.fromisoformat(effective+'-01')
        except ValueError as exc: raise ValueError('规则生效月份无效') from exc
        effective += '-01'
    if effective:
        month = effective[:7]
        target = view(month)
        latest = view()
        if request.get('version') != latest['version']:
            raise ValueError('配置已被其他窗口修改，请重新载入后再保存')
        if 'baseVersion' in request:
            if request.get('editingMonth') != month or request['baseVersion'] != target['baseVersion']:
                raise ValueError('生效月份的配置已变化，请重新载入后再保存')
            baseline = target['settings']
        else:
            baseline = latest['settings']
        settings = _merge_changes(baseline, settings, target['settings'])
        settings = _validate_settings(settings)
    configuration_store.save(settings, request.get('version'), note.strip(), effective)
    return view(effective[:7] if effective else None)
