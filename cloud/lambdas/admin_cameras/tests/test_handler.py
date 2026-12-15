import json
from unittest.mock import MagicMock

import sys
import os as _os
# Allow `import handler` from the parent directory.
sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))

import handler


def _evt(method, path, body=None, path_params=None):
    return {
        "httpMethod": method,
        "path": path,
        "pathParameters": path_params or {},
        "body": json.dumps(body) if body is not None else None,
        "requestContext": {
            "authorizer": {"claims": {"cognito:username": "admin"}},
        },
    }


def test_put_rtsp_validates_url(monkeypatch):
    monkeypatch.setattr(handler, "_ssm", lambda: MagicMock())
    monkeypatch.setattr(handler, "_iot", lambda: MagicMock())
    res = handler.handler(
        _evt("PUT", "/admin/cameras/demo-street-live/rtsp",
             body={"rtsp_url": "not a url"},
             path_params={"name": "demo-street-live"}),
        None,
    )
    assert res["statusCode"] == 400
    assert "rtsp_url" in res["body"]


def test_put_rtsp_writes_ssm_and_publishes_iot(monkeypatch):
    fake_ssm = MagicMock()
    fake_iot = MagicMock()
    monkeypatch.setattr(handler, "_ssm", lambda: fake_ssm)
    monkeypatch.setattr(handler, "_iot", lambda: fake_iot)
    res = handler.handler(
        _evt("PUT", "/admin/cameras/demo-street-live/rtsp",
             body={"rtsp_url": "rtsp://192.168.1.10/s1"},
             path_params={"name": "demo-street-live"}),
        None,
    )
    assert res["statusCode"] == 200
    fake_ssm.put_parameter.assert_called_once()
    _args, kwargs = fake_ssm.put_parameter.call_args
    assert kwargs["Name"] == "/demo/nvr/live/rtsp/demo-street-live"
    assert kwargs["Value"] == "rtsp://192.168.1.10/s1"
    fake_iot.publish.assert_called_once()


def test_put_rtsp_rejects_unknown_camera(monkeypatch):
    monkeypatch.setattr(handler, "_ssm", lambda: MagicMock())
    monkeypatch.setattr(handler, "_iot", lambda: MagicMock())
    res = handler.handler(
        _evt("PUT", "/admin/cameras/unknown/rtsp",
             body={"rtsp_url": "rtsp://x.example/s"},
             path_params={"name": "unknown"}),
        None,
    )
    assert res["statusCode"] == 404


def test_get_cameras_lists_live_and_recorded(monkeypatch):
    fake_ssm = MagicMock()
    fake_ssm.get_parameters.return_value = {
        "Parameters": [
            {"Name": "/demo/nvr/live/rtsp/demo-street-live", "Value": "rtsp://a"},
            {"Name": "/demo/nvr/live/rtsp/demo-booth-bar-live", "Value": "rtsp://b"},
        ],
        "InvalidParameters": [],
    }
    monkeypatch.setattr(handler, "_ssm", lambda: fake_ssm)
    res = handler.handler(_evt("GET", "/admin/cameras"), None)
    assert res["statusCode"] == 200
    body = json.loads(res["body"])
    assert "live" in body and "recorded" in body
    assert len(body["live"]) == 2
    assert len(body["recorded"]) == 2


def test_unknown_route_returns_404(monkeypatch):
    monkeypatch.setattr(handler, "_ssm", lambda: MagicMock())
    monkeypatch.setattr(handler, "_iot", lambda: MagicMock())
    res = handler.handler(_evt("DELETE", "/admin/cameras/x"), None)
    assert res["statusCode"] == 404
