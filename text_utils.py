"""共享的文本归一工具：手机号、金额。

原来这些规则散在 dashboards（去重键）、refund_sync（退费匹配）、
settlement / rights_profit（金额校验）里各写一套，口径容易漂移。
这里只收敛「归一化」这一层，业务校验（例如金额必须非负、上限检查）
仍留在各自模块。
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

_NON_DIGITS = re.compile(r"\D")
_MOBILE = re.compile(r"1\d{10}")


def phone_digits(value) -> str:
    """去掉分隔符与 86 国家码，返回纯数字（不校验号段）。

    Excel 常把号码存成数字（13800000001.0），这里一并去掉小数尾巴。
    """
    text = str(value or "").strip()
    if text.endswith(".0"):
        text = text[:-2]
    digits = _NON_DIGITS.sub("", text)
    if len(digits) == 13 and digits.startswith("86"):
        digits = digits[2:]
    return digits


def phone_key(value) -> str | None:
    """严格手机号：11 位且以 1 开头；不符合返回 None。"""
    digits = phone_digits(value)
    return digits if _MOBILE.fullmatch(digits) else None


def decimal_amount(value) -> Decimal | None:
    """把 1234.5 / '1,234.50' / '30元' 解析成 Decimal；无法解析返回 None。

    只做解析，不做范围校验，四舍五入由调用方决定。
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value if value.is_finite() else None
    text = str(value).strip().replace(",", "")
    if text.endswith("元"):
        text = text[:-1].strip()
    if not text:
        return None
    try:
        amount = Decimal(text)
    except (InvalidOperation, ValueError):
        return None
    return amount if amount.is_finite() else None
