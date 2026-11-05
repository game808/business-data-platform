from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from datetime import datetime
from typing import Any


def _rate_text(value: float | None) -> str:
    if value is None:
        return "暂无可比基期"
    return f"{'增长' if value >= 0 else '下降'} {abs(value) * 100:.2f}%"


def build_local_summary(dashboard: dict[str, Any]) -> dict[str, Any]:
    business_type = dashboard["businessType"]
    label = {"rights_product": "权益产品", "micro_topup": "小额话费", "qinghai_topup": "青海话费", "manager_topup": "客户经理话费"}[business_type]
    daily = dashboard["daily"]
    monthly = dashboard["monthly"]
    count_mode = business_type == "rights_product"
    daily_value = daily.get("count" if count_mode else "amount", 0)
    monthly_value = monthly.get("count" if count_mode else "amount", 0)
    unit = "笔" if count_mode else "元"
    period_rate = daily.get("amountPeriodRate")
    yoy_rate = daily.get("amountYoyRate")
    comparison_text = "" if count_mode else f"当天环比{_rate_text(period_rate)}，同比{_rate_text(yoy_rate)}。"
    text = (
        f"{label}最新业务日为 {daily['latestPeriod']}，当天累计 {daily_value:,.2f} {unit}；"
        f"{monthly['latestPeriod']} 月累计 {monthly_value:,.2f} {unit}。"
        + (
            f"当天利润 {daily.get('profit'):,.2f} 元，当月累计利润 {monthly.get('profit'):,.2f} 元。"
            if business_type == "micro_topup" and daily.get("profit") is not None and monthly.get("profit") is not None
            else ("利润数据缺少销售价、进货价或已定义进货渠道，暂不能完整计算。" if business_type == "micro_topup" else "")
        )
        + comparison_text
    )
    return {"mode": "local", "text": text, "generatedAt": datetime.now().isoformat(timespec="seconds")}


def generate_ai_summary(dashboard: dict[str, Any]) -> dict[str, Any]:
    local = build_local_summary(dashboard)
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        return {**local, "aiConfigured": False}

    safe_metrics = {
        "businessType": dashboard["businessType"],
        "daily": dashboard["daily"],
        "monthly": dashboard["monthly"],
        "yearly": dashboard["yearly"],
        "quality": dashboard.get("quality", {}),
    }
    if dashboard["businessType"] == "rights_product":
        safe_metrics = {
            **safe_metrics,
            "daily": {"latestPeriod": dashboard["daily"].get("latestPeriod"), "count": dashboard["daily"].get("count", 0)},
            "monthly": {"latestPeriod": dashboard["monthly"].get("latestPeriod"), "count": dashboard["monthly"].get("count", 0)},
            "yearly": [{"period": row.get("period"), "count": row.get("count", 0)} for row in dashboard["yearly"]],
        }
    elif dashboard["businessType"] == "qinghai_topup":
        safe_metrics = {
            **safe_metrics,
            "daily": {key: value for key, value in dashboard["daily"].items() if "profit" not in key.lower()},
            "monthly": {key: value for key, value in dashboard["monthly"].items() if "profit" not in key.lower()},
            "yearly": {key: value for key, value in dashboard["yearly"].items() if "profit" not in key.lower()},
            "quality": {key: value for key, value in dashboard.get("quality", {}).items() if "profit" not in key.lower()},
        }
    payload = {
        "model": os.environ.get("OPENAI_MODEL", "gpt-5.4-mini"),
        "store": False,
        "instructions": (
            "你是严谨的经营数据分析师。只依据给定汇总指标，用中文输出一段不超过180字的每日经营分析；权益产品只分析办理规模和结构，不分析同比环比；数据不足时明确说明，不得编造。"
            if dashboard["businessType"] == "rights_product"
            else "你是严谨的经营数据分析师。只依据给定汇总指标，用中文输出一段不超过180字的每日经营分析，指出规模、同比环比、风险或机会；数据不足时明确说明，不得编造。"
        ),
        "input": json.dumps(safe_metrics, ensure_ascii=False),
        "max_output_tokens": 300,
        "text": {"verbosity": "low"},
    }
    request = urllib.request.Request(
        "https://api.openai.com/v1/responses",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as exc:
        raise ValueError(f"AI分析请求失败：{exc}") from exc

    parts = []
    for item in result.get("output", []):
        if item.get("type") != "message":
            continue
        for content in item.get("content", []):
            if content.get("type") == "output_text" and content.get("text"):
                parts.append(content["text"])
    text = "\n".join(parts).strip()
    if not text:
        raise ValueError("AI未返回可用的分析文字")
    return {"mode": "ai", "text": text, "generatedAt": datetime.now().isoformat(timespec="seconds"), "aiConfigured": True}
