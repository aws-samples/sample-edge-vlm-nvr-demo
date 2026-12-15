"""vlm_shared.parsers — example-based tests (PBT-10 병행).

v1 street_narrator 파서 테스트의 검증 계약을 계승.
구체 시나리오·회귀 케이스를 명시적 기대값으로 고정.
"""
from __future__ import annotations

import json

from vlm_shared import parsers


# ── street_insight ───────────────────────────────────────────────────────────
def test_parse_minimal_valid():
    raw = json.dumps({
        "scene_label": "engaged", "engagement_level": "high",
        "service_state": "gap", "visitor_count_est": 2, "staff_visible": False,
        "summary": "응대권에 손님 1명 대기, 직원 없음.", "recommendation": "직원 즉시 응대 필요",
        "highlight": ["초록 1명"], "evidence": ["초록 영역 1명, 빨강 0명"], "anomaly": None,
    }, ensure_ascii=False)
    dto = parsers.parse_street_insight(raw)
    assert dto.service_state == "gap"
    assert dto.degraded_reason is None
    assert dto.visitor_count_est == 2


def test_parse_invalid_scene_falls_back():
    raw = json.dumps({
        "scene_label": "BOGUS", "engagement_level": "high", "service_state": "gap",
        "visitor_count_est": 1, "staff_visible": False, "summary": "x",
        "recommendation": "", "highlight": [], "evidence": [], "anomaly": None,
    })
    dto = parsers.parse_street_insight(raw)
    assert dto.scene_label == "unknown"
    assert dto.degraded_reason == "scene_label_invalid"


def test_parse_summary_truncates_at_220():
    raw = json.dumps({
        "scene_label": "idle", "engagement_level": "none", "service_state": "unknown",
        "visitor_count_est": 0, "staff_visible": False,
        "summary": "가" * 300, "recommendation": "", "highlight": [], "evidence": [],
        "anomaly": None,
    }, ensure_ascii=False)
    dto = parsers.parse_street_insight(raw)
    assert len(dto.summary) <= parsers.MAX_SUMMARY_LEN + 1   # 220 + ellipsis


def test_parse_recommendation_truncates_at_120():
    raw = json.dumps({
        "scene_label": "engaged", "engagement_level": "high", "service_state": "gap",
        "visitor_count_est": 1, "staff_visible": False, "summary": "x",
        "recommendation": "조" * 200, "highlight": [], "evidence": [], "anomaly": None,
    }, ensure_ascii=False)
    dto = parsers.parse_street_insight(raw)
    assert len(dto.recommendation) <= parsers.MAX_RECO_LEN + 1


def test_parse_evidence_caps_to_5():
    raw = json.dumps({
        "scene_label": "crowded", "engagement_level": "high", "service_state": "busy",
        "visitor_count_est": 5, "staff_visible": True, "summary": "x", "recommendation": "",
        "highlight": [], "evidence": [f"근거{i}" for i in range(10)], "anomaly": None,
    }, ensure_ascii=False)
    dto = parsers.parse_street_insight(raw)
    assert len(dto.evidence) <= parsers.MAX_EVIDENCE


def test_parse_empty_returns_degraded():
    dto = parsers.parse_street_insight("")
    assert dto.scene_label == "unknown"
    assert dto.degraded_reason == "empty"


def test_parse_strips_code_fence():
    inner = {
        "scene_label": "passing", "engagement_level": "low", "service_state": "staffed",
        "visitor_count_est": 0, "staff_visible": True, "summary": "통행만",
        "recommendation": "", "highlight": [], "evidence": [], "anomaly": None,
    }
    raw = "```json\n" + json.dumps(inner, ensure_ascii=False) + "\n```"
    dto = parsers.parse_street_insight(raw)
    assert dto.scene_label == "passing"
    assert dto.degraded_reason is None


def test_parse_clamps_severity_out_of_enum():
    raw = json.dumps({
        "scene_label": "engaged", "engagement_level": "high", "service_state": "gap",
        "visitor_count_est": 1, "staff_visible": False, "summary": "x", "recommendation": "",
        "highlight": [], "evidence": [], "anomaly": {"label": "낙상", "severity": "CRITICAL"},
    }, ensure_ascii=False)
    dto = parsers.parse_street_insight(raw)
    assert dto.anomaly["severity"] == "info"   # out-of-enum → info
    assert dto.anomaly["label"] == "낙상"


# ── zone_suggest ──────────────────────────────────────────────────────────────
def test_zone_valid():
    raw = json.dumps({
        "zone_aware": {"polygon": [[0, 0.1], [1, 0.1], [1, 0.3], [0, 0.3]]},
        "zone_approach": {"polygon": [[0, 0.3], [1, 0.3], [1, 0.55], [0, 0.55]]},
        "zone_engage": {"polygon": [[0, 0.55], [1, 0.55], [1, 1], [0, 1]]},
        "line_pass": {"y": 0.55, "direction": "horizontal"},
    })
    dto = parsers.parse_zone_suggestion(raw)
    assert dto.degraded_reason is None
    assert set(dto.zones.keys()) == {"zone_aware", "zone_approach", "zone_engage"}


def test_zone_missing_zone_degrades():
    raw = json.dumps({
        "zone_aware": {"polygon": [[0, 0.1], [1, 0.1], [1, 0.3], [0, 0.3]]},
        "line_pass": {"y": 0.3, "direction": "horizontal"},
    })
    dto = parsers.parse_zone_suggestion(raw)
    assert dto.degraded_reason == "zone_validate_fail"


def test_zone_empty_degrades():
    dto = parsers.parse_zone_suggestion("")
    assert dto.degraded_reason == "empty"


# ── normalize 디스패치 ────────────────────────────────────────────────────────
def test_normalize_dispatches_street():
    dto, dr = parsers.normalize("street_insight", json.dumps({
        "scene_label": "idle", "engagement_level": "none", "service_state": "staffed",
        "visitor_count_est": 0, "staff_visible": True, "summary": "", "recommendation": "",
        "highlight": [], "evidence": [], "anomaly": None,
    }))
    assert dr is None
    assert dto.service_state == "staffed"


def test_normalize_dispatches_zone():
    dto, dr = parsers.normalize("zone_suggest", json.dumps({
        "zone_aware": {"polygon": [[0, 0.1], [1, 0.1], [1, 0.3], [0, 0.3]]},
        "zone_approach": {"polygon": [[0, 0.3], [1, 0.3], [1, 0.55], [0, 0.55]]},
        "zone_engage": {"polygon": [[0, 0.55], [1, 0.55], [1, 1], [0, 1]]},
        "line_pass": {"y": 0.55, "direction": "horizontal"},
    }))
    assert dr is None
    assert "zone_engage" in dto.zones
