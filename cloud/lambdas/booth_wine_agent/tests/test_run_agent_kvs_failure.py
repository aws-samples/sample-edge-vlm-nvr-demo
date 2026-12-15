"""TDD: KVS GetMedia failure → fallback path coverage."""
from __future__ import annotations
import sys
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


def test_run_agent_kvs_exception_emits_fallback(monkeypatch):
    iot = MagicMock()
    ddb = MagicMock()
    monkeypatch.setattr(handler, "_claim_cycle", lambda t, c: True)

    def boom(**kw):
        raise RuntimeError("KVS GetMedia failed")

    monkeypatch.setattr(handler, "_fetch_clip_window", boom)
    out = handler.run_agent(_high_engagement_event(), iot=iot, ddb_table=ddb)
    assert out.get("fallback") is True or out.get("status") in (
        "completed_fallback",
        "fallback",
    )
