"""CostMeter — 호출당 비용 추정(config 단가) + DynamoDB 기록.

Spec: business-logic-model.md §5, business-rules.md BR-Cost (FA3).

단가는 config(상수/SSM). 추정값에 estimated=True. 실측 생략(OQ-1).
비용 리서치(2026-06-11, AWS Price List API) 초기값.
"""
from __future__ import annotations

import logging
import os

from vlm_shared.dtos import BillableUnits

log = logging.getLogger(__name__)


# 단가표 (USD). 비용 리서치 결과 초기값. estimated.
# image: per 1K input/output tokens. video: per second + per 1K output tokens.
RATES: dict[str, dict] = {
    # Pegasus 1.2 (video)
    "twelvelabs.pegasus-1-2-v1:0": {
        "per_1k_in": 0.0, "per_1k_out": 0.0075, "per_second": 0.00049},
    # Claude Sonnet 4.6 (global profile)
    "global.anthropic.claude-sonnet-4-6": {
        "per_1k_in": 0.003, "per_1k_out": 0.015, "per_second": 0.0},
    # Claude Haiku 4.5 (apac)
    "apac.anthropic.claude-haiku-4-5-20251001-v1:0": {
        "per_1k_in": 0.001, "per_1k_out": 0.005, "per_second": 0.0},
}


def estimate(model_id: str, input_kind: str, units: BillableUnits) -> float | None:
    """USD 추정 (BR-Co1~3, BR-Co5). 단가 미정의 모델은 None."""
    rate = RATES.get(model_id)
    if rate is None:
        log.warning("no rate for model %s — usd=None", model_id)
        return None
    if input_kind == "video":
        usd = (units.video_seconds * rate["per_second"]
               + units.output_tokens / 1000.0 * rate["per_1k_out"])
    else:  # image
        usd = ((units.image_tokens + units.input_tokens) / 1000.0 * rate["per_1k_in"]
               + units.output_tokens / 1000.0 * rate["per_1k_out"])
    return max(0.0, round(usd, 8))   # BR-Co2: 비음수


class CostMeter:
    def __init__(self, table=None, table_name: str | None = None):
        self._table = table
        self._table_name = table_name or os.environ.get("USAGE_TABLE", "demo-vlm-usage")

    def _get_table(self):
        if self._table is None:
            import boto3
            self._table = boto3.resource("dynamodb").Table(self._table_name)
        return self._table

    def record(self, *, request_id: str, thing: str, task: str, model: str,
               input_kind: str, units: BillableUnits, usd: float | None,
               latency_ms: int, cascaded: bool, ts: str, ttl: int) -> None:
        """demo-vlm-usage에 1건 기록 (BR-Co4). request_id 멱등(P7)."""
        from decimal import Decimal
        item = {
            "request_id": request_id,
            "ts": ts,
            "thing": thing,
            "task": task,
            "model": model,
            "input_kind": input_kind,
            "image_tokens": units.image_tokens,
            "input_tokens": units.input_tokens,
            "output_tokens": units.output_tokens,
            "video_seconds": Decimal(str(units.video_seconds)),
            "usd": Decimal(str(usd)) if usd is not None else None,
            "latency_ms": latency_ms,
            "cascaded": cascaded,
            "estimated": usd is not None,   # 단가 미정의면 estimated=False (BR-Co5)
            "ttl": ttl,
        }
        try:
            # 멱등: 동일 request_id+ts 재기록 안전 (재전송 시 덮어쓰기)
            self._get_table().put_item(Item={k: v for k, v in item.items() if v is not None})
        except Exception as e:
            # 비용 기록 실패가 분석 자체를 막지 않음 (fail-soft, 단 로그)
            log.warning("cost record failed (request_id=%s): %s", request_id, e)
