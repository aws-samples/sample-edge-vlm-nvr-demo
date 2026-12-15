import json
import os
from unittest.mock import MagicMock, patch
import pytest

@pytest.fixture(autouse=True)
def env_vars():
    os.environ["EVENTS_TABLE_NAME"] = "demo-events"
    os.environ["COUNTS_TABLE_NAME"] = "demo-counts"
    os.environ["ALERTS_TABLE_NAME"] = "demo-alerts"
    yield
    for k in ("EVENTS_TABLE_NAME", "COUNTS_TABLE_NAME", "ALERTS_TABLE_NAME"):
        os.environ.pop(k, None)

@pytest.fixture(autouse=True)
def reset_globals():
    import handler
    handler._dynamodb = None
    yield
    handler._dynamodb = None

def _api_event(path, params=None):
    return {"path": path, "httpMethod": "GET", "queryStringParameters": params}

@patch("handler.boto3")
def test_get_events_by_camera_id(mock_boto3):
    mock_table = MagicMock()
    mock_table.query.return_value = {"Items": [{"camera_id": "cam-01", "event_type": "zone_dwell", "timestamp": "t1"}]}
    mock_ddb = MagicMock()
    mock_ddb.Table.return_value = mock_table
    mock_boto3.resource.return_value = mock_ddb
    from handler import handler
    response = handler(_api_event("/events", {"camera_id": "cam-01"}), None)
    assert response["statusCode"] == 200
    body = json.loads(response["body"])
    assert len(body) == 1
    assert body[0]["camera_id"] == "cam-01"
    mock_ddb.Table.assert_called_with("demo-events")

@patch("handler.boto3")
def test_get_events_scan_all(mock_boto3):
    mock_table = MagicMock()
    mock_table.scan.return_value = {"Items": [{"camera_id": "cam-01"}, {"camera_id": "cam-02"}]}
    mock_ddb = MagicMock()
    mock_ddb.Table.return_value = mock_table
    mock_boto3.resource.return_value = mock_ddb
    from handler import handler
    response = handler(_api_event("/events"), None)
    body = json.loads(response["body"])
    assert len(body) == 2

@patch("handler.boto3")
def test_get_counts_by_line_id(mock_boto3):
    mock_table = MagicMock()
    mock_table.query.return_value = {"Items": [{"line_id": "passerby-line", "count_total": 42}]}
    mock_ddb = MagicMock()
    mock_ddb.Table.return_value = mock_table
    mock_boto3.resource.return_value = mock_ddb
    from handler import handler
    response = handler(_api_event("/counts", {"line_id": "passerby-line"}), None)
    assert response["statusCode"] == 200
    body = json.loads(response["body"])
    assert body[0]["count_total"] == 42
    mock_ddb.Table.assert_called_with("demo-counts")

@patch("handler.boto3")
def test_get_alerts_scan(mock_boto3):
    mock_table = MagicMock()
    mock_table.scan.return_value = {"Items": [{"alert_type": "zone_dwell"}]}
    mock_ddb = MagicMock()
    mock_ddb.Table.return_value = mock_table
    mock_boto3.resource.return_value = mock_ddb
    from handler import handler
    response = handler(_api_event("/alerts"), None)
    body = json.loads(response["body"])
    assert len(body) == 1
    mock_ddb.Table.assert_called_with("demo-alerts")

def test_unknown_path_returns_404():
    from handler import handler
    response = handler(_api_event("/unknown"), None)
    assert response["statusCode"] == 404

def test_response_has_cors_headers():
    from handler import handler
    response = handler(_api_event("/unknown"), None)
    assert response["headers"]["Access-Control-Allow-Origin"] == "*"
