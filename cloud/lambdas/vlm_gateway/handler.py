"""VlmGateway — 모든 VLM 호출의 단일 관문 Lambda.

Spec: business-logic-model.md §1, business-rules.md, nfr-design/logical-components.md.

파이프라인: parse → validate(SECURITY-05) → route → invoke → normalize →
cascade(max1) → cost → emit(IoT publish 비동기 | return 동기).
GlobalErrorHandler(P1): 어느 단계든 예외 → degraded + emit (C-04, 침묵 금지).
"""
from __future__ import annotations

import base64
import json
import logging
import time

import boto3

from vlm_shared import parsers, prompts
from vlm_shared.dtos import AnalyzeRequest, AnalyzeResult, TASKS, INPUT_KINDS

import router as router_mod
from cost_meter import CostMeter, estimate

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# 입력 크기 상한 (SECURITY-05 BR-V2). base64 문자열 길이 기준.
_MAX_IMAGE_B64 = 8 * 1024 * 1024     # ~6MB 원본
_MAX_CLIP_B64 = 7 * 1024 * 1024      # Lambda 페이로드 마진
_USAGE_TTL_DAYS = 30

_iot = None
_override_store = None
_cost_meter = None
_adapters: dict = {}


def _get_iot():
    global _iot
    if _iot is None:
        _iot = boto3.client("iot-data")
    return _iot


def _get_override_store():
    global _override_store
    if _override_store is None:
        _override_store = router_mod.OverrideStore()
    return _override_store


def _get_cost_meter():
    global _cost_meter
    if _cost_meter is None:
        _cost_meter = CostMeter()
    return _cost_meter


def _get_adapter(choice):
    """provider → 어댑터 인스턴스 (캐시). model_id별 Claude 구분."""
    key = (choice.provider, choice.model_id)
    if key not in _adapters:
        if choice.provider == "pegasus":
            from adapters.pegasus import build
            _adapters[key] = build()
        elif choice.provider == "claude":
            from adapters.claude import build
            _adapters[key] = build(model_id=choice.model_id)
        else:
            raise ValueError(f"unknown provider: {choice.provider}")
    return _adapters[key]


# ── 검증 (SECURITY-05) ───────────────────────────────────────────────────────
class ValidationError(ValueError):
    pass


def _validate(req: AnalyzeRequest) -> None:
    if req.task not in TASKS:
        raise ValidationError(f"invalid task: {req.task}")
    if req.input_kind not in INPUT_KINDS:
        raise ValidationError(f"invalid input_kind: {req.input_kind}")
    if not req.thing or not _safe_token(req.thing):
        raise ValidationError("invalid thing")
    if req.input_kind == "image" and not req.image_b64:
        raise ValidationError("image task requires image_b64")
    if req.input_kind == "video" and not req.clip_b64:
        raise ValidationError("video task requires clip_b64")
    if req.image_b64:
        if len(req.image_b64) > _MAX_IMAGE_B64:
            raise ValidationError("image_b64 too large")
        _check_b64(req.image_b64, "image_b64")
    if req.clip_b64:
        if len(req.clip_b64) > _MAX_CLIP_B64:
            raise ValidationError("clip_b64 too large")
        _check_b64(req.clip_b64, "clip_b64")


def _safe_token(s: str) -> bool:
    return bool(s) and all(c.isalnum() or c in "-_" for c in s) and len(s) <= 128


def _check_b64(s: str, field: str) -> None:
    try:
        base64.b64decode(s, validate=True)
    except Exception:
        raise ValidationError(f"invalid base64: {field}")


# ── 입력 준비 (video remux) ──────────────────────────────────────────────────
def _prepare_image_b64(req: AnalyzeRequest) -> str | None:
    return req.image_b64


def _prepare_clip_b64(req: AnalyzeRequest) -> str | None:
    """영상 입력 remux. C-01: 처리 후 호출부에서 해제."""
    if not req.clip_b64:
        return None
    from vlm_shared.media import remux_to_mp4
    raw = base64.b64decode(req.clip_b64)
    try:
        mp4 = remux_to_mp4(raw)
        return base64.b64encode(mp4).decode("ascii")
    except Exception as e:
        logger.warning("remux failed, using raw clip: %s", e)
        return req.clip_b64


# ── 파이프라인 ───────────────────────────────────────────────────────────────
def _invoke_once(choice, image_b64, clip_b64, prompt):
    adapter = _get_adapter(choice)
    body = adapter.format_request(image_b64=image_b64, clip_b64=clip_b64, prompt=prompt)
    resp, latency = adapter.invoke(body)
    text = adapter.extract_text(resp)
    units = adapter.billable_units(image_b64=image_b64, clip_b64=clip_b64,
                                   response=resp, prompt=prompt)
    return text, latency, units


