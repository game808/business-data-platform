"""负责人归属配置及看板源数据筛选。"""
import configuration_store

OWNERS = {
    'manager_topup': ('邱桂', '曾园'),
    'micro_topup': ('邱桂', '曾园', '张旭东', '张旭腾', '陈哲'),
}


def options():
    """负责人名单的唯一来源：看板筛选与配置中心都从这里取。"""
    return {kind: list(owners) for kind, owners in OWNERS.items()}


def validate(value):
    if not isinstance(value, dict) or set(value) - set(OWNERS):
        raise ValueError('负责人配置格式无效')
    result = {}
    for kind, owners in OWNERS.items():
        mapping = value.get(kind, {})
        if not isinstance(mapping, dict) or any(
            not isinstance(name, str) or not name.strip() or name != name.strip()
            or len(name) > 200 or owner not in owners
            for name, owner in mapping.items()
        ):
            raise ValueError('归属名称须为完整地市或渠道名称，负责人须从指定名单选择')
        result[kind] = dict(mapping)
    return result


def select_datasets(datasets, business_type, owner):
    if not owner:
        return datasets
    if business_type not in OWNERS or owner not in (*OWNERS[business_type], 'unassigned'):
        raise ValueError('负责人筛选无效')
    from dashboards import _dataset_mapping
    assignments = configuration_store.current()['settings'].get('ownerAssignments', {}).get(business_type, {})
    dimension = 'city' if business_type == 'manager_topup' else 'distributor'
    def row_owner(row, mapping):
        fields = mapping['fields'] if mapping else {}
        if business_type == 'manager_topup' and str(row.get(fields.get('manager')) or '').strip() == '刘述伟':
            return 'unassigned'
        return assignments.get(str(row.get(fields.get(dimension)) or '').strip(), 'unassigned')

    selected = []
    for dataset in datasets:
        mapping = _dataset_mapping(dataset)
        records = [row for row in dataset['records']
                   if row_owner(row, mapping) == owner]
        if records:
            selected.append({**dataset, 'records': records, 'rowCount': len(records)})
    return selected


def recognized_names():
    from business_inputs import _dataset_mapping
    from channel_filter import MIXED_TOPUP_TYPE, filter_channels
    from storage import get_dataset, list_datasets

    assignments = configuration_store.current()['settings'].get('ownerAssignments', {})
    names = {kind: set(assignments.get(kind, {})) for kind in OWNERS}
    for item in list_datasets(limit=None):
        if item.get('businessType') not in {*OWNERS, MIXED_TOPUP_TYPE, None}:
            continue
        dataset = get_dataset(item['datasetId'])
        mapping = _dataset_mapping(dataset) if dataset else None
        if not mapping:
            continue
        business_type = mapping['businessType']
        kind = 'micro_topup' if business_type == MIXED_TOPUP_TYPE else business_type
        if kind not in OWNERS:
            continue
        mapping = {**mapping, 'businessType': kind}
        records, _ = filter_channels(dataset['records'], mapping)
        column = mapping['fields'].get('city' if kind == 'manager_topup' else 'distributor')
        names[kind].update(str(row.get(column) or '').strip() for row in records)
    return {kind: sorted(values - {''}) for kind, values in names.items()}
