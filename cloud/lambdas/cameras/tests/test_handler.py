"""Unit tests for cameras handler."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import handler  # noqa: E402


class _FakeArchivedClient:
    """Minimal stand-in for boto3 kinesis-video-archived-media client."""

    def __init__(self):
        self.captured: dict = {}

        class _Excs:
            class ResourceNotFoundException(Exception):
                pass

        self.exceptions = _Excs()

    def get_hls_streaming_session_url(self, **kw):
        self.captured.update(kw)
        return {"HLSStreamingSessionURL": "https://example/hls.m3u8"}


def _patch_kvs(monkeypatch, fake_archived: _FakeArchivedClient):
    monkeypatch.setattr(
        handler,
        "_get_kvs",
        lambda: MagicMock(
            describe_stream=lambda **kw: {
                "StreamInfo": {"StreamARN": "arn:aws:kinesisvideo:ap-northeast-2:0:stream/x/0"}
            }
        ),
    )
    monkeypatch.setattr(handler, "_get_archived_media_client", lambda arn: fake_archived)


def test_get_hls_clip_uses_on_demand_with_server_timestamp_range(monkeypatch):
    fake = _FakeArchivedClient()
    _patch_kvs(monkeypatch, fake)

    resp = handler._get_hls(
        "demo-booth-bar-live",
        "clip",
        extra={
            "start": "2026-05-15T07:00:00Z",
            "end": "2026-05-15T07:00:10Z",
        },
    )

    body = json.loads(resp["body"])
    assert resp["statusCode"] == 200
    # CLIP mode is returned lowercase so dashboards can detect clip sessions.
    assert body["mode"] == "clip"
    assert body["url"] == "https://example/hls.m3u8"
    assert body["stream_name"] == "demo-booth-bar-live"

    # Verify boto3 invocation kwargs
    assert fake.captured["PlaybackMode"] == "ON_DEMAND"
    sel = fake.captured["HLSFragmentSelector"]
    assert sel["FragmentSelectorType"] == "SERVER_TIMESTAMP"
    assert "TimestampRange" in sel
    tr = sel["TimestampRange"]
    # 2026-05-15T07:00:00Z → 1778828400 (UTC)
    assert int(tr["StartTimestamp"]) == 1778828400
    assert int(tr["EndTimestamp"]) == 1778828410
    # Window invariant: 10 second clip
    assert tr["EndTimestamp"] - tr["StartTimestamp"] == 10.0


def test_get_hls_clip_missing_start_end_returns_400(monkeypatch):
    fake = _FakeArchivedClient()
    _patch_kvs(monkeypatch, fake)

    # Missing 'end' → KeyError handled → 400.
    resp = handler._get_hls("demo-booth-bar-live", "clip", extra={"start": "2026-05-15T07:00:00Z"})

    assert resp["statusCode"] == 400
    body = json.loads(resp["body"])
    assert "invalid clip window" in body["error"]


def test_get_hls_clip_invalid_iso_returns_400(monkeypatch):
    fake = _FakeArchivedClient()
    _patch_kvs(monkeypatch, fake)

    resp = handler._get_hls(
        "demo-booth-bar-live",
        "clip",
        extra={"start": "not-a-timestamp", "end": "also-bad"},
    )

    assert resp["statusCode"] == 400
    body = json.loads(resp["body"])
    assert "invalid clip window" in body["error"]


def test_get_hls_live_mode_unchanged(monkeypatch):
    """Regression: existing LIVE branch still produces LIVE_REPLAY playback."""
    fake = _FakeArchivedClient()
    _patch_kvs(monkeypatch, fake)
    # Skip the optional list_fragments lookup by forcing the fallback path.
    monkeypatch.setattr(handler, "_latest_fragment_timestamp", lambda *a, **kw: None)

    resp = handler._get_hls("demo-booth-bar-live", "LIVE")

    assert resp["statusCode"] == 200
    body = json.loads(resp["body"])
    assert body["mode"] == "LIVE"
    assert fake.captured["PlaybackMode"] == "LIVE_REPLAY"
    assert fake.captured["HLSFragmentSelector"]["FragmentSelectorType"] == "SERVER_TIMESTAMP"
    # No EndTimestamp for LIVE branch.
    assert "EndTimestamp" not in fake.captured["HLSFragmentSelector"]["TimestampRange"]


def test_handler_routes_clip_with_query_params(monkeypatch):
    """Lambda entry handler parses ?mode=clip&start=...&end=... → _get_hls(extra=...)."""
    captured: dict = {}

    def _fake_get_hls(stream_name, mode, extra=None):
        captured["stream_name"] = stream_name
        captured["mode"] = mode
        captured["extra"] = extra
        return {"statusCode": 200, "headers": {}, "body": "{}"}

    monkeypatch.setattr(handler, "_get_hls", _fake_get_hls)

    event = {
        "httpMethod": "GET",
        "path": "/cameras/demo-booth-bar-live/hls",
        "pathParameters": {"stream_name": "demo-booth-bar-live"},
        "queryStringParameters": {
            "mode": "clip",
            "start": "2026-05-15T07:00:00Z",
            "end": "2026-05-15T07:00:10Z",
        },
    }
    resp = handler.handler(event, None)

    assert resp["statusCode"] == 200
    assert captured["stream_name"] == "demo-booth-bar-live"
    assert captured["mode"] == "clip"
    assert captured["extra"] == {
        "start": "2026-05-15T07:00:00Z",
        "end": "2026-05-15T07:00:10Z",
    }


def test_handler_clip_without_start_end_returns_400(monkeypatch):
    # _get_hls should NOT be called — entry handler returns 400 first.
    monkeypatch.setattr(
        handler,
        "_get_hls",
        lambda *a, **kw: pytest.fail("_get_hls should not be called when query params are missing"),
    )

    event = {
        "httpMethod": "GET",
        "path": "/cameras/demo-booth-bar-live/hls",
        "pathParameters": {"stream_name": "demo-booth-bar-live"},
        "queryStringParameters": {"mode": "clip"},
    }
    resp = handler.handler(event, None)

    assert resp["statusCode"] == 400
    body = json.loads(resp["body"])
    assert "start" in body["error"] and "end" in body["error"]
