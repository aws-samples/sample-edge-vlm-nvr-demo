"""Unit tests for /admin/nvr-control/* endpoints (Phase B)."""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
from unittest.mock import MagicMock

import pytest

# Set env vars required by handler module-level boto3 init before import.
os.environ.setdefault("THING_GROUP_NAME", "demo-nvr-group")
os.environ.setdefault("EVENTS_TABLE_NAME", "demo-events")
os.environ.setdefault("COUNTS_TABLE_NAME", "demo-counts")
os.environ.setdefault("AWS_REGION", "ap-northeast-2")
os.environ.setdefault("AWS_DEFAULT_REGION", "ap-northeast-2")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import handler  # noqa: E402


def _evt(method: str, path: str, body: dict | None = None) -> dict:
    return {
        "httpMethod": method,
        "path": path,
        "pathParameters": {},
        "queryStringParameters": {},
        "body": json.dumps(body) if body is not None else None,
        "requestContext": {"authorizer": {"claims": {"cognito:username": "admin"}}},
    }


def test_list_nvr_instances(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_ec2 = MagicMock()
    fake_ec2.describe_instances.return_value = {
        "Reservations": [{
            "Instances": [{
                "InstanceId": "i-abc",
                "State": {"Name": "running"},
                "PrivateIpAddress": "10.0.0.1",
                "PublicIpAddress": "1.2.3.4",
                "LaunchTime": dt.datetime(2026, 5, 16),
                "Tags": [{"Key": "Name", "Value": "DemoNvrLive/NvrLive"}],
            }]
        }]
    }
    monkeypatch.setattr(handler, "_ec2", lambda: fake_ec2)
    res = handler.handler(_evt("GET", "/admin/nvr-control"), None)
    assert res["statusCode"] == 200
    body = json.loads(res["body"])
    assert len(body["instances"]) == 1
    assert body["instances"][0]["instance_id"] == "i-abc"
    assert body["instances"][0]["name"] == "DemoNvrLive/NvrLive"
    assert body["instances"][0]["state"] == "running"
    assert body["instances"][0]["public_ip"] == "1.2.3.4"


def test_reboot_unknown_instance_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_ec2 = MagicMock()
    fake_ec2.describe_instances.return_value = {
        "Reservations": [{
            "Instances": [{
                "Tags": [{"Key": "Name", "Value": "RandomOtherStack/Foo"}],
            }]
        }]
    }
    monkeypatch.setattr(handler, "_ec2", lambda: fake_ec2)
    res = handler.handler(
        _evt("POST", "/admin/nvr-control/reboot", body={"instance_id": "i-rogue"}),
        None,
    )
    assert res["statusCode"] == 403
    fake_ec2.reboot_instances.assert_not_called()


def test_reboot_allowlisted_instance(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_ec2 = MagicMock()
    fake_ec2.describe_instances.return_value = {
        "Reservations": [{
            "Instances": [{
                "Tags": [{"Key": "Name", "Value": "DemoNvrLive/NvrLive"}],
            }]
        }]
    }
    monkeypatch.setattr(handler, "_ec2", lambda: fake_ec2)
    res = handler.handler(
        _evt("POST", "/admin/nvr-control/reboot", body={"instance_id": "i-abc"}),
        None,
    )
    assert res["statusCode"] == 200
    fake_ec2.reboot_instances.assert_called_once_with(InstanceIds=["i-abc"])


def test_reboot_missing_instance_id() -> None:
    res = handler.handler(
        _evt("POST", "/admin/nvr-control/reboot", body={}),
        None,
    )
    assert res["statusCode"] == 400


def test_redeploy_unknown_thing_rejected() -> None:
    res = handler.handler(
        _evt("POST", "/admin/nvr-control/deploy", body={"thing_name": "rogue-thing"}),
        None,
    )
    assert res["statusCode"] == 400
