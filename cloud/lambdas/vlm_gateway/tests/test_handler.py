"""VlmGateway handler — example tests.

핵심: C-04 폴백 회귀 가드 (BR-F1) — provider 실패 시에도 200 + degraded
publish, 대시보드 침묵 금지. + 라우팅 happy-path(비디오/Pegasus),
캐스케이드 happy-path(키프레임 동봉 시 Claude Haiku), 검증 fail-closed.
"""
from __future__ import annotations

import base64
import json

import pytest

import handler as h


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    """각 테스트 전 글로벌 캐시 초기화 + IoT/CostMeter/OverrideStore stub."""
    h._adapters.clear()
    published = []

    class _IoT:
        def publish(self, topic, payload, qos):
            published.append({"topic": topic, "payload": json.loads(payload)})

    class _Meter:
        def record(self, **kw): pass

    class _Override:
        def get(self, thing, task): return None

    monkeypatch.setattr(h, "_iot", _IoT())
    monkeypatch.setattr(h, "_cost_meter", _Meter())
    monkeypatch.setattr(h, "_override_store", _Override())
    h._published = published
    return published


def _fake_adapter(text, *, raises=False):
    class _A:
        provider = "pegasus"; model_id = h.router_mod.PEGASUS_MODEL_ID; input_kinds = {"video"}
        def format_request(self, **kw): return {}
        def invoke(self, body):
            if raises:
                raise RuntimeError("bedrock down")
            return {}, 100
        def extract_text(self, resp): return text
        def billable_units(self, **kw):
            from vlm_shared.dtos import BillableUnits
            return BillableUnits(video_seconds=5.0, output_tokens=50)
    return _A()


def _vid_event(task="street_insight", **extra):
    ev = {"thing": "nvr-live", "role": "street", "task": task, "input_kind": "video",
          "clip_b64": base64.b64encode(b"fake-mp4").decode(), "request_id": "req-1"}
    ev.update(extra)
    return ev


# ── C-04 폴백 회귀 가드 (가장 중요) ──────────────────────────────────────────
def test_provider_failure_still_publishes_degraded(monkeypatch):
    """Bedrock 실패해도 200 + degraded narrative publish (침묵 금지)."""
    monkeypatch.setattr(h, "_get_adapter", lambda choice: _fake_adapter("", raises=True))
    resp = h.lambda_handler(_vid_event(), None)
    assert resp["statusCode"] == 200
    pub = h._published
    assert len(pub) == 1
    body = pub[0]["payload"]
    assert body["degraded_reason"].startswith("pipeline_error")
    assert body["service_state"] == "unknown"   # 폴백 DTO
    assert pub[0]["topic"] == "demo/nvr-live/street/narrative"


def test_empty_provider_response_publishes_degraded(monkeypatch):
    monkeypatch.setattr(h, "_get_adapter", lambda choice: _fake_adapter(""))
    resp = h.lambda_handler(_vid_event(), None)
    assert resp["statusCode"] == 200
    assert h._published[0]["payload"]["degraded_reason"] == "empty"


# ── happy-path ───────────────────────────────────────────────────────────────
def test_valid_street_insight_publishes(monkeypatch):
    good = json.dumps({"scene_label": "engaged", "engagement_level": "high",
                       "service_state": "gap", "visitor_count_est": 1, "staff_visible": False,
                       "summary": "응대 공백", "recommendation": "직원 응대",
                       "highlight": [], "evidence": [], "anomaly": None}, ensure_ascii=False)
    monkeypatch.setattr(h, "_get_adapter", lambda choice: _fake_adapter(good))
    resp = h.lambda_handler(_vid_event(), None)
    assert resp["statusCode"] == 200
    body = h._published[0]["payload"]
    assert body["service_state"] == "gap"
    assert body.get("degraded_reason") is None
    assert body["model"] == h.router_mod.PEGASUS_MODEL_ID
    assert body["cascaded"] is False


# ── 검증 fail-closed ─────────────────────────────────────────────────────────
def test_invalid_task_returns_400(monkeypatch):
    ev = _vid_event(task="hack")
    resp = h.lambda_handler(ev, None)
    assert resp["statusCode"] == 400
    assert json.loads(resp["body"])["code"] == "BAD_INPUT"
    assert h._published == []   # 분석 안 함


def test_missing_clip_returns_400(monkeypatch):
    ev = {"thing": "nvr-live", "role": "street", "task": "street_insight",
          "input_kind": "video", "request_id": "r"}
    resp = h.lambda_handler(ev, None)
    assert resp["statusCode"] == 400


