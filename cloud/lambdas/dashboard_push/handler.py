import json
import logging
import boto3

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)
_iot = None

def _get_iot_client():
    global _iot
    if _iot is None:
        client = boto3.client("iot")
        endpoint = client.describe_endpoint(endpointType="iot:Data-ATS")
        _iot = boto3.client("iot-data", endpoint_url=f"https://{endpoint['endpointAddress']}")
    return _iot

def handler(event, context):
    for record in event["Records"]:
        if record["eventName"] != "INSERT":
            continue
        new_image = record["dynamodb"].get("NewImage", {})
        alert_type = new_image.get("alert_type", {}).get("S", "")
        camera_id = new_image.get("camera_id", {}).get("S", "")
        timestamp = new_image.get("timestamp", {}).get("S", "")
        analysis_result = new_image.get("analysis_result", {}).get("S", "")
        logger.info("Pushing alert to dashboard: %s from %s", alert_type, camera_id)
        _get_iot_client().publish(
            topic=f"demo/alert/{alert_type}",
            payload=json.dumps({"alert_type": alert_type, "camera_id": camera_id, "timestamp": timestamp, "analysis_result": analysis_result}),
        )
