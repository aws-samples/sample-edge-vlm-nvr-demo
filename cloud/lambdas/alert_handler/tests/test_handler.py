import os
from unittest.mock import MagicMock, patch
import pytest

@pytest.fixture(autouse=True)
def env_vars():
    os.environ["STAFF_TOPIC_ARN"] = "arn:aws:sns:ap-northeast-2:123:demo-staff-alert"
    os.environ["SECURITY_TOPIC_ARN"] = "arn:aws:sns:ap-northeast-2:123:demo-security-alert"
    os.environ["ALERTS_TABLE_NAME"] = "demo-alerts"
    yield
    for k in ("STAFF_TOPIC_ARN", "SECURITY_TOPIC_ARN", "ALERTS_TABLE_NAME"):
        os.environ.pop(k, None)

@pytest.fixture(autouse=True)
def reset_globals():
    import handler
    handler._sns = None
    handler._dynamodb = None
    yield
    handler._sns = None
    handler._dynamodb = None

def _ddb_stream_record(event_type, camera_id="cam-01", analysis_result="Alert triggered"):
    return {"Records": [{"eventName": "INSERT", "dynamodb": {"NewImage": {"camera_id": {"S": camera_id}, "timestamp": {"S": "2026-04-09T12:00:00Z"}, "event_type": {"S": event_type}, "analysis_result": {"S": analysis_result}}}}]}

@patch("handler.boto3")
def test_zone_dwell_publishes_to_staff_topic(mock_boto3):
    mock_sns = MagicMock()
    mock_table = MagicMock()
    mock_ddb = MagicMock()
    mock_ddb.Table.return_value = mock_table
    mock_boto3.client.return_value = mock_sns
    mock_boto3.resource.return_value = mock_ddb
    from handler import handler
    handler(_ddb_stream_record("zone_dwell"), None)
    mock_sns.publish.assert_called_once()
    assert mock_sns.publish.call_args[1]["TopicArn"] == "arn:aws:sns:ap-northeast-2:123:demo-staff-alert"

@patch("handler.boto3")
def test_writes_alert_to_alerts_table(mock_boto3):
    mock_sns = MagicMock()
    mock_table = MagicMock()
    mock_ddb = MagicMock()
    mock_ddb.Table.return_value = mock_table
    mock_boto3.client.return_value = mock_sns
    mock_boto3.resource.return_value = mock_ddb
    from handler import handler
    handler(_ddb_stream_record("zone_dwell", camera_id="cam-02"), None)
    mock_ddb.Table.assert_called_with("demo-alerts")
    item = mock_table.put_item.call_args[1]["Item"]
    assert item["alert_type"] == "zone_dwell"
    assert item["camera_id"] == "cam-02"

@patch("handler.boto3")
def test_skips_line_crossing_no_alert(mock_boto3):
    mock_sns = MagicMock()
    mock_boto3.client.return_value = mock_sns
    mock_boto3.resource.return_value = MagicMock()
    from handler import handler
    handler(_ddb_stream_record("line_crossing"), None)
    mock_sns.publish.assert_not_called()

@patch("handler.boto3")
def test_skips_remove_events(mock_boto3):
    mock_sns = MagicMock()
    mock_boto3.client.return_value = mock_sns
    event = {"Records": [{"eventName": "REMOVE", "dynamodb": {"NewImage": {}}}]}
    from handler import handler
    handler(event, None)
    mock_sns.publish.assert_not_called()
