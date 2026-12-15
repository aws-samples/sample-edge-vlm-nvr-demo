"""Unit tests for booth_wine_agent.handler."""
from __future__ import annotations
import json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import handler  # noqa: E402


def test_parse_pegasus_output_happy_path():
    raw = json.dumps({
        "situation": "두 와인 비교 중",
        "behavior": "12초간 들었다 놨다",
        "picked_wine": "C",
        "engagement": "compare",
        "estimate": "결정 도움 필요",
        "action": "직원 안내 권장",
        "urgency": "medium",
        "confidence": 0.84,
    })
    out = handler.parse_pegasus_output(raw)
    assert out["situation"] == "두 와인 비교 중"
    assert out["urgency"] == "medium"
    assert out["picked_wine"] == "C"
    assert out["engagement"] == "compare"
    assert out["confidence"] == 0.84
    assert out["fallback"] is False


def test_parse_pegasus_output_clamps_invalid_picked_wine():
    raw = json.dumps({
        "situation": "x", "behavior": "y", "estimate": "z", "action": "a",
        "urgency": "low", "confidence": 0.5,
        "picked_wine": "Z",  # invalid
        "engagement": "WRONG",  # invalid
    })
    out = handler.parse_pegasus_output(raw)
    assert out["picked_wine"] == "unknown"
    assert out["engagement"] == "leave"


def test_parse_pegasus_output_defaults_missing_new_fields():
    """Backward compat: pre-2026-05 prompts didn't return picked_wine/
    engagement. Parser must fill safe defaults rather than fall back."""
    raw = json.dumps({
        "situation": "x", "behavior": "y", "estimate": "z", "action": "a",
        "urgency": "low", "confidence": 0.5,
    })
    out = handler.parse_pegasus_output(raw)
    assert out["fallback"] is False
    assert out["picked_wine"] == "unknown"
    assert out["engagement"] == "leave"


def test_parse_pegasus_output_handles_fenced_json():
    raw = "```json\n" + json.dumps({
        "situation": "고민 중",
        "behavior": "머묾",
        "estimate": "도움 필요",
        "action": "안내",
        "urgency": "low",
        "confidence": 0.5,
    }) + "\n```"
    out = handler.parse_pegasus_output(raw)
    assert out["urgency"] == "low"
    assert out["fallback"] is False


def test_parse_pegasus_output_falls_back_on_garbage():
    out = handler.parse_pegasus_output("not json at all")
    assert out["fallback"] is True
    assert out["urgency"] == "low"
    assert "수동 확인" in out["action"]


def test_parse_pegasus_output_clamps_invalid_urgency():
    raw = json.dumps({
        "situation": "x", "behavior": "y", "estimate": "z",
        "action": "a", "urgency": "EXTREME", "confidence": 0.9,
    })
    out = handler.parse_pegasus_output(raw)
    assert out["urgency"] == "low"  # invalid → clamp to low
    assert out["fallback"] is False  # but other fields kept


def test_parse_pegasus_output_clamps_confidence():
    raw = json.dumps({
        "situation": "x", "behavior": "y", "estimate": "z",
        "action": "a", "urgency": "low", "confidence": 1.5,
    })
    out = handler.parse_pegasus_output(raw)
    assert 0.0 <= out["confidence"] <= 1.0


def test_build_guide_card_includes_all_fields():
    analysis = {
        "situation": "두 와인 비교 중",
        "behavior": "12초간 들었다 놨다",
        "picked_wine": "C",
        "engagement": "compare",
        "estimate": "결정 도움 필요",
        "action": "직원 안내 권장",
        "urgency": "medium",
        "confidence": 0.84,
        "fallback": False,
    }
    out = handler.build_guide_card(
        analysis, captured_at="2026-05-14T07:00:00Z"
    )
    assert out["situation"] == "두 와인 비교 중"
    assert out["urgency"] == "medium"
    assert out["confidence"] == 0.84
    assert out["fallback"] is False
    assert out["captured_at"] == "2026-05-14T07:00:00Z"
    assert out["picked_wine"] == "C"
    assert out["engagement"] == "compare"
    assert out["picked_wine_meta"]["name"] == "Voerzio Barolo 2021"
    assert "display_id" in out


def test_build_guide_card_omits_meta_when_picked_unknown():
    analysis = {
        "situation": "x", "behavior": "y",
        "picked_wine": "unknown", "engagement": "leave",
        "estimate": "z", "action": "a",
        "urgency": "low", "confidence": 0.5, "fallback": False,
    }
    out = handler.build_guide_card(analysis, captured_at="t")
    assert out["picked_wine"] == "unknown"
    assert "picked_wine_meta" not in out


