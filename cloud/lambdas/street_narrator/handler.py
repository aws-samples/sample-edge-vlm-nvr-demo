"""demo-street-narrator — v2에서 VLM Gateway 위임 shim.

이력: 1.0.x는 이 Lambda가 Pegasus를 직접 호출했다. v2에서
모든 VLM 호출이 demo-vlm-gateway 단일 관문을 거치도록 통합되면서, 이 Lambda는
엣지(street.analyze)가 이름으로 Direct Invoke하는 진입점만 유지하고 분석 자체는
Gateway로 위임한다. 엣지 재배포 없이 클라우드만으로 전환(option B).

토폴로지:
  edge(street.analyze, RequestResponse) → demo-street-narrator(this)
    → demo-vlm-gateway(RequestResponse) → remux + Pegasus + IoT publish
      demo/{thing}/{role}/narrative

위임 방식이 RequestResponse인 이유: 엣지가 보내는 clip_b64는 수 MB라
Event(256KB) 경로를 쓸 수 없다. Gateway가 동기로 분석을 끝내고 IoT에 publish하면
대시보드가 결과를 받는다. 이 Lambda는 reserved_concurrent_executions=1로
직렬화되어 있어, Gateway 호출을 동기로 블로킹하면 영상→Pegasus 호출이 한 번에
하나만 진행된다(Pegasus 1.2 동시호출 거부 회피 — 기존 보장 유지).

C-04: Gateway 호출이 실패/예외여도 대시보드가 침묵하지 않도록, 이 shim이
degraded narrative를 직접 publish한다(5/17 운영 교훈 계승).

엣지 페이로드 계약(불변): {thing, role, trigger, t0, t1, clip_b64, request_id, meta}.
Gateway는 동일 페이로드를 그대로 받아(from_event) task=street_insight,
input_kind=video로 라우팅하고 동일 토픽에 publish한다 — 동작 동일.
"""
import json
import logging
import os
import uuid

import boto3
from botocore.config import Config

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# Gateway 함수명 (CDK env). 미설정 시 기본값.
GATEWAY_FUNCTION_NAME = os.environ.get("GATEWAY_FUNCTION_NAME", "demo-vlm-gateway")

_iot_data = None
_lambda = None


def _get_iot_client():
    global _iot_data
    if _iot_data is None:
        _iot_data = boto3.client("iot-data")
    return _iot_data


def _get_lambda_client():
    global _lambda
    if _lambda is None:
        # Gateway는 자체 30s 타임아웃. 이 shim은 그보다 길게 기다려야
        # 동기 위임이 Gateway 완료 전에 끊기지 않는다(Lambda 타임아웃은 35s로 상향).
        _lambda = boto3.client(
            "lambda",
            config=Config(read_timeout=40, connect_timeout=5,
                          retries={"max_attempts": 0}),
        )
    return _lambda


def _cors_headers() -> dict:
    return {
        "Access-Control-Allow-Origin": "*",
        "Content-Type": "application/json",
    }


def _response(status: int, payload: dict) -> dict:
    return {
        "statusCode": status,
        "headers": _cors_headers(),
        "body": json.dumps(payload, ensure_ascii=False),
    }


def lambda_handler(event, context):
    # Direct Invoke from NVR — payload has clip_b64
    if "clip_b64" in event:
        return _direct_invoke_path(event, context)

    # API GW — fan out via MQTT cmd
    if "body" in event:
        return _api_gw_path(json.loads(event.get("body") or "{}"))

    return {"statusCode": 400, "body": json.dumps({"error": "bad_event"})}


