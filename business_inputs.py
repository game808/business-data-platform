"""Upload classification and stored column mapping; no HTTP or dashboard dependency."""
from __future__ import annotations

from analytics import infer_business_mapping, TOPUP_BUSINESS_TYPES
from channel_filter import MIXED_TOPUP_TYPE
MAPPING_VERSION = 4


def _filename_business_type(file_name: str) -> str | None:
    normalized = file_name.replace(" ", "").lower()
    if "退费" in normalized or "退款" in normalized:
        return "rights_refund"
    if "留存" in normalized:
        return "rights_retention"
    if "权益" in normalized:
        return "rights_product"
    if "客户经理" in normalized:
        return "manager_topup"
    if "青海话费" in normalized or ("青海" in normalized and "话费" in normalized):
        return "qinghai_topup"
    if "小额" in normalized or "话费" in normalized:
        return "micro_topup"
    if normalized.startswith("fw_"):
        return "rights_product"
    if normalized.startswith("bill"):
        return "micro_topup"
    return None


def _detect_upload_business_type(records: list[dict], file_name: str = "") -> tuple[str, dict]:
    """根据表头自动判断导入类型；话费明细统一按总表保存后再由渠道名单分流。"""
    candidates: list[tuple[str, dict]] = []
    filename_type = _filename_business_type(file_name)
    for business_type in ("rights_refund", "manager_topup"):
        mapping = infer_business_mapping(records, business_type)
        if mapping:
            candidates.append((business_type, mapping))

    retention_mapping = infer_business_mapping(records, "rights_retention")
    if retention_mapping:
        retention_fields = retention_mapping["fields"]
        aggregate_shape = all(retention_fields.get(key) for key in
                              ("cohort_month", "retention_month", "product", "retained_count"))
        # 仅含手机号的表必须通过文件名明确为“留存”，避免误把权益办理明细识别成留存。
        if aggregate_shape or filename_type == "rights_retention":
            candidates.append(("rights_retention", retention_mapping))

    topup_mapping = infer_business_mapping(records, "micro_topup")
    if topup_mapping:
        candidates.append((MIXED_TOPUP_TYPE, {**topup_mapping, "businessType": MIXED_TOPUP_TYPE}))

    rights_mapping = infer_business_mapping(records, "rights_product")
    if rights_mapping:
        if rights_mapping['fields'].get('status') and rights_mapping['fields'].get('distributor'):
            # A combined monthly workbook may contain “留存” in its filename.
            # Explicit product/channel/status columns define the mixed rights input.
            return 'rights_product', rights_mapping
        candidates.append(("rights_product", rights_mapping))

    # 如果整张表只有手机号等留存明细字段、又无法命中任何其他业务，也自动视为次月留存。
    if not candidates and retention_mapping and retention_mapping["fields"].get("phone"):
        candidates.append(("rights_retention", retention_mapping))

    if not candidates:
        raise ValueError(
            "无法根据表头识别业务类型。请检查是否包含日期及对应字段："
            "权益产品需产品和分销商；话费需分销商、金额、面值、进货渠道；"
            "客户经理需地市、客户经理和金额；手机号留存明细需文件名含“留存”并包含手机号。"
        )

    # 一般不会同时命中多个具体模型；若确实命中，文件名只用于消除歧义，绝不覆盖表头校验。
    if len(candidates) > 1 and filename_type:
        preferred = MIXED_TOPUP_TYPE if filename_type in TOPUP_BUSINESS_TYPES else filename_type
        for business_type, mapping in candidates:
            if business_type == preferred:
                return business_type, mapping

    # 具体业务字段优先于较宽松的权益产品字段；候选顺序即优先级。
    return candidates[0]


def _dataset_mapping(dataset: dict) -> dict | None:
    schema = dataset.get("schema") or {}
    preferred = schema.get("businessType") or _filename_business_type(dataset.get("fileName", ""))
    stored = schema.get("mapping") if schema.get("mappingVersion") == MAPPING_VERSION else None
    columns = set(dataset.get("records", [{}])[0]) if dataset.get("records") else set()
    if isinstance(stored, dict) and isinstance(stored.get("fields"), dict):
        referenced = [stored.get("dateColumn"), *stored["fields"].values()]
        if stored.get("dateColumn") and all(not column or column in columns for column in referenced):
            mapping = {**stored, "fields": dict(stored["fields"])}
            if preferred:
                mapping["businessType"] = preferred
            if preferred == "qinghai_topup" and mapping["fields"].get("face_value"):
                mapping["fields"]["amount"] = mapping["fields"]["face_value"]
            return mapping
    if preferred == MIXED_TOPUP_TYPE:
        mapping = infer_business_mapping(dataset["records"], "micro_topup")
        return {**mapping, "businessType": MIXED_TOPUP_TYPE} if mapping else None
    return infer_business_mapping(dataset["records"], preferred)

