import base64
import json
from unittest.mock import MagicMock, patch


# --- Direct Invoke tests (v2: VLM Gateway 위임 shim) ---
#
# 1.0.x는 Pegasus를 직접 호출했으나, v2에서 demo-street-narrator는 엣지가 이름으로
# Direct Invoke하는 진입점만 유지하고 분석은 demo-vlm-gateway로 위임한다.
# 따라서 테스트도 "Pegasus 출력 → publish" 대신 "Gateway 위임 + 응답 릴레이 +
# C-04 degraded 폴백"을 검증한다. narrative 스키마 자체는 Gateway 테스트가 소유.


def _make_lambda_resp(status=200, body_dict=None, func_err=None):
    """boto3 lambda.invoke 응답 모킹 헬퍼."""
    out = {"statusCode": 200, "body": json.dumps({"published": "demo/nvr-live/street/narrative"})}
    if body_dict is not None:
        out = body_dict
    resp = {
        "StatusCode": status,
        "Payload": MagicMock(read=MagicMock(return_value=json.dumps(out).encode("utf-8"))),
    }
    if func_err:
        resp["FunctionError"] = func_err
    return resp


@patch("handler._get_lambda_client")
def test_direct_invoke_delegates_to_gateway(mock_lambda):
    """엣지 페이로드를 demo-vlm-gateway로 RequestResponse 위임하고 응답을 릴레이한다."""
    from handler import lambda_handler

    fake_lambda = MagicMock()
    fake_lambda.invoke.return_value = _make_lambda_resp(status=200)
    mock_lambda.return_value = fake_lambda

    event = {
        "thing": "nvr-live",
        "role": "street",
        "trigger": "periodic",
        "t0": "2026-05-18T07:30:00Z",
        "t1": "2026-05-18T07:30:10Z",
        "request_id": "abc-123",
        "clip_b64": base64.b64encode(b"fake-mp4").decode("ascii"),
        "meta": {},
    }
    ctx = MagicMock(aws_request_id="req-ctx")

    resp = lambda_handler(event, ctx)
    assert resp["statusCode"] == 200

    fake_lambda.invoke.assert_called_once()
    kwargs = fake_lambda.invoke.call_args.kwargs
    assert kwargs["FunctionName"] == "demo-vlm-gateway"
    assert kwargs["InvocationType"] == "RequestResponse"
    sent = json.loads(kwargs["Payload"])
    # 엣지 계약이 Gateway로 그대로 전달되는지 (회귀 가드)
    assert sent["thing"] == "nvr-live"
    assert sent["role"] == "street"
    assert sent["task"] == "street_insight"
    assert sent["input_kind"] == "video"
    assert sent["trigger"] == "periodic"          # 대시보드 n.trigger 보존
    assert sent["t0"] == "2026-05-18T07:30:00Z"
    assert sent["request_id"] == "abc-123"
    assert sent["clip_b64"] == event["clip_b64"]


@patch("handler._get_iot_client")
@patch("handler._get_lambda_client")
def test_gateway_failure_publishes_degraded(mock_lambda, mock_iot):
    """C-04: Gateway 호출이 예외면 shim이 degraded narrative를 직접 publish (침묵 금지).

    Why: 5/17 라이브에서 분석 실패 시 대시보드가 침묵하면 운영자가 상태를 모른다.
    Gateway 경유로 바뀌어도 그 안전망은 유지되어야 한다.
    """
    from handler import lambda_handler

    fake_lambda = MagicMock()
    fake_lambda.invoke.side_effect = RuntimeError("gateway unreachable")
    mock_lambda.return_value = fake_lambda
    fake_iot = MagicMock()
    mock_iot.return_value = fake_iot

    event = {
        "thing": "nvr-live", "role": "street", "trigger": "periodic",
        "t0": "2026-05-17T08:00:00Z", "t1": "2026-05-17T08:00:10Z",
        "clip_b64": base64.b64encode(b"\x00" * 100).decode(),
    }
    ctx = MagicMock(aws_request_id="req456")

    resp = lambda_handler(event, ctx)

    assert resp["statusCode"] == 200
    fake_iot.publish.assert_called_once()
    call = fake_iot.publish.call_args
    assert call.kwargs["topic"] == "demo/nvr-live/street/narrative"
    body = json.loads(call.kwargs["payload"])
    assert body["scene_label"] == "unknown"
    assert body["service_state"] == "unknown"
    assert body["degraded_reason"] == "gateway_unreachable"
    assert body["trigger"] == "periodic"


@patch("handler._get_iot_client")
@patch("handler._get_lambda_client")
def test_gateway_function_error_publishes_degraded(mock_lambda, mock_iot):
    """Gateway가 FunctionError(핸들러 예외)를 반환해도 degraded publish."""
    from handler import lambda_handler

    fake_lambda = MagicMock()
    fake_lambda.invoke.return_value = _make_lambda_resp(
        status=200, body_dict={"errorMessage": "boom"}, func_err="Unhandled")
    mock_lambda.return_value = fake_lambda
    fake_iot = MagicMock()
    mock_iot.return_value = fake_iot

    event = {
        "thing": "nvr-rec", "role": "street", "trigger": "dwell",
        "clip_b64": base64.b64encode(b"\x00" * 50).decode(),
    }
    resp = lambda_handler(event, MagicMock(aws_request_id="r1"))

    assert resp["statusCode"] == 200
    fake_iot.publish.assert_called_once()
    body = json.loads(fake_iot.publish.call_args.kwargs["payload"])
    assert body["degraded_reason"] == "gateway_function_error"


@patch("handler._get_iot_client")
def test_api_gw_path_returns_202_and_publishes_cmd(mock_iot):
    """API GW path publishes cmd/narrate and returns 202 (변경 없음)."""
    from handler import lambda_handler

    mock_iot_instance = MagicMock()
    mock_iot.return_value = mock_iot_instance

    event = {"body": json.dumps({"thing": "nvr-live"})}
    ctx = MagicMock()

    resp = lambda_handler(event, ctx)

    assert resp["statusCode"] == 202
    body = json.loads(resp["body"])
    assert body["accepted"] is True
    assert body["thing"] == "nvr-live"
    assert "request_id" in body

    mock_iot_instance.publish.assert_called_once()
    call_kwargs = mock_iot_instance.publish.call_args[1]
    assert call_kwargs["topic"] == "demo/nvr-live/cmd/narrate"
    published = json.loads(call_kwargs["payload"])
    assert published["trigger"] == "manual"
    assert "request_id" in published


@patch("handler._get_iot_client")
def test_api_gw_path_rejects_missing_thing(mock_iot):
    """API GW path returns 400 when 'thing' is missing."""
    from handler import lambda_handler

    event = {"body": json.dumps({})}
    ctx = MagicMock()

    resp = lambda_handler(event, ctx)

    assert resp["statusCode"] == 400
    body = json.loads(resp["body"])
    assert body["error"] == "missing_thing"


def test_bad_event_returns_400():
    """Event with neither clip_b64 nor body returns 400."""
    from handler import lambda_handler

    resp = lambda_handler({}, None)
    assert resp["statusCode"] == 400
    assert "bad_event" in json.loads(resp["body"])["error"]