def _direct_invoke_path(payload: dict, ctx) -> dict:
    """엣지 Direct Invoke → VLM Gateway 위임.

    Gateway가 remux + Pegasus + IoT publish를 모두 수행한다. 이 shim은
    페이로드를 그대로 전달하고 Gateway의 응답을 릴레이한다. clip_b64 형식
    검증/디코드는 Gateway의 _validate(SECURITY-05)가 담당하므로 여기서
    중복하지 않는다(단일 책임).
    """
    thing = payload.get("thing", "nvr-street")
    role = payload.get("role", "street")
    trigger = payload.get("trigger", "auto")
    request_id = payload.get("request_id") or getattr(ctx, "aws_request_id", str(uuid.uuid4()))

    # Gateway는 task/input_kind를 페이로드에서 추론한다(clip_b64 → video,
    # task 미지정 → street_insight). 엣지 계약을 그대로 통과시킨다.
    gw_event = {
        "thing": thing,
        "role": role,
        "task": "street_insight",
        "input_kind": "video",
        "trigger": trigger,
        "t0": payload.get("t0"),
        "t1": payload.get("t1"),
        "request_id": request_id,
        "clip_b64": payload["clip_b64"],
    }

    try:
        resp = _get_lambda_client().invoke(
            FunctionName=GATEWAY_FUNCTION_NAME,
            InvocationType="RequestResponse",
            Payload=json.dumps(gw_event, separators=(",", ":")).encode("utf-8"),
        )
        status = resp.get("StatusCode", 0)
        func_err = resp.get("FunctionError")
        raw = resp["Payload"].read()
        if status >= 300 or func_err:
            # Log only metadata — the gateway response body may carry
            # VLM analysis of user video / PII. request_id correlates to the
            # gateway's own (filtered) error log.
            logger.error("gateway invoke error: status=%s func_err=%s request_id=%s",
                         status, func_err, request_id)
            return _publish_degraded(thing, role, trigger, request_id,
                                     payload.get("t0"), payload.get("t1"),
                                     reason="gateway_function_error")
        out = json.loads(raw or b"{}")
        # Log only the delegation outcome (status), not the response
        # body, which may contain VLM-analysed video content.
        logger.info("delegated to %s thing=%s trigger=%s status=%s",
                    GATEWAY_FUNCTION_NAME, thing, trigger, out.get("statusCode"))
        # Gateway가 이미 IoT publish 완료. 응답을 그대로 릴레이.
        return {"statusCode": 200, "body": json.dumps(out) if isinstance(out, dict) else raw.decode("utf-8", "replace")}
    except Exception as e:
        # C-04: Gateway 호출 실패 시에도 대시보드 침묵 금지 — degraded publish.
        logger.exception("gateway invoke failed: %s", e)
        return _publish_degraded(thing, role, trigger, request_id,
                                 payload.get("t0"), payload.get("t1"),
                                 reason="gateway_unreachable")


def _publish_degraded(thing, role, trigger, request_id, t0, t1, reason: str) -> dict:
    """C-04 안전망: Gateway 위임 실패 시 이 shim이 degraded narrative를 직접 publish.

    스키마는 기존 narrative 토픽과 동일(대시보드 useBoothInsightStore 호환).
    """
    body = {
        "thing": thing, "role": role, "trigger": trigger,
        "t0": t0, "t1": t1, "request_id": request_id,
        "scene_label": "unknown", "engagement_level": "none",
        "service_state": "unknown", "visitor_count_est": 0,
        "staff_visible": False, "summary": "", "recommendation": "",
        "highlight": [], "evidence": [], "anomaly": None,
        "model": "none", "model_latency_ms": 0,
        "degraded_reason": reason,
    }
    topic = f"demo/{thing}/{role}/narrative"
    try:
        _get_iot_client().publish(topic=topic, payload=json.dumps(body, ensure_ascii=False), qos=0)
        logger.info("published degraded narrative to %s reason=%s", topic, reason)
    except Exception as e:
        logger.exception("degraded publish failed: %s", e)
        return {"statusCode": 200, "body": json.dumps({"published": None, "error": "degraded_publish_failed"})}
    return {"statusCode": 200, "body": json.dumps({"published": topic, "degraded_reason": reason})}


def _api_gw_path(req: dict) -> dict:
    """API Gateway path: publish cmd to edge, return 202."""
    thing = req.get("thing")
    if not thing:
        return _response(400, {"error": "missing_thing"})

    request_id = str(uuid.uuid4())
    topic = f"demo/{thing}/cmd/narrate"

    try:
        _get_iot_client().publish(
            topic=topic,
            qos=0,
            payload=json.dumps({"request_id": request_id, "trigger": "manual"}),
        )
        logger.info("Published cmd to %s", topic)
    except Exception as e:
        logger.exception("IoT cmd publish failed: %s", e)
        return _response(500, {"error": "iot_publish_failed"})

    return _response(202, {"accepted": True, "thing": thing, "request_id": request_id})
