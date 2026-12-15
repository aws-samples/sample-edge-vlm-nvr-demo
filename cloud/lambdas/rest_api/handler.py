import json
import logging
import os
import boto3
from boto3.dynamodb.conditions import Key

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

EVENTS_TABLE = os.environ.get("EVENTS_TABLE_NAME", "demo-events")
COUNTS_TABLE = os.environ.get("COUNTS_TABLE_NAME", "demo-counts")
ALERTS_TABLE = os.environ.get("ALERTS_TABLE_NAME", "demo-alerts")
_dynamodb = None

def _get_dynamodb():
    global _dynamodb
    if _dynamodb is None:
        _dynamodb = boto3.resource("dynamodb")
    return _dynamodb

def handler(event, context):
    path = event.get("path", "/")
    params = event.get("queryStringParameters") or {}
    try:
        if path == "/events":
            return _get_events(params)
        elif path == "/counts":
            return _get_counts(params)
        elif path == "/alerts":
            return _get_alerts(params)
        else:
            return _response(404, {"error": "Not found"})
    except Exception:  # noqa: BLE001  -- generic error, details to logs only
        logger.exception("rest_api handler failure")
        return _response(500, {"error": "internal error"})

def _get_events(params):
    table = _get_dynamodb().Table(EVENTS_TABLE)
    camera_id = params.get("camera_id")
    if camera_id:
        result = table.query(KeyConditionExpression=Key("camera_id").eq(camera_id))
    else:
        result = table.scan()
    return _response(200, result["Items"])

def _get_counts(params):
    table = _get_dynamodb().Table(COUNTS_TABLE)
    line_id = params.get("line_id")
    if line_id:
        result = table.query(KeyConditionExpression=Key("line_id").eq(line_id))
    else:
        result = table.scan()
    return _response(200, result["Items"])

def _get_alerts(params):
    table = _get_dynamodb().Table(ALERTS_TABLE)
    alert_type = params.get("alert_type")
    if alert_type:
        result = table.query(KeyConditionExpression=Key("alert_type").eq(alert_type))
    else:
        result = table.scan()
    return _response(200, result["Items"])

def _response(status, body):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
        "body": json.dumps(body, default=str),
    }
