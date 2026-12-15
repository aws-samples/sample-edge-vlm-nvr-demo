"""ModelRouter — example + PBT tests.

BR-Routing / BR-Cascade. TP-12(select 결정성), 캐스케이드 max 1.
"""
from __future__ import annotations

import pytest
from hypothesis import given, strategies as st

import router as r
from vlm_shared.dtos import ModelChoice, StreetInsight, ZoneSuggestion


def _insight(scene="engaged", service="gap", anomaly=None, degraded=None):
    return StreetInsight(
        scene_label=scene, engagement_level="high", service_state=service,
        visitor_count_est=1, staff_visible=False, summary="x", recommendation="",
        highlight=[], evidence=[], anomaly=anomaly, degraded_reason=degraded)


_PEGASUS_PREV = ModelChoice("pegasus", r.PEGASUS_MODEL_ID, "video")


# ── select 정책 ──────────────────────────────────────────────────────────────
def test_select_street_video_is_pegasus():
    c = r.select("street_insight", "video")
    assert c.provider == "pegasus"


def test_select_zone_is_claude():
    c = r.select("zone_suggest", "image")
    assert c.provider == "claude"


def test_select_street_image_unsupported():
    # 스냅샷(이미지) 1차 분석 경로는 제거됨 — street_insight는 video 전용.
    with pytest.raises(ValueError):
        r.select("street_insight", "image")


def test_select_override_wins():
    c = r.select("zone_suggest", "image", override="claude")
    assert c.provider == "claude"


def test_select_override_unsupported_falls_back():
    # claude는 video 미지원 → 정책 fallback(pegasus)
    c = r.select("street_insight", "video", override="claude")
    assert c.provider == "pegasus"


def test_select_unknown_override_falls_back():
    # 알 수 없는 provider 오버라이드는 무시하고 정책으로.
    c = r.select("street_insight", "video", override="nova")
    assert c.provider == "pegasus"


def test_select_unsupported_combo_raises():
    with pytest.raises(ValueError):
        r.select("zone_suggest", "video")


# TP-12: 결정성
@given(task=st.sampled_from(["street_insight", "zone_suggest"]),
       ik=st.sampled_from(["image", "video"]))
def test_select_deterministic(task, ik):
    try:
        c1 = r.select(task, ik)
        c2 = r.select(task, ik)
    except ValueError:
        return  # unsupported combo는 둘 다 raise (결정적)
    assert c1 == c2


# ── cascade ──────────────────────────────────────────────────────────────────
def test_cascade_on_unknown_service():
    nxt = r.next_in_cascade("street_insight", _PEGASUS_PREV, _insight(service="unknown"))
    assert nxt is not None and nxt.provider == "claude"


def test_cascade_on_degraded():
    nxt = r.next_in_cascade("street_insight", _PEGASUS_PREV, _insight(degraded="parse_fallback"))
    assert nxt is not None


def test_cascade_on_danger_anomaly():
    nxt = r.next_in_cascade("street_insight", _PEGASUS_PREV,
                            _insight(anomaly={"label": "낙상", "severity": "danger"}))
    assert nxt is not None


def test_no_cascade_when_clear():
    nxt = r.next_in_cascade("street_insight", _PEGASUS_PREV, _insight(scene="engaged", service="gap"))
    assert nxt is None


def test_no_cascade_when_already_claude():
    prev = ModelChoice("claude", r.CLAUDE_SONNET_MODEL_ID, "image")
    nxt = r.next_in_cascade("street_insight", prev, _insight(service="unknown"))
    assert nxt is None   # BR-C1


def test_cascade_zone_on_degraded():
    prev = ModelChoice("claude", r.CLAUDE_SONNET_MODEL_ID, "image")
    z = ZoneSuggestion(zones={}, line_pass={}, degraded_reason="zone_validate_fail")
    # 이미 claude라 캐스케이드 없음 (BR-C1)
    assert r.next_in_cascade("zone_suggest", prev, z) is None
