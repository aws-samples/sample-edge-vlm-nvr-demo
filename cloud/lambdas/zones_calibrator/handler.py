# cloud/lambdas/zones_calibrator/handler.py
"""Routes /api/zones/suggest and /api/zones/apply.
"""
import json
import logging
import os
import base64

import boto3

import bedrock_vision
import greengrass_deploy

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Both are injected by the CDK FunctionsStack (see infra/stacks/functions_stack.py).
_THING_GROUP_ARN = os.environ.get("THING_GROUP_ARN", "")
_SNAPSHOT_BUCKET = os.environ.get("SNAPSHOT_BUCKET", "")

_gg = None
_s3 = None


def _get_gg_client():
    global _gg
    if _gg is None:
        _gg = boto3.client("greengrassv2")
    return _gg


def _get_s3_client():
    global _s3
    if _s3 is None:
        _s3 = boto3.client("s3")
    return _s3


def _ok(status: int, payload: dict) -> dict:
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
        "body": json.dumps(payload, ensure_ascii=False),
    }


def lambda_handler(event, _ctx):
    path = event.get("resource") or event.get("path") or ""
    body = json.loads(event.get("body") or "{}")
    if path.endswith("/zones/suggest"):
        return _suggest(body)
    if path.endswith("/zones/apply"):
        return _apply(body)
    if path.endswith("/zones/snapshot"):
        return _snapshot(body)
    return _ok(404, {"error": "not_found"})


def _snapshot(body: dict):
    """Return the latest pre-overlay raw frame the edge has uploaded to S3.

    The edge component (street.analyze 1.1.3+) writes
    s3://{SNAPSHOT_BUCKET}/snapshots/{thing}/latest.jpg every 5 minutes.
    """
    thing = body.get("thing")
    if not thing:
        return _ok(400, {"error": "thing required", "code": "BAD_INPUT"})
    key = f"snapshots/{thing}/latest.jpg"
    try:
        obj = _get_s3_client().get_object(Bucket=_SNAPSHOT_BUCKET, Key=key)
        data = obj["Body"].read()
    except Exception as e:
        # Edge hasn't uploaded yet (first 5 minutes after boot) or thing typo
        logger.warning("snapshot fetch failed: %s | bucket=%s key=%s",
                       e, _SNAPSHOT_BUCKET, key)
        return _ok(404, {"error": "snapshot not ready yet — wait for the edge "
                                  "to upload (up to 5 min after boot, or use admin "
                                  "Deployments tab to redeploy street.analyze)",
                         "code": "NO_SNAPSHOT"})
    return _ok(200, {"image_b64": base64.b64encode(data).decode("ascii")})


def _suggest(body: dict):
    image_b64 = body.get("image_b64")
    if not image_b64:
        return _ok(400, {"error": "image_b64 required", "code": "BAD_IMAGE"})
    try:
        base64.b64decode(image_b64, validate=True)
    except Exception:
        return _ok(400, {"error": "invalid base64", "code": "BAD_IMAGE"})
    # Optional free-form operator hint appended to the base vision prompt.
    user_hint = body.get("prompt")
    if user_hint is not None and not isinstance(user_hint, str):
        return _ok(400, {"error": "prompt must be a string", "code": "BAD_PROMPT"})
    try:
        raw, latency = bedrock_vision.invoke(image_b64, user_hint=user_hint)
    except Exception as e:
        logger.exception("bedrock invoke failed: %s", e)
        return _ok(503, {"error": str(e), "code": "BEDROCK_FAIL"})
    try:
        out = bedrock_vision.parse_zones_response(raw)
        bedrock_vision.validate_zones(out)
    except (json.JSONDecodeError, bedrock_vision.ZonesValidationError) as e:
        logger.warning("invalid bedrock response: %s | head=%r", e, raw[:200])
        return _ok(502, {"error": str(e), "code": "BAD_AI_RESPONSE",
                         "raw_head": raw[:200]})
    return _ok(200, {
        **out,
        "model": bedrock_vision.CLAUDE_MODEL_ID,
        "model_latency_ms": latency,
    })


def _apply(body: dict):
    zones = body.get("zones")
    line_pass = body.get("line_pass")
    if not zones or not line_pass:
        return _ok(400, {"error": "zones and line_pass required", "code": "BAD_INPUT"})
    try:
        bedrock_vision.validate_zones({"zones": zones, "line_pass": line_pass})
    except bedrock_vision.ZonesValidationError as e:
        return _ok(400, {"error": str(e), "code": "INVALID_ZONES"})
    try:
        result = greengrass_deploy.apply_zones(
            client=_get_gg_client(),
            target_arn=_THING_GROUP_ARN,
            zones=zones, line_pass=line_pass,
        )
    except Exception as e:
        logger.exception("create-deployment failed: %s", e)
        return _ok(503, {"error": str(e), "code": "GG_DEPLOY_FAIL"})
    return _ok(200, {
        "deploymentId": result.get("deploymentId"),
        "iotJobId": result.get("iotJobId"),
    })