def test_build_guide_card_omits_still_moving_when_unset():
    analysis = {
        "situation": "x", "behavior": "y", "estimate": "z",
        "action": "a", "urgency": "low", "confidence": 0.5, "fallback": False,
    }
    out = handler.build_guide_card(analysis, captured_at="t")
    assert "still_moving" not in out


def test_build_guide_card_carries_still_moving_true():
    analysis = {
        "situation": "x", "behavior": "y", "estimate": "z",
        "action": "a", "urgency": "low", "confidence": 0.5, "fallback": False,
    }
    out = handler.build_guide_card(analysis, captured_at="t", still_moving=True)
    assert out["still_moving"] is True


def test_build_guide_card_carries_still_moving_false():
    analysis = {
        "situation": "x", "behavior": "y", "estimate": "z",
        "action": "a", "urgency": "low", "confidence": 0.5, "fallback": False,
    }
    out = handler.build_guide_card(analysis, captured_at="t", still_moving=False)
    assert out["still_moving"] is False


def test_build_staff_notification_omits_when_low_confidence():
    analysis = {
        "situation": "?", "behavior": "?", "estimate": "?",
        "action": "?", "urgency": "low", "confidence": 0.1,
        "fallback": False,
    }
    out = handler.build_staff_notification(
        analysis, captured_at="2026-05-14T07:00:00Z", camera_id="booth-bar"
    )
    assert out is None  # low confidence → no staff alert


def test_build_staff_notification_includes_alert_id_and_actions():
    analysis = {
        "situation": "두 와인 비교 중",
        "behavior": "12초간 들었다 놨다",
        "picked_wine": "C",
        "engagement": "compare",
        "estimate": "결정 도움 필요",
        "action": "직원 안내 권장",
        "urgency": "medium",
        "confidence": 0.84,
        "fallback": False,
    }
    out = handler.build_staff_notification(
        analysis, captured_at="2026-05-14T07:00:00Z", camera_id="booth-bar"
    )
    assert out is not None
    assert "alert_id" in out
    assert out["urgency"] == "medium"
    assert out["location"] == "와인 코너 (BarCam)"
    assert out["actions_offered"] == ["respond_now", "snooze", "ignore"]
    assert "Voerzio Barolo 2021" in out["summary"]  # wine name baked in
    assert "compare" in out["summary"]
    assert out["picked_wine"] == "C"
    assert out["picked_wine_meta"]["name"] == "Voerzio Barolo 2021"
    assert out["engagement"] == "compare"


def test_guide_card_and_staff_notification_have_distinct_ids():
    analysis = {
        "situation": "x", "behavior": "y",
        "picked_wine": "A", "engagement": "decide",
        "estimate": "z",
        "action": "a", "urgency": "high", "confidence": 0.9,
        "fallback": False,
    }
    g = handler.build_guide_card(analysis, captured_at="t")
    s = handler.build_staff_notification(analysis, captured_at="t", camera_id="booth-bar")
    assert g["display_id"] != s["alert_id"]


from unittest.mock import MagicMock


def _fake_event():
    return {
        "event_type": "wine_moved",
        "camera_id": "booth-bar",
        "cycle_id": "1715760000-faketestcycle",
        "detected_at": "2026-05-14T07:00:00Z",
        "still_moving": True,
        "heartbeat_summary": {"ticks_with_motion": 3, "total_moves": 5},
        "thing": "nvr-live",
    }


def test_run_agent_happy_path_publishes_three_topics(monkeypatch):
    iot = MagicMock(); ddb = MagicMock()
    monkeypatch.setattr(handler, "_claim_cycle", lambda t, c: True)
    monkeypatch.setattr(handler, "_fetch_clip_window", lambda **kw: b"FAKE_MKV")
    monkeypatch.setattr(handler, "_remux_to_mp4", lambda b: b"FAKE_MP4")
    monkeypatch.setattr(handler, "_call_pegasus", lambda mp4: json.dumps({
        "situation": "두 와인 비교 중",
        "behavior": "12초간 들었다 놨다",
        "estimate": "결정 도움 필요",
        "action": "직원 안내 권장",
        "urgency": "medium",
        "confidence": 0.84,
    }))
    result = handler.run_agent(_fake_event(), iot=iot, ddb_table=ddb)
    topics = [c.kwargs["topic"] for c in iot.publish.call_args_list]
    assert any("/booth/guide_card" in t for t in topics)
    assert any("/booth/staff_notification" in t for t in topics)
    assert any("/booth/agent_timeline" in t for t in topics)
    assert ddb.put_item.called
    assert result["analysis"]["urgency"] == "medium"
    assert result["fallback"] is False
    assert result["status"] == "completed"


