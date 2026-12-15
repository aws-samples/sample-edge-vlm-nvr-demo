"""Hypothesis 도메인 생성기 (PBT-07).

원시 타입 단독 사용 금지 — 도메인 제약(유효 enum, polygon ∈[0,1], 비음수 단위)을
존중하는 구조적 생성기. 여러 PBT 파일이 공유.
"""
from __future__ import annotations

import json

from hypothesis import strategies as st

from vlm_shared import parsers
from vlm_shared.dtos import BillableUnits


# ── 좌표/폴리곤 ──────────────────────────────────────────────────────────────
norm_coord = st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False)
norm_point = st.tuples(norm_coord, norm_coord).map(lambda t: [t[0], t[1]])


@st.composite
def polygons(draw, min_points=3, max_points=6):
    n = draw(st.integers(min_value=min_points, max_value=max_points))
    return draw(st.lists(norm_point, min_size=n, max_size=n))


@st.composite
def zone_json_dicts(draw):
    """validate_zones를 통과하는 유효 zone dict (3 zone + line_pass)."""
    return {
        "zone_aware": {"polygon": draw(polygons())},
        "zone_approach": {"polygon": draw(polygons())},
        "zone_engage": {"polygon": draw(polygons())},
        "line_pass": {
            "y": draw(norm_coord),
            "direction": draw(st.sampled_from(["horizontal", "vertical"])),
        },
    }


def zone_json_text():
    """유효 zone JSON 텍스트 (코드펜스 유무 랜덤)."""
    return zone_json_dicts().flatmap(
        lambda d: st.sampled_from([
            json.dumps(d, ensure_ascii=False),
            "```json\n" + json.dumps(d, ensure_ascii=False) + "\n```",
        ])
    )


# ── street insight ──────────────────────────────────────────────────────────
scene = st.sampled_from(sorted(parsers._SCENE_ENUM))
engagement = st.sampled_from(sorted(parsers._ENGAGEMENT_ENUM))
service = st.sampled_from(sorted(parsers._SERVICE_ENUM))
severity = st.sampled_from(sorted(parsers._SEVERITY_ENUM))

short_text = st.text(min_size=0, max_size=300)
short_list = st.lists(st.text(min_size=0, max_size=100), min_size=0, max_size=8)


@st.composite
def street_insight_dicts(draw, valid_enums=True):
    """street insight JSON dict. valid_enums=False면 enum을 깨서 degraded 경로 유도."""
    s = draw(scene) if valid_enums else draw(st.text(min_size=1, max_size=8))
    e = draw(engagement) if valid_enums else "BOGUS"
    sv = draw(service) if valid_enums else "BOGUS"
    anomaly = draw(st.one_of(
        st.none(),
        st.builds(lambda lbl, sev: {"label": lbl, "severity": sev},
                  st.text(min_size=1, max_size=50), severity),
    ))
    return {
        "scene_label": s,
        "engagement_level": e,
        "service_state": sv,
        "visitor_count_est": draw(st.integers(min_value=-5, max_value=50)),
        "staff_visible": draw(st.booleans()),
        "summary": draw(short_text),
        "recommendation": draw(short_text),
        "highlight": draw(short_list),
        "evidence": draw(short_list),
        "anomaly": anomaly,
    }


def street_insight_text(valid_enums=True):
    return street_insight_dicts(valid_enums=valid_enums).map(
        lambda d: json.dumps(d, ensure_ascii=False)
    )


# ── billable units ──────────────────────────────────────────────────────────
@st.composite
def billable_units(draw):
    return BillableUnits(
        image_tokens=draw(st.integers(min_value=0, max_value=5000)),
        input_tokens=draw(st.integers(min_value=0, max_value=5000)),
        output_tokens=draw(st.integers(min_value=0, max_value=5000)),
        video_seconds=draw(st.floats(min_value=0.0, max_value=120.0,
                                     allow_nan=False, allow_infinity=False)),
    )
