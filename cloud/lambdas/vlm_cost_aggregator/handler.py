"""vlm_cost_aggregator — demo-vlm-usage DynamoDB Stream → 비용 집계 → IoT publish.

Spec: infrastructure-design.md (IA3, DDB Stream → 집계 Lambda).
기존 alert_handler/dashboard_push의 DDB-Stream 패턴 재사용.

각 INSERT 레코드를 thing별로 묶어 누적 비용/호출 수를 demo/{thing}/street/model_cost
에 publish한다. Unit B의 CostDashboard가 이 토픽을 구독(FR-B4 데이터 소스).

NOTE: 본 Lambda는 per-record 증분만 publish한다(경량). 카메라별/모델별 누적 총계는
대시보드가 수신 이벤트를 합산하거나, 별도 집계 쿼리로 보강한다.
"""
from __future__ import annotations

import json
import logging

import boto3

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

_iot = None


def _get_iot():
    global _iot
    if _iot is None:
        _iot = boto3.client("iot-data")
    return _iot


def _num(v):
    """DynamoDB Stream 숫자(N) 문자열 → float/int."""
    if v is None:
        return None
    if isinstance(v, dict):
        if "N" in v:
            s = v["N"]
            return float(s) if ("." in s or "e" in s.lower()) else int(s)
        if "S" in v:
            return v["S"]
        if "BOOL" in v:
            return v["BOOL"]
        if "NULL" in v:
            return None
    return v


def _extract(image: dict) -> dict:
    """Stream NewImage(AttributeValue 형식) → 평탄 dict."""
    return {k: _num(v) for k, v in (image or {}).items()}


def lambda_handler(event, context):
    """DynamoDB Stream 이벤트 처리. INSERT만 집계."""
    records = event.get("Records", [])
    published = 0
    # thing별 증분 집계 (이 배치 내)
    agg: dict[str, dict] = {}

    for rec in records:
        if rec.get("eventName") != "INSERT":
            continue
        new = rec.get("dynamodb", {}).get("NewImage")
        if not new:
            continue
        row = _extract(new)
        thing = row.get("thing")
        if not thing:
            continue
        a = agg.setdefault(thing, {"calls": 0, "usd": 0.0, "by_model": {}, "cascaded": 0})
        a["calls"] += 1
        usd = row.get("usd")
        if isinstance(usd, (int, float)):
            a["usd"] += usd
        if row.get("cascaded"):
            a["cascaded"] += 1
        model = row.get("model") or "unknown"
        m = a["by_model"].setdefault(model, {"calls": 0, "usd": 0.0})
        m["calls"] += 1
        if isinstance(usd, (int, float)):
            m["usd"] += usd

    for thing, a in agg.items():
        payload = {
            "thing": thing,
            "delta_calls": a["calls"],
            "delta_usd_estimated": round(a["usd"], 8),
            "delta_cascaded": a["cascaded"],
            "by_model": {k: {"calls": v["calls"], "usd": round(v["usd"], 8)}
                         for k, v in a["by_model"].items()},
        }
        topic = f"demo/{thing}/street/model_cost"
        try:
            _get_iot().publish(topic=topic, payload=json.dumps(payload, ensure_ascii=False), qos=0)
            published += 1
        except Exception as e:
            logger.warning("model_cost publish failed for %s: %s", thing, e)

    logger.info("cost aggregation: %d records → %d things published", len(records), published)
    return {"published": published}
