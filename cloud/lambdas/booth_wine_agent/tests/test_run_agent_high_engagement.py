"""TDD: full 5-step happy path with still_moving=true."""
from __future__ import annotations
import json, sys
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import handler  # noqa: E402


def _high_engagement_event():
    return {
        "event_type": "wine_moved",
        "camera_id": "booth-bar-recorded",
        "cycle_id": "1715760000-highengagement",
        "detected_at": "2026-05-15T07:00:30Z",
        "still_moving": True,
        "heartbeat_summary": {"ticks_with_motion": 4, "total_moves": 7},
    }


def _wire_full_path(monkeypatch):
    """Mocks for KVS/remux/Pegasus that yield a happy-path Pegasus result."""
    monkeypatch.setattr(handler, "_claim_cycle", lambda t, c: True)
    monkeypatch.setattr(handler, "_fetch_clip_window",
                        lambda **kw: b"FAKE_MKV")
    monkeypatch.setattr(handler, "_remux_to_mp4", lambda mkv: b"FAKE_MP4")
    monkeypatch.setattr(handler, "_call_pegasus", lambda mp4: json.dumps({
        "situation": "두 와인 비교 중",
        "behavior": "12초간 들었다 놨다",
        "estimate": "결정 도움 필요",
        "action": "직원 안내 권장",
        "urgency": "medium",
        "confidence": 0.84,
    }))


def test_run_agent_5_step_emits_all_step_names(monkeypatch):
    iot = MagicMock(); ddb = MagicMock()
    _wire_full_path(monkeypatch)

    handler.run_agent(_high_engagement_event(), iot=iot, ddb_table=ddb)

    # Collect step names from agent_timeline publishes
    timeline_payloads = [
        json.loads(c.kwargs["payload"])
        for c in iot.publish.call_args_list
        if "/booth/agent_timeline" in c.kwargs["topic"]
    ]
    # The latest payload (after last _record) carries the cumulative event list
    latest_events = timeline_payloads[-1]["events"]
    tools = [e["tool"] for e in latest_events]
    assert tools == ["detect", "observe", "fetch_clip", "analyze", "notify"], \
        f"expected 5-step order, got {tools}"


def test_run_agent_5_step_publishes_guide_card_and_staff(monkeypatch):
    iot = MagicMock(); ddb = MagicMock()
    _wire_full_path(monkeypatch)

    handler.run_agent(_high_engagement_event(), iot=iot, ddb_table=ddb)

    topics = [c.kwargs["topic"] for c in iot.publish.call_args_list]
    assert any("/booth/guide_card" in t for t in topics)
    assert any("/booth/staff_notification" in t for t in topics)


def test_run_agent_5_step_logs_interaction_with_status_completed(monkeypatch):
    iot = MagicMock(); ddb = MagicMock()
    _wire_full_path(monkeypatch)

    handler.run_agent(_high_engagement_event(), iot=iot, ddb_table=ddb)

    # ddb.put_item 가 interaction row 를 status='completed' 로 기록
    items = [c.kwargs["Item"] for c in ddb.put_item.call_args_list]
    completed = [i for i in items if i.get("status") == "completed"]
    assert len(completed) == 1
    assert completed[0]["cycle_id"] == "1715760000-highengagement"
    assert completed[0]["camera_id"] == "booth-bar-recorded"
    assert completed[0]["analysis"]["urgency"] == "medium"


def test_run_agent_5_step_returns_completed_status(monkeypatch):
    iot = MagicMock(); ddb = MagicMock()
    _wire_full_path(monkeypatch)
    out = handler.run_agent(_high_engagement_event(), iot=iot, ddb_table=ddb)
    assert out["status"] == "completed"
    assert out["cycle_id"] == "1715760000-highengagement"
