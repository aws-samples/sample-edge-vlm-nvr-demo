"""Admin cameras Lambda — RTSP CRUD + IoT publish.

Routes (Cognito-guarded):
  PUT /admin/cameras/{name}/rtsp  body={"rtsp_url": "..."}
  GET /admin/cameras
"""
from __future__ import annotations

import json
import logging
import os
import re

import boto3

logger = logging.getLogger()
logger.setLevel(logging.INFO)

LIVE_CAMERAS = ["demo-street-live", "demo-booth-bar-live"]
RECORDED_CAMERAS = ["demo-street-recorded", "demo-booth-bar-recorded"]
LIVE_CMD_TOPIC = "demo/nvr/nvr-live/cmd/rtsp_reload"
SSM_PREFIX_LIVE = "/demo/nvr/live/rtsp/"
SSM_PREFIX_RECORDED = "/demo/nvr/recorded/rtsp/"
RTSP_RE = re.compile(r"^rtsp://[^\s]{3,500}$", re.IGNORECASE)
AWS_REGION = os.environ.get("AWS_REGION", "ap-northeast-2")

_ssm_client = None
_iot_client = None


def _ssm():
    global _ssm_client
    if _ssm_client is None:
        _ssm_client = boto3.client("ssm", region_name=AWS_REGION)
    return _ssm_client


def _iot():
    global _iot_client
    if _iot_client is None:
        _iot_client = boto3.client("iot-data", region_name=AWS_REGION)
    return _iot_client


def _resp(status, body):
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(body),
    }


def handler(event, _context):
    method = event.get("httpMethod")
    path = event.get("path", "")
    if method == "GET" and path == "/admin/cameras":
        return _list_cameras()
    if method == "PUT" and "/rtsp" in path:
        name = (event.get("pathParameters") or {}).get("name", "")
        try:
            body = json.loads(event.get("body") or "{}")
        except json.JSONDecodeError:
            return _resp(400, {"error": "invalid json"})
        return _put_rtsp(name, body.get("rtsp_url", ""))
    return _resp(404, {"error": "not found"})


def _put_rtsp(name: str, rtsp_url: str):
    if name not in LIVE_CAMERAS:
        return _resp(404, {"error": f"unknown live camera: {name}"})
    if not RTSP_RE.match(rtsp_url or ""):
        return _resp(400, {"error": "rtsp_url failed validation"})
    ssm_name = f"{SSM_PREFIX_LIVE}{name}"
    _ssm().put_parameter(
        Name=ssm_name, Value=rtsp_url,
        Type="String", Overwrite=True,
    )
    _iot().publish(
        topic=LIVE_CMD_TOPIC,
        qos=1,
        payload=json.dumps({"camera": name}).encode("utf-8"),
    )
    return _resp(200, {"camera": name, "rtsp_url": rtsp_url})


def _list_cameras():
    names = (
        [f"{SSM_PREFIX_LIVE}{c}" for c in LIVE_CAMERAS]
        + [f"{SSM_PREFIX_RECORDED}{c}" for c in RECORDED_CAMERAS]
    )
    resp = _ssm().get_parameters(Names=names)
    by_name = {p["Name"]: p["Value"] for p in resp.get("Parameters", [])}
    return _resp(200, {
        "live": [
            {"name": c, "rtsp_url": by_name.get(f"{SSM_PREFIX_LIVE}{c}", "")}
            for c in LIVE_CAMERAS
        ],
        "recorded": [
            {"name": c, "rtsp_url": by_name.get(f"{SSM_PREFIX_RECORDED}{c}", "")}
            for c in RECORDED_CAMERAS
        ],
    })
