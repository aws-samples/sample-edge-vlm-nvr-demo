"""vlm_shared.parsers — property-based tests (PBT).

Spec properties: domain-entities.md §Testable Properties (TP-*).
프레임워크: Hypothesis (PBT-09). shrinking 활성, seed는 실패 시 자동 로깅(PBT-08).
"""
from __future__ import annotations

import json

from hypothesis import given, settings, strategies as st

from vlm_shared import parsers
from vlm_shared.dtos import StreetInsight, ZoneSuggestion
from vlm_shared.tests import generators as gen


# ── TP-6: normalize/parse는 raise하지 않고 항상 유효 DTO 반환 ────────────────
@given(raw=st.text(max_size=500))
@settings(max_examples=200)
def test_parse_street_insight_never_raises(raw):
    """임의 텍스트에도 parse는 StreetInsight를 반환(폴백 포함). raise 금지."""
    dto = parsers.parse_street_insight(raw)
    assert isinstance(dto, StreetInsight)


@given(raw=st.text(max_size=500))
@settings(max_examples=200)
def test_parse_zone_never_raises(raw):
    dto = parsers.parse_zone_suggestion(raw)
    assert isinstance(dto, ZoneSuggestion)


# ── TP-3: 유효 입력 round-trip — parse한 DTO를 다시 직렬화→parse하면 안정 ─────
@given(text=gen.street_insight_text(valid_enums=True))
@settings(max_examples=200)
def test_street_insight_roundtrip_valid(text):
    dto1 = parsers.parse_street_insight(text)
    # 유효 enum이므로 degraded 없음
    assert dto1.degraded_reason is None
    # DTO → JSON → parse 재현
    redumped = json.dumps(dto1.to_dict(), ensure_ascii=False)
    dto2 = parsers.parse_street_insight(redumped)
    assert dto2.scene_label == dto1.scene_label
    assert dto2.service_state == dto1.service_state
    assert dto2.engagement_level == dto1.engagement_level


# ── TP-11: idempotence — 재정규화 안정 ───────────────────────────────────────
@given(text=gen.street_insight_text(valid_enums=True))
@settings(max_examples=200)
def test_street_insight_idempotent(text):
    dto1 = parsers.parse_street_insight(text)
    dto2 = parsers.parse_street_insight(json.dumps(dto1.to_dict(), ensure_ascii=False))
    dto3 = parsers.parse_street_insight(json.dumps(dto2.to_dict(), ensure_ascii=False))
    assert dto2.to_dict() == dto3.to_dict()


# ── TP-4: 코드펜스 유무가 파싱 결과를 바꾸지 않음 ─────────────────────────────
@given(d=gen.street_insight_dicts(valid_enums=True))
@settings(max_examples=200)
def test_code_fence_invariance(d):
    plain = json.dumps(d, ensure_ascii=False)
    fenced = "```json\n" + plain + "\n```"
    assert parsers.parse_street_insight(plain).to_dict() == \
           parsers.parse_street_insight(fenced).to_dict()


# ── TP-9: invariant — 출력 범위/길이 제약 항상 유지 ──────────────────────────
@given(text=gen.street_insight_text(valid_enums=True))
@settings(max_examples=300)
def test_street_insight_invariants(text):
    dto = parsers.parse_street_insight(text)
    assert 0 <= dto.visitor_count_est <= parsers.MAX_VISITOR_EST
    assert len(dto.summary) <= parsers.MAX_SUMMARY_LEN + 1   # +1 for ellipsis
    assert len(dto.recommendation) <= parsers.MAX_RECO_LEN + 1
    assert len(dto.highlight) <= parsers.MAX_HIGHLIGHTS
    assert len(dto.evidence) <= parsers.MAX_EVIDENCE
    assert dto.scene_label in parsers._SCENE_ENUM | {"unknown"}
    assert dto.service_state in parsers._SERVICE_ENUM
    if dto.anomaly is not None:
        assert dto.anomaly["severity"] in parsers._SEVERITY_ENUM


# ── TP-8: zone polygon 좌표 ∈[0,1] (유효 입력은 통과, degraded 없음) ──────────
@given(text=gen.zone_json_text())
@settings(max_examples=200)
def test_zone_valid_inputs_pass(text):
    dto = parsers.parse_zone_suggestion(text)
    assert dto.degraded_reason is None
    for zid in ("zone_aware", "zone_approach", "zone_engage"):
        assert zid in dto.zones
        for x, y in dto.zones[zid]["polygon"]:
            assert 0 <= x <= 1 and 0 <= y <= 1


# ── TP-8 (negative): 범위 벗어난 좌표는 degraded ─────────────────────────────
@given(bad=st.floats(min_value=1.001, max_value=5.0, allow_nan=False))
@settings(max_examples=100)
def test_zone_out_of_range_degrades(bad):
    d = {
        "zone_aware": {"polygon": [[0, 0], [bad, 0], [1, 1], [0, 1]]},  # bad x>1
        "zone_approach": {"polygon": [[0, 0.3], [1, 0.3], [1, 0.55], [0, 0.55]]},
        "zone_engage": {"polygon": [[0, 0.55], [1, 0.55], [1, 1], [0, 1]]},
        "line_pass": {"y": 0.55, "direction": "horizontal"},
    }
    dto = parsers.parse_zone_suggestion(json.dumps(d))
    assert dto.degraded_reason == "zone_validate_fail"


# ── TP-5: BillableUnits 병합 invariant — 비음수 보존 + 합 ────────────────────
@given(a=gen.billable_units(), b=gen.billable_units())
@settings(max_examples=200)
def test_billable_merge_sums_and_nonneg(a, b):
    m = a.merged_with(b)
    assert m.image_tokens == a.image_tokens + b.image_tokens
    assert m.output_tokens == a.output_tokens + b.output_tokens
    assert m.video_seconds >= 0
    assert m.image_tokens >= 0 and m.input_tokens >= 0 and m.output_tokens >= 0


# ── invalid enum → degraded_reason 설정 (negative property) ──────────────────
@given(text=gen.street_insight_text(valid_enums=False))
@settings(max_examples=100)
def test_invalid_enums_set_degraded(text):
    dto = parsers.parse_street_insight(text)
    # 깨진 enum이므로 degraded 또는 unknown으로 안전 강등
    assert dto.degraded_reason is not None or dto.service_state == "unknown"