def test_missing_image_returns_400(monkeypatch):
    ev = {"thing": "nvr-live", "role": "street", "task": "zone_suggest",
          "input_kind": "image", "request_id": "r"}
    resp = h.lambda_handler(ev, None)
    assert resp["statusCode"] == 400


def test_bad_base64_returns_400(monkeypatch):
    ev = _vid_event()
    ev["clip_b64"] = "!!!not-base64!!!"
    resp = h.lambda_handler(ev, None)
    assert resp["statusCode"] == 400


def test_street_image_route_removed(monkeypatch):
    """스냅샷(이미지) 1차 분석 경로 제거 회귀 가드 — 라우팅 불가 조합은
    파이프라인 오류로 degraded publish (C-04, 침묵 금지)."""
    ev = {"thing": "nvr-live", "role": "street", "task": "street_insight",
          "input_kind": "image", "request_id": "r",
          "image_b64": base64.b64encode(b"fake-jpeg").decode()}
    resp = h.lambda_handler(ev, None)
    assert resp["statusCode"] == 200
    assert h._published[0]["payload"]["degraded_reason"].startswith("pipeline_error")


# ── API GW 동기 경로 ─────────────────────────────────────────────────────────
def test_api_gw_sync_path(monkeypatch):
    good = json.dumps({"scene_label": "idle", "engagement_level": "none",
                       "service_state": "staffed", "visitor_count_est": 0, "staff_visible": True,
                       "summary": "", "recommendation": "", "highlight": [], "evidence": [],
                       "anomaly": None}, ensure_ascii=False)
    monkeypatch.setattr(h, "_get_adapter", lambda choice: _fake_adapter(good))
    api_event = {"body": json.dumps(_vid_event())}
    resp = h.lambda_handler(api_event, None)
    assert resp["statusCode"] == 200
    out = json.loads(resp["body"])
    assert out["service_state"] == "staffed"
    assert out["model"] == h.router_mod.PEGASUS_MODEL_ID
    assert h._published == []   # 동기는 publish 안 함


# ── 캐스케이드 happy-path ─────────────────────────────────────────────────────
def test_cascade_pegasus_unknown_to_claude(monkeypatch):
    """Pegasus가 unknown 반환 + 키프레임 동봉 → Claude Haiku 캐스케이드 → 채택."""
    pegasus_unknown = json.dumps({"scene_label": "idle", "engagement_level": "none",
                                  "service_state": "unknown", "visitor_count_est": 0,
                                  "staff_visible": False, "summary": "", "recommendation": "",
                                  "highlight": [], "evidence": [], "anomaly": None})
    claude_good = json.dumps({"scene_label": "engaged", "engagement_level": "high",
                              "service_state": "gap", "visitor_count_est": 2, "staff_visible": False,
                              "summary": "재분석 결과 응대 공백", "recommendation": "직원 응대",
                              "highlight": [], "evidence": [], "anomaly": None}, ensure_ascii=False)

    def _adapter_for(choice):
        return _fake_adapter(claude_good if choice.provider == "claude" else pegasus_unknown)
    monkeypatch.setattr(h, "_get_adapter", _adapter_for)

    ev = _vid_event(image_b64=base64.b64encode(b"keyframe-jpeg").decode())
    resp = h.lambda_handler(ev, None)
    assert resp["statusCode"] == 200
    body = h._published[0]["payload"]
    assert body["cascaded"] is True
    assert body["service_state"] == "gap"        # Claude 2차 채택
    assert body["model"] == h.router_mod.CLAUDE_HAIKU_MODEL_ID


def test_no_cascade_without_keyframe(monkeypatch):
    """키프레임 없는 순수 비디오 요청은 저신뢰여도 캐스케이드 스킵 — 1차 결과 유지."""
    pegasus_unknown = json.dumps({"scene_label": "idle", "engagement_level": "none",
                                  "service_state": "unknown", "visitor_count_est": 0,
                                  "staff_visible": False, "summary": "", "recommendation": "",
                                  "highlight": [], "evidence": [], "anomaly": None})
    monkeypatch.setattr(h, "_get_adapter", lambda choice: _fake_adapter(pegasus_unknown))
    resp = h.lambda_handler(_vid_event(), None)
    assert resp["statusCode"] == 200
    body = h._published[0]["payload"]
    assert body["cascaded"] is False
    assert body["model"] == h.router_mod.PEGASUS_MODEL_ID