def test_run_agent_low_confidence_skips_staff_notification(monkeypatch):
    iot = MagicMock(); ddb = MagicMock()
    monkeypatch.setattr(handler, "_claim_cycle", lambda t, c: True)
    monkeypatch.setattr(handler, "_fetch_clip_window", lambda **kw: b"x")
    monkeypatch.setattr(handler, "_remux_to_mp4", lambda b: b"y")
    monkeypatch.setattr(handler, "_call_pegasus", lambda mp4: json.dumps({
        "situation": "?", "behavior": "?", "estimate": "?",
        "action": "?", "urgency": "low", "confidence": 0.1,
    }))
    handler.run_agent(_fake_event(), iot=iot, ddb_table=ddb)
    topics = [c.kwargs["topic"] for c in iot.publish.call_args_list]
    assert any("/booth/guide_card" in t for t in topics)
    assert not any("/booth/staff_notification" in t for t in topics)


def test_run_agent_dedupes_recent_duplicate(monkeypatch):
    iot = MagicMock(); ddb = MagicMock()
    monkeypatch.setattr(handler, "_claim_cycle", lambda t, c: False)
    out = handler.run_agent(_fake_event(), iot=iot, ddb_table=ddb)
    assert out["status"] == "duplicate"
    # only the duplicate agent_timeline emit, no guide_card / staff
    topics = [c.kwargs["topic"] for c in iot.publish.call_args_list]
    assert not any("/booth/guide_card" in t for t in topics)
    assert not any("/booth/staff_notification" in t for t in topics)
    # cycle row claim was attempted but failed → no interaction row write
    assert not ddb.put_item.called


def test_run_agent_pegasus_failure_publishes_fallback(monkeypatch):
    iot = MagicMock(); ddb = MagicMock()
    monkeypatch.setattr(handler, "_claim_cycle", lambda t, c: True)
    monkeypatch.setattr(handler, "_fetch_clip_window", lambda **kw: b"x")
    monkeypatch.setattr(handler, "_remux_to_mp4", lambda b: b"y")
    monkeypatch.setattr(handler, "_call_pegasus", lambda mp4: "garbage not json")
    out = handler.run_agent(_fake_event(), iot=iot, ddb_table=ddb)
    assert out["fallback"] is True
    gc_calls = [c for c in iot.publish.call_args_list
                if "/booth/guide_card" in c.kwargs["topic"]]
    assert len(gc_calls) == 1
    payload = json.loads(gc_calls[0].kwargs["payload"])
    assert payload["fallback"] is True


def test_run_agent_accepts_clip_b64_payload(monkeypatch):
    import base64
    iot = MagicMock(); ddb = MagicMock()
    monkeypatch.setattr(handler, "_claim_cycle", lambda t, c: True)
    monkeypatch.setattr(handler, "_call_pegasus", lambda mp4: json.dumps({
        "situation": "x","behavior": "y","estimate": "z","action": "a",
        "urgency": "medium","confidence": 0.84,
    }))
    ev = _fake_event()
    ev["clip_b64"] = base64.b64encode(b"FAKE_MP4_BYTES").decode()
    ev["clip_start"] = "2026-05-15T07:00:00Z"
    ev["clip_end"]   = "2026-05-15T07:00:10Z"
    out = handler.run_agent(ev, iot=iot, ddb_table=ddb)
    assert out["status"] == "completed"
    gc_calls = [c for c in iot.publish.call_args_list
                if "/booth/guide_card" in c.kwargs["topic"]]
    payload = json.loads(gc_calls[0].kwargs["payload"])
    assert payload["clip_start"] == ev["clip_start"]
    assert payload["clip_end"]   == ev["clip_end"]


def test_run_agent_skips_kvs_when_clip_b64_present(monkeypatch):
    import base64
    iot = MagicMock(); ddb = MagicMock()
    monkeypatch.setattr(handler, "_claim_cycle", lambda t, c: True)
    monkeypatch.setattr(handler, "_call_pegasus", lambda mp4: '{"situation":"x","behavior":"y","estimate":"z","action":"a","urgency":"low","confidence":0.5}')
    fetch_called = []
    monkeypatch.setattr(handler, "_fetch_clip_window",
                        lambda **kw: (fetch_called.append(True), b"")[1])
    ev = _fake_event()
    ev["clip_b64"] = base64.b64encode(b"X").decode()
    handler.run_agent(ev, iot=iot, ddb_table=ddb)
    assert fetch_called == []  # KVS GetMedia was NOT called
