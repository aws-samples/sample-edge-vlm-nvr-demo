"""CostMeter — example + PBT tests.

BR-Cost. TP-5(estimate≥0), TP-13(oracle 비교).
"""
from __future__ import annotations

from hypothesis import given, settings, strategies as st

import cost_meter as cm
from adapters.claude import CLAUDE_HAIKU_MODEL_ID
from adapters.pegasus import PEGASUS_MODEL_ID
from vlm_shared.dtos import BillableUnits

units_strat = st.builds(
    BillableUnits,
    image_tokens=st.integers(min_value=0, max_value=5000),
    input_tokens=st.integers(min_value=0, max_value=5000),
    output_tokens=st.integers(min_value=0, max_value=5000),
    video_seconds=st.floats(min_value=0.0, max_value=120.0, allow_nan=False, allow_infinity=False),
)


# ── TP-5: estimate ≥ 0 ───────────────────────────────────────────────────────
@given(u=units_strat)
@settings(max_examples=300)
def test_estimate_nonneg_image(u):
    usd = cm.estimate(CLAUDE_HAIKU_MODEL_ID, "image", u)
    assert usd is not None and usd >= 0


@given(u=units_strat)
@settings(max_examples=300)
def test_estimate_nonneg_video(u):
    usd = cm.estimate(PEGASUS_MODEL_ID, "video", u)
    assert usd is not None and usd >= 0


# ── TP-13: oracle — 단순 참조 계산과 일치 ────────────────────────────────────
@given(u=units_strat)
@settings(max_examples=200)
def test_estimate_oracle_image(u):
    rate = cm.RATES[CLAUDE_HAIKU_MODEL_ID]
    expected = ((u.image_tokens + u.input_tokens) / 1000.0 * rate["per_1k_in"]
                + u.output_tokens / 1000.0 * rate["per_1k_out"])
    expected = max(0.0, round(expected, 8))
    assert cm.estimate(CLAUDE_HAIKU_MODEL_ID, "image", u) == expected


@given(u=units_strat)
@settings(max_examples=200)
def test_estimate_oracle_video(u):
    rate = cm.RATES[PEGASUS_MODEL_ID]
    expected = (u.video_seconds * rate["per_second"]
                + u.output_tokens / 1000.0 * rate["per_1k_out"])
    expected = max(0.0, round(expected, 8))
    assert cm.estimate(PEGASUS_MODEL_ID, "video", u) == expected


# ── 단가 미정의 모델 → None (BR-Co5) ─────────────────────────────────────────
def test_unknown_model_returns_none():
    assert cm.estimate("unknown-model", "image", BillableUnits(input_tokens=100)) is None


# ── example: 비용 리서치 기준값 검증 ─────────────────────────────────────────
def test_haiku_typical_keyframe_call():
    # 캐스케이드 2차 (키프레임 1장 ≈1300 tokens + 600 prompt, 400 out)
    # = 1.9K in × $0.001 + 0.4K out × $0.005 ≈ $0.0039
    u = BillableUnits(image_tokens=1300, input_tokens=600, output_tokens=400)
    usd = cm.estimate(CLAUDE_HAIKU_MODEL_ID, "image", u)
    assert abs(usd - 0.0039) < 0.0005


def test_pegasus_typical_call_matches_research():
    # 5초 영상 + 500 out → ~$0.0062 (리서치)
    u = BillableUnits(video_seconds=5.0, output_tokens=500)
    usd = cm.estimate(PEGASUS_MODEL_ID, "video", u)
    assert abs(usd - 0.0062) < 0.0005


def test_record_idempotent_smoke():
    """record는 table stub으로 멱등 put 호출 (P7)."""
    calls = []
    class _Stub:
        def put_item(self, Item):
            calls.append(Item)
    meter = cm.CostMeter(table=_Stub())
    u = BillableUnits(video_seconds=5.0, output_tokens=50)
    meter.record(request_id="r1", thing="nvr-live", task="street_insight",
                 model=PEGASUS_MODEL_ID, input_kind="video", units=u,
                 usd=0.0001, latency_ms=120, cascaded=False, ts="2026-01-01T00:00:00Z",
                 ttl=9999999999)
    meter.record(request_id="r1", thing="nvr-live", task="street_insight",
                 model=PEGASUS_MODEL_ID, input_kind="video", units=u,
                 usd=0.0001, latency_ms=120, cascaded=False, ts="2026-01-01T00:00:00Z",
                 ttl=9999999999)
    assert len(calls) == 2          # 같은 키로 2회 put = 멱등 덮어쓰기
    assert calls[0]["request_id"] == "r1"
    assert calls[0]["estimated"] is True
