"""TDD for _extract_event_fields: parse new wine_moved payload safely."""
from __future__ import annotations
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import handler  # noqa: E402
import pytest


def test_extract_full_payload():
    event = {
        "event_type": "wine_moved",
        "camera_id": "booth-bar-recorded",
        "cycle_id": "1715760000-abcdef123456",
        "detected_at": "2026-05-15T07:00:00Z",
        "still_moving": True,
        "heartbeat_summary": {"ticks_with_motion": 3, "total_moves": 5},
    }
    fields = handler._extract_event_fields(event)
    assert fields["cycle_id"] == "1715760000-abcdef123456"
    assert fields["camera_id"] == "booth-bar-recorded"
    assert fields["detected_at"] == "2026-05-15T07:00:00Z"
    assert fields["still_moving"] is True
    assert fields["ticks_with_motion"] == 3
    assert fields["total_moves"] == 5


def test_extract_missing_still_moving_defaults_false():
    event = {
        "event_type": "wine_moved",
        "camera_id": "booth-bar-recorded",
        "cycle_id": "x",
        "detected_at": "2026-05-15T07:00:00Z",
    }
    fields = handler._extract_event_fields(event)
    assert fields["still_moving"] is False
    assert fields["ticks_with_motion"] == 0
    assert fields["total_moves"] == 0


def test_extract_truthy_still_moving_coerced_to_bool():
    """still_moving=1 (int) should become True; "false" (string) → False."""
    e1 = {"event_type": "wine_moved", "camera_id": "c",
          "cycle_id": "x", "detected_at": "t", "still_moving": 1}
    e2 = {"event_type": "wine_moved", "camera_id": "c",
          "cycle_id": "x", "detected_at": "t", "still_moving": "false"}
    assert handler._extract_event_fields(e1)["still_moving"] is True
    assert handler._extract_event_fields(e2)["still_moving"] is False


def test_extract_missing_cycle_id_raises():
    event = {"event_type": "wine_moved", "camera_id": "c",
             "detected_at": "t", "still_moving": True}
    with pytest.raises(ValueError, match="cycle_id"):
        handler._extract_event_fields(event)


def test_extract_partial_heartbeat_summary():
    """heartbeat_summary present but missing one key → defaults 0."""
    event = {
        "event_type": "wine_moved",
        "camera_id": "c",
        "cycle_id": "x",
        "detected_at": "t",
        "still_moving": True,
        "heartbeat_summary": {"ticks_with_motion": 2},  # total_moves 누락
    }
    fields = handler._extract_event_fields(event)
    assert fields["ticks_with_motion"] == 2
    assert fields["total_moves"] == 0


from unittest.mock import MagicMock


def test_observe_step_emits_timeline_with_still_engaged_true():
    iot = MagicMock()
    fields = {
        "cycle_id": "x", "camera_id": "c",
        "detected_at": "t", "still_moving": True,
        "ticks_with_motion": 3, "total_moves": 5,
    }
    events: list[dict] = []
    handler._observe(events, iot, fields, started_at=0.0)
    # emit_timeline 호출 결과를 events 에 누적
    assert events[-1]["tool"] == "observe"
    assert events[-1]["result"]["still_engaged"] is True
    assert events[-1]["result"]["ticks_with_motion"] == 3
    # IoT publish 도 한 번
    assert iot.publish.call_count == 1


def test_observe_step_emits_still_engaged_false_for_low_motion():
    iot = MagicMock()
    fields = {
        "cycle_id": "x", "camera_id": "c",
        "detected_at": "t", "still_moving": False,
        "ticks_with_motion": 0, "total_moves": 0,
    }
    events: list[dict] = []
    handler._observe(events, iot, fields, started_at=0.0)
    assert events[-1]["result"]["still_engaged"] is False
