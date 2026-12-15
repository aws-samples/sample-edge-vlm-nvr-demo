import json
import logging
import os
import boto3

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

SNS_TOPIC_MAP = {
    "zone_dwell": os.environ.get("STAFF_TOPIC_ARN", ""),
    "night_intrusion": os.environ.get("SECURITY_TOPIC_ARN", ""),
}
ALERTS_TABLE = os.environ.get("ALERTS_TABLE_NAME", "demo-alerts")
_sns = None
_dynamodb = None

def _get_sns():
    global _sns
    if _sns is None:
        _sns = boto3.client("sns")
    return _sns

def _get_dynamodb():
    global _dynamodb
    if _dynamodb is None:
        _dynamodb = boto3.resource("dynamodb")
    return _dynamodb

def handler(event, context):
    for record in event["Records"]:
        if record["eventName"] not in ("INSERT", "MODIFY"):
            continue
        new_image = record["dynamodb"].get("NewImage", {})
        event_type = new_image.get("event_type", {}).get("S", "")
        camera_id = new_image.get("camera_id", {}).get("S", "")
        timestamp = new_image.get("timestamp", {}).get("S", "")
        analysis_result = new_image.get("analysis_result", {}).get("S", "")
        topic_arn = SNS_TOPIC_MAP.get(event_type)
        if not topic_arn:
            continue
        logger.info("Publishing alert: %s from %s", event_type, camera_id)
        _get_sns().publish(
            TopicArn=topic_arn,
            Subject=f"[{event_type}] Alert from {camera_id}",
            Message=json.dumps({"event_type": event_type, "camera_id": camera_id, "timestamp": timestamp, "analysis_result": analysis_result}),
        )
        _get_dynamodb().Table(ALERTS_TABLE).put_item(
            Item={"alert_type": event_type, "timestamp": timestamp, "camera_id": camera_id, "analysis_result": analysis_result}
        )
