"""TDD: fetch_clip window must be detected_at ±5s (10s total)."""
from __future__ import annotations
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import handler  # noqa: E402


def test_fetch_clip_window_uses_t_minus_5_to_t_plus_5(monkeypatch):
    captured: dict = {}
    def fake_get_media(stream_name, start_timestamp, duration_seconds):
        captured["stream_name"] = stream_name
        captured["start"] = start_timestamp
        captured["duration"] = duration_seconds
        return b"FAKE_MKV"

    fake_kvs = MagicMock()
    fake_kvs.get_media_bytes = fake_get_media
    monkeypatch.setattr(handler, "kvs_client", fake_kvs)

    detected_at = datetime(2026, 5, 15, 7, 0, 30, tzinfo=timezone.utc)
    handler._fetch_clip_window(stream_name="demo-booth-bar-recorded",
                                detected_at=detected_at)

    assert captured["stream_name"] == "demo-booth-bar-recorded"
    # start 은 detected_at - 5s
    assert captured["start"] == detected_at - timedelta(seconds=5)
    # duration 은 10s 라 end = start + 10 = detected_at + 5
    assert captured["duration"] == 10


def test_fetch_clip_window_naive_datetime_is_treated_as_utc(monkeypatch):
    """ISO-string parsing of detected_at often yields aware datetime; the
    helper must handle both."""
    captured: dict = {}
    def fake_get_media(stream_name, start_timestamp, duration_seconds):
        captured["start"] = start_timestamp
        captured["duration"] = duration_seconds
        return b"FAKE_MKV"
    fake_kvs = MagicMock()
    fake_kvs.get_media_bytes = fake_get_media
    monkeypatch.setattr(handler, "kvs_client", fake_kvs)

    naive = datetime(2026, 5, 15, 7, 0, 30)
    handler._fetch_clip_window(stream_name="x", detected_at=naive)
    assert captured["duration"] == 10
    assert captured["start"] == naive - timedelta(seconds=5)


def test_fetch_clip_window_returns_mkv_bytes(monkeypatch):
    fake_kvs = MagicMock()
    fake_kvs.get_media_bytes = MagicMock(return_value=b"MKV_PAYLOAD")
    monkeypatch.setattr(handler, "kvs_client", fake_kvs)
    out = handler._fetch_clip_window(
        stream_name="x",
        detected_at=datetime(2026, 5, 15, 7, 0, 30, tzinfo=timezone.utc),
    )
    assert out == b"MKV_PAYLOAD"
