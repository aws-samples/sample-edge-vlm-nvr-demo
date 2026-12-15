"""v2 위임 계약 — shim은 Gateway 응답을 릴레이한다.

이력: 1.0.x에서 이 파일은 narrative IoT publish 스키마(scene_label 등)를
검증했다. v2에서 그 스키마/publish는 demo-vlm-gateway가 소유하므로
(cloud/lambdas/vlm_gateway/tests/test_handler.py), 여기서는 shim이 Gateway에
위임하고 Gateway가 publish를 끝낸 뒤 응답을 그대로 릴레이하는지만 본다.
"""
import base64
import json
from unittest.mock import patch, MagicMock

import handler


@patch("handler._get_lambda_client")
def test_shim_relays_gateway_published_response(mock_lambda):
    """Gateway가 publish 완료 후 {published: topic}을 반환하면 shim이 릴레이한다."""
    gw_out = {"statusCode": 200,
              "body": json.dumps({"published": "demo/nvr-live/street/narrative"})}
    fake_lambda = MagicMock()
    fake_lambda.invoke.return_value = {
        "StatusCode": 200,
        "Payload": MagicMock(read=MagicMock(return_value=json.dumps(gw_out).encode("utf-8"))),
    }
    mock_lambda.return_value = fake_lambda

    payload = {
        "thing": "nvr-live",
        "role": "street",
        "trigger": "periodic",
        "t0": "2026-05-18T07:30:00Z",
        "t1": "2026-05-18T07:30:05Z",
        "request_id": "abc-123",
        "clip_b64": base64.b64encode(b"fake-mp4").decode("ascii"),
    }
    resp = handler.lambda_handler(payload, MagicMock())
    assert resp["statusCode"] == 200
    # shim은 Gateway 응답을 본문에 담아 릴레이 (엣지는 응답을 폐기하지만 계약 유지)
    relayed = json.loads(resp["body"])
    assert relayed["statusCode"] == 200
    assert "published" in json.loads(relayed["body"])


@patch("handler._get_lambda_client")
def test_shim_does_not_import_pegasus(mock_lambda):
    """shim은 Pegasus 호출/remux/파싱 심볼을 일절 노출하지 않는다.

    (Pegasus 호출·remux·파싱은 전부 vlm_gateway + vlm_shared 소유.)
    """
    import handler as h
    src_globals = set(dir(h))
    assert "invoke_pegasus" not in src_globals
    assert "remux_mkv_to_mp4" not in src_globals
    assert "parse_response" not in src_globals