def _run_pipeline(req: AnalyzeRequest) -> AnalyzeResult:
    override = _get_override_store().get(req.thing, req.task)
    choice = router_mod.select(req.task, req.input_kind, override=override)
    prompt = prompts.get_prompt(req.task, req.prompt_override)

    image_b64 = _prepare_image_b64(req) if choice.input_kind == "image" else None
    clip_b64 = _prepare_clip_b64(req) if choice.input_kind == "video" else None

    text, latency, units = _invoke_once(choice, image_b64, clip_b64, prompt)
    dto, degraded = parsers.normalize(req.task, text)
    total_latency, total_units, cascaded = latency, units, False

    nxt = router_mod.next_in_cascade(req.task, choice, dto)
    if nxt is not None:
        # 캐스케이드 2차는 이미지 입력 — 요청에 키프레임(image_b64)이 동봉된
        # 경우에만 진행. 없으면 1차 결과를 그대로 사용.
        casc_image = image_b64 or _prepare_image_b64(req)
        if casc_image:
            casc_prompt = prompts.get_prompt(req.task, req.prompt_override)
            text2, lat2, units2 = _invoke_once(nxt, casc_image, None, casc_prompt)
            dto2, degraded2 = parsers.normalize(req.task, text2)
            total_latency += lat2
            total_units = total_units.merged_with(units2)
            cascaded = True
            if degraded2 is None:           # 2차 성공이면 채택 (BR-C5)
                dto, degraded, choice = dto2, degraded2, nxt

    usd = estimate(choice.model_id, choice.input_kind, total_units)
    _record_cost(req, choice, total_units, usd, total_latency, cascaded)
    return AnalyzeResult(dto=dto, model_id=choice.model_id, usd=usd,
                         latency_ms=total_latency, degraded_reason=degraded,
                         cascaded=cascaded, estimated=usd is not None)


def _record_cost(req, choice, units, usd, latency, cascaded):
    now = int(time.time())
    from datetime import datetime, timezone
    ts = datetime.fromtimestamp(now, tz=timezone.utc).isoformat()
    _get_cost_meter().record(
        request_id=req.request_id or f"{req.thing}-{now}", thing=req.thing,
        task=req.task, model=choice.model_id, input_kind=choice.input_kind,
        units=units, usd=usd, latency_ms=latency, cascaded=cascaded,
        ts=ts, ttl=now + _USAGE_TTL_DAYS * 86400)


# ── emit (비동기 publish | 동기 return) ──────────────────────────────────────
def _publish(req: AnalyzeRequest, result: AnalyzeResult) -> str:
    """기존 narrative 토픽 호환 + model_id/usd 필드 추가 (BR-Cp1)."""
    dto = result.dto
    body = {"thing": req.thing, "role": req.role, "task": req.task,
            "trigger": req.trigger, "t0": req.t0, "t1": req.t1,
            "request_id": req.request_id,
            "model": result.model_id, "model_latency_ms": result.latency_ms,
            "usd_estimated": result.usd, "cascaded": result.cascaded}
    if hasattr(dto, "to_dict"):
        body.update(dto.to_dict())
    if result.degraded_reason:
        body["degraded_reason"] = result.degraded_reason
    topic = f"demo/{req.thing}/{req.role}/narrative"
    _get_iot().publish(topic=topic, payload=json.dumps(body, ensure_ascii=False), qos=0)
    logger.info("published %s model=%s degraded=%s cascaded=%s",
                topic, result.model_id, result.degraded_reason or "none", result.cascaded)
    return topic


def _degraded_result(task: str, reason: str) -> AnalyzeResult:
    dto, _ = parsers.normalize(task, "")   # 빈 입력 → 폴백 DTO
    return AnalyzeResult(dto=dto, model_id="none", usd=None, latency_ms=0,
                         degraded_reason=reason, cascaded=False, estimated=False)


# ── 엔트리포인트 ─────────────────────────────────────────────────────────────
def lambda_handler(event, context):
    # API GW 경로 (body 존재) → 동기, 그 외 Direct Invoke → 비동기 publish
    sync = False
    if isinstance(event, dict) and "body" in event and "task" not in event:
        try:
            event = json.loads(event.get("body") or "{}")
        except json.JSONDecodeError:
            return _http(400, {"error": "bad_json"})
        sync = True

    try:
        req = AnalyzeRequest.from_event(event)
    except Exception as e:
        logger.error("bad request: %s", e)
        return _http(400, {"error": "bad_request"}) if sync else \
            {"statusCode": 400, "body": json.dumps({"error": "bad_request"})}

    # 검증 실패 = fail-closed 400 (분석 안 함, BR-V/P1)
    try:
        _validate(req)
    except ValidationError as e:
        logger.warning("validation failed: %s", e)
        payload = {"error": str(e), "code": "BAD_INPUT"}
        return _http(400, payload) if sync else {"statusCode": 400, "body": json.dumps(payload)}

    # 분석 — GlobalErrorHandler: 어떤 실패도 degraded로 (C-04, BR-F1)
    try:
        result = _run_pipeline(req)
    except Exception as e:
        logger.exception("pipeline failed: %s", e)
        result = _degraded_result(req.task, f"pipeline_error:{type(e).__name__}")

    if sync:
        out = {"model": result.model_id, "model_latency_ms": result.latency_ms,
               "usd_estimated": result.usd, "cascaded": result.cascaded}
        if hasattr(result.dto, "to_dict"):
            out.update(result.dto.to_dict())
        if result.degraded_reason:
            out["degraded_reason"] = result.degraded_reason
        return _http(200, out)

    # 비동기: publish (실패해도 degraded는 이미 result에 담김)
    try:
        topic = _publish(req, result)
        return {"statusCode": 200, "body": json.dumps({"published": topic})}
    except Exception as e:
        logger.exception("publish failed: %s", e)
        return {"statusCode": 200, "body": json.dumps({"published": None, "error": "publish_failed"})}


def _http(status: int, payload: dict) -> dict:
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
        "body": json.dumps(payload, ensure_ascii=False),
    }
