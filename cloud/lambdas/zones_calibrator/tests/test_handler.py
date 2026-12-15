# tests/test_handler.py
import base64
import json
from unittest.mock import patch, MagicMock

import handler


def _evt(path, body):
    return {
        "resource": path,
        "path": path,
        "httpMethod": "POST",
        "body": json.dumps(body),
    }


@patch("handler._get_gg_client")
@patch("handler.bedrock_vision.invoke")
def test_suggest_returns_zones(mock_invoke, mock_gg):
    mock_invoke.return_value = (json.dumps({
        "zone_aware":    {"polygon": [[0.05,0.55],[0.95,0.55],[1.0,1.0],[0.0,1.0]]},
        "zone_approach": {"polygon": [[0.2,0.3],[0.8,0.3],[0.9,0.55],[0.1,0.55]]},
        "zone_engage":   {"polygon": [[0.3,0.1],[0.7,0.1],[0.78,0.3],[0.22,0.3]]},
        "line_pass":     {"y": 0.55, "direction": "horizontal"},
    }), 1234)
    body = {"thing": "nvr-live",
            "image_b64": base64.b64encode(b"fake-jpeg").decode("ascii")}
    resp = handler.lambda_handler(_evt("/api/zones/suggest", body), None)
    assert resp["statusCode"] == 200
    out = json.loads(resp["body"])
    assert out["model"] == "global.anthropic.claude-sonnet-4-6"
    assert out["model_latency_ms"] == 1234
    assert "zone_aware" in out["zones"]


@patch("handler._get_gg_client")
def test_apply_pushes_deployment(mock_gg):
    fake = MagicMock()
    fake.list_deployments.return_value = {"deployments": [{"deploymentId": "d1"}]}
    fake.get_deployment.return_value = {"components": {
        "com.demo.nvr.street.analyze": {"componentVersion": "1.1.2"}
    }}
    fake.create_deployment.return_value = {"deploymentId": "new", "iotJobId": "j"}
    mock_gg.return_value = fake
    body = {
        "thing": "nvr-live",
        "zones": {
            "zone_aware":    {"polygon": [[0,0.5],[1,0.5],[1,1],[0,1]]},
            "zone_approach": {"polygon": [[0.1,0.3],[0.9,0.3],[1,0.5],[0,0.5]]},
            "zone_engage":   {"polygon": [[0.2,0.1],[0.8,0.1],[0.9,0.3],[0.1,0.3]]},
        },
        "line_pass": {"y": 0.5, "direction": "horizontal"},
    }
    resp = handler.lambda_handler(_evt("/api/zones/apply", body), None)
    assert resp["statusCode"] == 200
    out = json.loads(resp["body"])
    assert out["deploymentId"] == "new"


def test_suggest_rejects_missing_image():
    resp = handler.lambda_handler(_evt("/api/zones/suggest", {"thing": "nvr-live"}), None)
    assert resp["statusCode"] == 400


@patch("handler._get_gg_client")
@patch("handler.bedrock_vision.invoke")
def test_suggest_forwards_custom_prompt(mock_invoke, mock_gg):
    mock_invoke.return_value = (json.dumps({
        "zone_aware":    {"polygon": [[0.05,0.55],[0.95,0.55],[1.0,1.0],[0.0,1.0]]},
        "zone_approach": {"polygon": [[0.2,0.3],[0.8,0.3],[0.9,0.55],[0.1,0.55]]},
        "zone_engage":   {"polygon": [[0.3,0.1],[0.7,0.1],[0.78,0.3],[0.22,0.3]]},
        "line_pass":     {"y": 0.55, "direction": "horizontal"},
    }), 10)
    body = {"thing": "nvr-live",
            "image_b64": base64.b64encode(b"fake-jpeg").decode("ascii"),
            "prompt": "왼쪽 기둥 뒤는 제외해줘"}
    resp = handler.lambda_handler(_evt("/api/zones/suggest", body), None)
    assert resp["statusCode"] == 200
    # the hint reaches bedrock_vision.invoke via the user_hint kwarg
    _, kwargs = mock_invoke.call_args
    assert kwargs.get("user_hint") == "왼쪽 기둥 뒤는 제외해줘"


def test_suggest_rejects_non_string_prompt():
    body = {"thing": "nvr-live",
            "image_b64": base64.b64encode(b"fake-jpeg").decode("ascii"),
            "prompt": {"not": "a string"}}
    resp = handler.lambda_handler(_evt("/api/zones/suggest", body), None)
    assert resp["statusCode"] == 400
    assert json.loads(resp["body"])["code"] == "BAD_PROMPT"
