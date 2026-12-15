import json
from unittest.mock import MagicMock, patch
import pytest

@pytest.fixture(autouse=True)
def reset_globals():
    import handler
    handler._iot = None
    yield
    handler._iot = None

def _ddb_stream_record(alert_type, camera_id="cam-01", analysis_result="Alert detail"):
    return {"Records": [{"eventName": "INSERT", "dynamodb": {"NewImage": {"alert_type": {"S": alert_type}, "camera_id": {"S": camera_id}, "timestamp": {"S": "2026-04-09T12:00:00Z"}, "analysis_result": {"S": analysis_result}}}}]}

@patch("handler.boto3")
def test_publishes_alert_to_mqtt(mock_boto3):
    mock_iot_client = MagicMock()
    mock_iot_describe = MagicMock()
    mock_iot_describe.describe_endpoint.return_value = {"endpointAddress": "test.iot.ap-northeast-2.amazonaws.com"}
    mock_boto3.client.side_effect = lambda svc, **kw: (mock_iot_client if "endpoint_url" in kw else mock_iot_describe)
    from handler import handler
    handler(_ddb_stream_record("zone_dwell"), None)
    mock_iot_client.publish.assert_called_once()
    call_args = mock_iot_client.publish.call_args[1]
    assert call_args["topic"] == "demo/alert/zone_dwell"
    payload = json.loads(call_args["payload"])
    assert payload["alert_type"] == "zone_dwell"
    assert payload["camera_id"] == "cam-01"

@patch("handler.boto3")
def test_skips_remove_events(mock_boto3):
    mock_iot = MagicMock()
    mock_boto3.client.return_value = mock_iot
    event = {"Records": [{"eventName": "REMOVE", "dynamodb": {"NewImage": {}}}]}
    from handler import handler
    handler(event, None)
    mock_iot.publish.assert_not_called()

@patch("handler.boto3")
def test_publishes_to_correct_topic_per_alert_type(mock_boto3):
    mock_iot_client = MagicMock()
    mock_iot_describe = MagicMock()
    mock_iot_describe.describe_endpoint.return_value = {"endpointAddress": "test.iot.ap-northeast-2.amazonaws.com"}
    mock_boto3.client.side_effect = lambda svc, **kw: (mock_iot_client if "endpoint_url" in kw else mock_iot_describe)
    from handler import handler
    handler(_ddb_stream_record("night_intrusion", camera_id="cam-03"), None)
    call_args = mock_iot_client.publish.call_args[1]
    assert call_args["topic"] == "demo/alert/night_intrusion"
    payload = json.loads(call_args["payload"])
    assert payload["camera_id"] == "cam-03"
