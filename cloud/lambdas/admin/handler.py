"""Admin API — NVR configuration + deployment management.

Routes (all require Cognito User Pool auth via API Gateway authorizer):
  GET  /admin/nvr/config                          → current Cameras JSON
  PUT  /admin/nvr/config                          → CreateDeployment with new JSON
  GET  /admin/nvr/deployments                     → last 10 deployments + status
  GET  /admin/nvr/deployment/{deploymentId}       → single deployment detail
  GET  /admin/nvr/presets                         → list of preset names
  POST /admin/nvr/presets/{name}/apply            → merge preset over current producer JSON
  GET  /admin/nvr/events/counts?minutes=5         → rolling event-type counts from DynamoDB

Environment:
  THING_GROUP_NAME      — deployment target (e.g. demo-nvr-group)
  EVENTS_TABLE_NAME     — demo-events
  COUNTS_TABLE_NAME     — demo-counts
  AWS_REGION            — injected by Lambda runtime

IAM required:
  iot:DescribeThingGroup
  greengrass:ListDeployments, greengrass:GetDeployment, greengrass:CreateDeployment
  dynamodb:Query, dynamodb:Scan on events + counts tables
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import time
from decimal import Decimal
from typing import Any

import boto3
from botocore.config import Config as BotoConfig

log = logging.getLogger()
log.setLevel(logging.INFO)

AWS_REGION = os.environ.get("AWS_REGION", "ap-northeast-2")
THING_GROUP_NAME = os.environ["THING_GROUP_NAME"]
EVENTS_TABLE_NAME = os.environ["EVENTS_TABLE_NAME"]
COUNTS_TABLE_NAME = os.environ["COUNTS_TABLE_NAME"]

_PRODUCER_COMPONENT = "com.demo.nvr.kvs.producer"
_INFERENCE_COMPONENT = "com.demo.nvr.yolo.inference"
_MANAGED_COMPONENTS = (_PRODUCER_COMPONENT, _INFERENCE_COMPONENT)

# Phase B: NVR Control allowlists. Tag values come from the CDK stacks
# (DemoNvrLive/NvrLive, DemoNvrRecorded/NvrInstance).
LIVE_NVR_INSTANCE_TAG = "DemoNvrLive/NvrLive"
RECORDED_NVR_INSTANCE_TAG = "DemoNvrRecorded/NvrInstance"
ALLOWED_INSTANCE_TAGS = {LIVE_NVR_INSTANCE_TAG, RECORDED_NVR_INSTANCE_TAG}

LIVE_THING_NAME = "nvr-live"
RECORDED_THING_NAME = "nvr-recorded"
ALLOWED_THINGS = {LIVE_THING_NAME, RECORDED_THING_NAME}

_boto_cfg = BotoConfig(retries={"mode": "standard", "max_attempts": 3})
_gg = boto3.client("greengrassv2", region_name=AWS_REGION, config=_boto_cfg)
_iot = boto3.client("iot", region_name=AWS_REGION, config=_boto_cfg)
_ddb = boto3.resource("dynamodb", region_name=AWS_REGION, config=_boto_cfg)

_events_tbl = _ddb.Table(EVENTS_TABLE_NAME)
_counts_tbl = _ddb.Table(COUNTS_TABLE_NAME)

# Lazy clients — only constructed when /admin/nvr-control/* is hit.
_ec2_client = None
_sts_client = None


def _ec2():
    global _ec2_client
    if _ec2_client is None:
        _ec2_client = boto3.client("ec2", region_name=AWS_REGION, config=_boto_cfg)
    return _ec2_client


def _account_id() -> str:
    """Lazy STS lookup to avoid Lambda cold-start cost when not used."""
    global _sts_client
    if _sts_client is None:
        _sts_client = boto3.client("sts", region_name=AWS_REGION, config=_boto_cfg)
    return _sts_client.get_caller_identity()["Account"]


# ────────── Presets ──────────
# Each preset supplies only the *inference* Cameras JSON. The producer Cameras
# list (which holds per-camera rtsp_url/IP) is taken from the current live
# deployment so IP rotations during NvrTestStack redeploys don't require a
# preset edit.
_WATCH_ITEMS = "bottle:1"
_PRESETS: dict[str, dict[str, Any]] = {
    "demo-quiet": {
        "description": "부스 점검용 — watch 만 켜서 MQTT 트래픽 최소화",
        "inference_by_camera": {
            "demo-street-recorded": {"modes": ["watch"], "watch_items": _WATCH_ITEMS},
            "demo-nvr-table": {"modes": ["watch"], "watch_items": _WATCH_ITEMS},
        },
    },
    "demo-crowd": {
        "description": "풀 시나리오 — 4 데모 시나리오 모두 Edge 공급",
        "inference_by_camera": {
            "demo-street-recorded": {
                "modes": ["count", "zone_dwell", "line_crossing"],
                "zones": [
                    {"zone": "entrance",  "rect": [0.05, 0.55, 0.35, 0.95], "threshold_seconds": 10},
                    {"zone": "sidewalk",  "rect": [0.35, 0.50, 0.75, 0.95], "threshold_seconds": 15},
                    {"zone": "crosswalk", "rect": [0.30, 0.30, 0.70, 0.55], "threshold_seconds": 8},
                ],
                "lines": [
                    # Phase B: 기본 street 데모 영상 기준 보도는 화면 하단 y=0.82,
                    # vehicle 오탐 제거 위해 subjects=person 전용 (nvr_test_stack 과 일치).
                    {"line_id": "entrance-line", "a": [0.0, 0.82], "b": [1.0, 0.82],
                     "in_side": "positive", "subjects": ["person"]},
                ],
            },
            "demo-nvr-table": {
                "modes": ["watch"],
                "watch_items": _WATCH_ITEMS,
            },
        },
    },
    "demo-fallback": {
        "description": "Edge 최소 — count 만. 나머지는 publish_fake_events.py 로 보강.",
        "inference_by_camera": {
            "demo-street-recorded": {"modes": ["count"]},
            "demo-nvr-table": {"modes": ["watch"], "watch_items": _WATCH_ITEMS},
        },
    },
}


# ────────── HTTP plumbing ──────────
def handler(event: dict[str, Any], _ctx: Any) -> dict[str, Any]:
    method = event.get("httpMethod", "GET")
    path = event.get("path", "")
    path_params = event.get("pathParameters") or {}
    qs = event.get("queryStringParameters") or {}
    body_raw = event.get("body") or ""

    if method == "OPTIONS":
        return _resp(204, "")

    try:
        body = json.loads(body_raw) if body_raw else {}
    except json.JSONDecodeError as e:
        return _resp(400, {"error": f"invalid JSON body: {e}"})

    try:
        # Dispatch
        if path == "/admin/nvr/config":
            if method == "GET":
                return _resp(200, get_current_config())
            if method == "PUT":
                return _resp(200, apply_config(body))
        if path == "/admin/nvr/deployments" and method == "GET":
            return _resp(200, list_deployments(limit=int(qs.get("limit", 10))))
        dep_id = path_params.get("deploymentId")
        if dep_id and path.endswith(f"/deployment/{dep_id}") and method == "GET":
            return _resp(200, get_deployment_detail(dep_id))
        if path == "/admin/nvr/presets" and method == "GET":
            return _resp(200, list_presets())
        preset_name = path_params.get("name")
        if preset_name and path.endswith(f"/presets/{preset_name}/apply") and method == "POST":
            return _resp(200, apply_preset(preset_name))
        if path == "/admin/nvr/events/counts" and method == "GET":
            return _resp(200, event_counts(int(qs.get("minutes", 5))))

        # Phase B: NVR Control plane (EC2 reboot, Greengrass redeploy).
        if path == "/admin/nvr-control" and method == "GET":
            return list_nvr_instances()
        if path == "/admin/nvr-control/reboot" and method == "POST":
            return reboot_nvr(body.get("instance_id", ""))
        if path == "/admin/nvr-control/deploy" and method == "POST":
            return redeploy_nvr(body.get("thing_name", ""))
    except KeyError as e:
        return _resp(400, {"error": f"missing field: {e}"})
    except ValueError as e:
        return _resp(400, {"error": str(e)})
    except Exception:  # noqa: BLE001
        log.exception("admin handler failure")
        return _resp(500, {"error": "internal error"})  # no raw exception to client

    return _resp(404, {"error": f"Unknown route {method} {path}"})


# ────────── Handlers ──────────
def _thing_group_arn() -> str:
    resp = _iot.describe_thing_group(thingGroupName=THING_GROUP_NAME)
    return resp["thingGroupArn"]


def _latest_deployment() -> dict[str, Any] | None:
    """Return the most recent deployment for the NVR thing group (or None)."""
    tg_arn = _thing_group_arn()
    resp = _gg.list_deployments(
        targetArn=tg_arn, historyFilter="ALL", maxResults=1
    )
    deps = resp.get("deployments", [])
    return deps[0] if deps else None


def get_current_config() -> dict[str, Any]:
    """Pull the live Greengrass deployment and parse Cameras JSON from
    both managed components. Returns a flat admin-friendly shape."""
    latest = _latest_deployment()
    if latest is None:
        return {
            "deployment": None,
            "producer_cameras": [],
            "inference_cameras": [],
            "component_versions": {},
        }
    detail = _gg.get_deployment(deploymentId=latest["deploymentId"])
    comps = detail.get("components", {}) or {}
    producer_cams = _parse_cameras(comps.get(_PRODUCER_COMPONENT))
    inference_cams = _parse_cameras(comps.get(_INFERENCE_COMPONENT))
    return {
        "deployment": {
            "deploymentId": latest["deploymentId"],
            "deploymentStatus": latest.get("deploymentStatus"),
            "creationTimestamp": _fmt_ts(latest.get("creationTimestamp")),
            "name": latest.get("deploymentName"),
        },
        "producer_cameras": producer_cams,
        "inference_cameras": inference_cams,
        "component_versions": {
            name: (comps.get(name) or {}).get("componentVersion", "")
            for name in _MANAGED_COMPONENTS
        },
    }


def _parse_cameras(component_cfg: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not component_cfg:
        return []
    merge = ((component_cfg.get("configurationUpdate") or {}).get("merge") or "")
    if not merge:
        return []
    try:
        merged = json.loads(merge) if isinstance(merge, str) else merge
    except json.JSONDecodeError:
        log.warning("configurationUpdate.merge is not valid JSON")
        return []
    cams = merged.get("Cameras") or "[]"
    # Cameras itself is stored as a JSON *string* (Greengrass merge quirk)
    try:
        parsed = json.loads(cams) if isinstance(cams, str) else cams
    except json.JSONDecodeError:
        return []
    return parsed if isinstance(parsed, list) else []


def apply_config(body: dict[str, Any]) -> dict[str, Any]:
    """Body schema:
        {
          "producer_cameras":  [ {camera_id, stream_name, rtsp_url} , … ],
          "inference_cameras": [ {camera_id, modes:[…], …} , … ],
          "component_versions": {  # optional; defaults to current
            "com.demo.nvr.kvs.producer": "1.0.4",
            "com.demo.nvr.yolo.inference": "1.0.4"
          }
        }
    """
    producer_cams = body.get("producer_cameras")
    inference_cams = body.get("inference_cameras")
    if not isinstance(producer_cams, list) or not isinstance(inference_cams, list):
        raise ValueError("producer_cameras and inference_cameras must be lists")
    _validate_producer_cameras(producer_cams)
    _validate_inference_cameras(inference_cams)
    versions = _resolve_versions(body.get("component_versions") or {})
    return _create_deployment(
        producer_cams=producer_cams,
        inference_cams=inference_cams,
        versions=versions,
        deployment_name=f"admin-apply-{_ts_compact()}",
    )


def list_presets() -> dict[str, Any]:
    return {
        "presets": [
            {"name": k, "description": v["description"]}
            for k, v in _PRESETS.items()
        ]
    }


def apply_preset(name: str) -> dict[str, Any]:
    if name not in _PRESETS:
        raise ValueError(f"unknown preset: {name}")
    current = get_current_config()
    producer_cams = current["producer_cameras"]
    if not producer_cams:
        raise ValueError(
            "no producer cameras in current deployment — apply a full config first"
        )
    preset = _PRESETS[name]["inference_by_camera"]
    inference_cams: list[dict[str, Any]] = []
    for p in producer_cams:
        cam_id = p["camera_id"]
        if cam_id not in preset:
            # skip cameras not covered by the preset
            continue
        inference_cams.append({"camera_id": cam_id, **preset[cam_id]})
    versions = _resolve_versions(current.get("component_versions") or {})
    return _create_deployment(
        producer_cams=producer_cams,
        inference_cams=inference_cams,
        versions=versions,
        deployment_name=f"preset-{name}-{_ts_compact()}",
    )


def list_deployments(limit: int = 10) -> dict[str, Any]:
    tg_arn = _thing_group_arn()
    resp = _gg.list_deployments(
        targetArn=tg_arn, historyFilter="ALL", maxResults=min(max(limit, 1), 50)
    )
    return {
        "deployments": [
            {
                "deploymentId": d["deploymentId"],
                "deploymentName": d.get("deploymentName"),
                "deploymentStatus": d.get("deploymentStatus"),
                "creationTimestamp": _fmt_ts(d.get("creationTimestamp")),
                "isLatestForTarget": d.get("isLatestForTarget", False),
            }
            for d in resp.get("deployments", [])
        ]
    }


def get_deployment_detail(deployment_id: str) -> dict[str, Any]:
    detail = _gg.get_deployment(deploymentId=deployment_id)
    return {
        "deploymentId": detail.get("deploymentId"),
        "deploymentName": detail.get("deploymentName"),
        "deploymentStatus": detail.get("deploymentStatus"),
        "creationTimestamp": _fmt_ts(detail.get("creationTimestamp")),
        "iotJobId": detail.get("iotJobId"),
        "iotJobArn": detail.get("iotJobArn"),
        "components": {
            k: {
                "componentVersion": v.get("componentVersion"),
                "cameras": _parse_cameras(v),
            }
            for k, v in (detail.get("components") or {}).items()
        },
    }


def event_counts(minutes: int) -> dict[str, Any]:
    """Aggregate DynamoDB events over the last `minutes` — by event_type and alert_type.
    Uses Scan with FilterExpression — demo scale (O(100) events/min)."""
    minutes = max(1, min(minutes, 60))
    now = int(time.time() * 1000)
    cutoff_epoch_s = (now / 1000) - minutes * 60
    cutoff_iso = dt.datetime.fromtimestamp(cutoff_epoch_s, tz=dt.timezone.utc) \
        .isoformat().replace("+00:00", "Z")

    event_counts: dict[str, int] = {}
    try:
        scan = _events_tbl.scan(
            FilterExpression="#ts >= :cut",
            ExpressionAttributeNames={"#ts": "timestamp"},
            ExpressionAttributeValues={":cut": cutoff_iso},
            Limit=500,
        )
        for item in scan.get("Items", []):
            et = item.get("event_type") or "unknown"
            event_counts[et] = event_counts.get(et, 0) + 1
    except Exception:  # noqa: BLE001
        log.exception("events scan failed")

    count_counts: dict[str, int] = {}
    try:
        scan = _counts_tbl.scan(
            FilterExpression="#ts >= :cut",
            ExpressionAttributeNames={"#ts": "timestamp"},
            ExpressionAttributeValues={":cut": cutoff_iso},
            Limit=500,
        )
        for item in scan.get("Items", []):
            et = item.get("direction") or item.get("line_id") or "line_crossing"
            count_counts[et] = count_counts.get(et, 0) + 1
    except Exception:  # noqa: BLE001
        log.exception("counts scan failed")

    return {
        "window_minutes": minutes,
        "events_by_type": event_counts,
        "counts_by_key": count_counts,
        "cutoff_iso": cutoff_iso,
    }


# ────────── Internals ──────────
def _resolve_versions(overrides: dict[str, Any]) -> dict[str, str]:
    # Default to whatever version is currently deployed; fall back to 1.0.4
    current = get_current_config().get("component_versions") or {}
    return {
        _PRODUCER_COMPONENT:  overrides.get(_PRODUCER_COMPONENT)
            or current.get(_PRODUCER_COMPONENT) or "1.0.4",
        _INFERENCE_COMPONENT: overrides.get(_INFERENCE_COMPONENT)
            or current.get(_INFERENCE_COMPONENT) or "1.0.4",
    }


def _create_deployment(
    *,
    producer_cams: list[dict[str, Any]],
    inference_cams: list[dict[str, Any]],
    versions: dict[str, str],
    deployment_name: str,
) -> dict[str, Any]:
    tg_arn = _thing_group_arn()
    components = {
        _PRODUCER_COMPONENT: {
            "componentVersion": versions[_PRODUCER_COMPONENT],
            "configurationUpdate": {
                "merge": json.dumps({
                    "Cameras": json.dumps(producer_cams),
                    "AwsRegion": AWS_REGION,
                })
            },
        },
        _INFERENCE_COMPONENT: {
            "componentVersion": versions[_INFERENCE_COMPONENT],
            "configurationUpdate": {
                "merge": json.dumps({
                    "Cameras": json.dumps(inference_cams),
                })
            },
        },
    }
    resp = _gg.create_deployment(
        targetArn=tg_arn,
        deploymentName=deployment_name,
        components=components,
    )
    return {
        "deploymentId": resp["deploymentId"],
        "iotJobId": resp.get("iotJobId"),
        "iotJobArn": resp.get("iotJobArn"),
        "deploymentName": deployment_name,
    }


_VALID_MODES = {"count", "watch", "zone_dwell", "line_crossing"}


def _validate_producer_cameras(cams: list[dict[str, Any]]) -> None:
    seen_ids = set()
    for i, c in enumerate(cams):
        for f in ("camera_id", "stream_name", "rtsp_url"):
            if not c.get(f):
                raise ValueError(f"producer_cameras[{i}].{f} is required")
        if c["camera_id"] in seen_ids:
            raise ValueError(f"duplicate camera_id: {c['camera_id']}")
        if not str(c["rtsp_url"]).startswith("rtsp://"):
            raise ValueError(f"rtsp_url must start with rtsp://: {c['rtsp_url']}")
        seen_ids.add(c["camera_id"])


def _validate_inference_cameras(cams: list[dict[str, Any]]) -> None:
    for i, c in enumerate(cams):
        if not c.get("camera_id"):
            raise ValueError(f"inference_cameras[{i}].camera_id is required")
        modes = c.get("modes") or []
        if not isinstance(modes, list) or not modes:
            raise ValueError(f"inference_cameras[{i}].modes must be non-empty list")
        for m in modes:
            if m not in _VALID_MODES:
                raise ValueError(
                    f"inference_cameras[{i}].modes has invalid mode '{m}' "
                    f"(valid: {sorted(_VALID_MODES)})"
                )


# ────────── NVR Control (Phase B) ──────────
def list_nvr_instances() -> dict[str, Any]:
    """Return Live + Recorded NVR EC2 metadata (no log content — keep response small)."""
    resp = _ec2().describe_instances(Filters=[
        {"Name": "tag:Name", "Values": list(ALLOWED_INSTANCE_TAGS)},
        {"Name": "instance-state-name",
         "Values": ["pending", "running", "stopping", "stopped", "rebooting"]},
    ])
    instances: list[dict[str, Any]] = []
    for reservation in resp.get("Reservations", []):
        for inst in reservation.get("Instances", []):
            tag_name = next(
                (t["Value"] for t in inst.get("Tags", []) if t["Key"] == "Name"),
                "",
            )
            instances.append({
                "instance_id": inst["InstanceId"],
                "name": tag_name,
                "state": inst["State"]["Name"],
                "private_ip": inst.get("PrivateIpAddress", ""),
                "public_ip": inst.get("PublicIpAddress", ""),
                "launch_time": _fmt_ts(inst.get("LaunchTime")),
            })
    return _resp(200, {"instances": instances})


def reboot_nvr(instance_id: str) -> dict[str, Any]:
    if not instance_id:
        return _resp(400, {"error": "instance_id required"})
    # Allowlist check: ensure tag is one of our NVR EC2s.
    resp = _ec2().describe_instances(InstanceIds=[instance_id])
    tags: list[str] = []
    for reservation in resp.get("Reservations", []):
        for inst in reservation.get("Instances", []):
            tags = [t["Value"] for t in inst.get("Tags", []) if t["Key"] == "Name"]
    if not any(t in ALLOWED_INSTANCE_TAGS for t in tags):
        return _resp(403, {"error": f"instance {instance_id} not in NVR allowlist"})
    _ec2().reboot_instances(InstanceIds=[instance_id])
    return _resp(200, {"instance_id": instance_id, "status": "rebooting"})


def redeploy_nvr(thing_name: str) -> dict[str, Any]:
    if thing_name not in ALLOWED_THINGS:
        return _resp(400, {"error": f"thing_name must be one of {sorted(ALLOWED_THINGS)}"})
    target_arn = f"arn:aws:iot:{AWS_REGION}:{_account_id()}:thing/{thing_name}"
    deployments = _gg.list_deployments(
        targetArn=target_arn,
        historyFilter="ALL",
    ).get("deployments", [])
    if not deployments:
        return _resp(404, {"error": f"no prior deployments for {thing_name}"})
    latest = deployments[0]
    detail = _gg.get_deployment(deploymentId=latest["deploymentId"])
    components = detail.get("components", {}) or {}
    new = _gg.create_deployment(
        targetArn=target_arn,
        deploymentName=f"redeploy-{thing_name}-{int(time.time())}",
        components=components,
    )
    return _resp(200, {
        "thing_name": thing_name,
        "deployment_id": new["deploymentId"],
    })


def _fmt_ts(ts: Any) -> str | None:
    if ts is None:
        return None
    if isinstance(ts, dt.datetime):
        return ts.isoformat()
    return str(ts)


def _ts_compact() -> str:
    return dt.datetime.utcnow().strftime("%Y%m%d%H%M%S")


def _resp(status: int, body: Any) -> dict[str, Any]:
    if body == "":
        payload = ""
    else:
        payload = json.dumps(body, default=_json_default)
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "GET,POST,PUT,OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type,Authorization",
        },
        "body": payload,
    }


def _json_default(o: Any) -> Any:
    if isinstance(o, Decimal):
        return float(o) if o % 1 else int(o)
    if isinstance(o, dt.datetime):
        return o.isoformat()
    return str(o)
