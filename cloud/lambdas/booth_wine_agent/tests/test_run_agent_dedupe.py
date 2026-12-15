"""TDD for _claim_cycle: DynamoDB conditional put for cycle dedupe."""
from __future__ import annotations
import sys
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import handler  # noqa: E402


def _fake_ddb_ok():
    """DDB Table mock that accepts the put_item."""
    table = MagicMock()
    table.put_item = MagicMock(return_value={})
    return table


def _fake_ddb_conditional_fail():
    """DDB Table mock that raises ConditionalCheckFailedException."""
    import botocore.exceptions
    err = botocore.exceptions.ClientError(
        error_response={"Error": {"Code": "ConditionalCheckFailedException",
                                  "Message": "The conditional request failed"}},
        operation_name="PutItem",
    )
    table = MagicMock()
    table.put_item = MagicMock(side_effect=err)
    return table


def test_claim_cycle_first_call_returns_true():
    table = _fake_ddb_ok()
    assert handler._claim_cycle(table, "1715760000-abcdef123456") is True
    args, kwargs = table.put_item.call_args
    item = kwargs["Item"]
    assert item["interaction_id"] == "1715760000-abcdef123456"  # PK
    assert item["cycle_id"] == "1715760000-abcdef123456"        # convenience copy
    assert item["sk"] == "cycle"
    assert "opened_at" in item
    assert "ttl" in item
    assert kwargs["ConditionExpression"] == "attribute_not_exists(interaction_id)"


def test_claim_cycle_second_call_returns_false_on_conditional_fail():
    table = _fake_ddb_conditional_fail()
    assert handler._claim_cycle(table, "1715760000-abcdef123456") is False


def test_claim_cycle_reraises_on_other_client_error():
    import botocore.exceptions
    err = botocore.exceptions.ClientError(
        error_response={"Error": {"Code": "ProvisionedThroughputExceededException"}},
        operation_name="PutItem",
    )
    table = MagicMock()
    table.put_item = MagicMock(side_effect=err)
    import pytest
    with pytest.raises(botocore.exceptions.ClientError):
        handler._claim_cycle(table, "anycycle")


def test_run_agent_returns_duplicate_when_claim_fails(monkeypatch):
    """Integration: run_agent under duplicate cycle returns status=duplicate."""
    iot = MagicMock()
    ddb = MagicMock()
    monkeypatch.setattr(handler, "_claim_cycle", lambda table, cid: False)

    event = {
        "event_type": "wine_moved",
        "camera_id": "booth-bar-recorded",
        "cycle_id": "1715760000-abcdef123456",
        "detected_at": "2026-05-15T07:00:00Z",
        "still_moving": True,
        "heartbeat_summary": {"ticks_with_motion": 3, "total_moves": 5},
    }
    out = handler.run_agent(event, iot=iot, ddb_table=ddb)
    assert out["status"] == "duplicate"
    assert out["cycle_id"] == "1715760000-abcdef123456"
    # No KVS / Pegasus / publish should happen
    assert iot.publish.call_count == 1  # only agent_timeline emit_timeline("detect", duplicate) allowed
