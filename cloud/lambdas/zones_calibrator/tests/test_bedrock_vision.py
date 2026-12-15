# cloud/lambdas/zones_calibrator/tests/test_bedrock_vision.py
import json
import pytest
from bedrock_vision import (
    parse_zones_response,
    validate_zones,
    ZonesValidationError,
    _build_prompt,
    PROMPT,
    MAX_HINT_LEN,
)


def test_build_prompt_without_hint_returns_base():
    assert _build_prompt(None) == PROMPT
    assert _build_prompt("") == PROMPT
    assert _build_prompt("   ") == PROMPT


def test_build_prompt_appends_hint():
    out = _build_prompt("왼쪽 기둥 뒤는 제외")
    assert out.startswith(PROMPT)
    assert "왼쪽 기둥 뒤는 제외" in out
    assert "운영자 추가 지시" in out


def test_build_prompt_caps_hint_length():
    # Use a hint char that never appears in the base PROMPT so the count is
    # purely the surviving hint, independent of PROMPT contents.
    marker = "Z"
    assert marker not in PROMPT
    out = _build_prompt(marker * (MAX_HINT_LEN + 200))
    assert out.count(marker) == MAX_HINT_LEN


def test_parse_minimal_valid():
    # 1.1.4 layout: zone_engage at bottom (near booth), zone_aware at top (far).
    raw = json.dumps({
        "zone_aware":    {"polygon": [[0.05,0.10],[0.95,0.10],[0.90,0.30],[0.10,0.30]]},
        "zone_approach": {"polygon": [[0.10,0.30],[0.90,0.30],[0.95,0.55],[0.05,0.55]]},
        "zone_engage":   {"polygon": [[0.05,0.55],[0.95,0.55],[1.00,1.00],[0.00,1.00]]},
        "line_pass":     {"y": 0.30, "direction": "horizontal"},
    })
    out = parse_zones_response(raw)
    assert out["zones"]["zone_aware"]["polygon"][0] == [0.05, 0.10]
    assert out["line_pass"]["y"] == 0.30


def test_parse_strips_code_fence():
    inner = json.dumps({
        "zone_aware":    {"polygon": [[0.05,0.10],[0.95,0.10],[0.90,0.30],[0.10,0.30]]},
        "zone_approach": {"polygon": [[0.10,0.30],[0.90,0.30],[0.95,0.55],[0.05,0.55]]},
        "zone_engage":   {"polygon": [[0.05,0.55],[0.95,0.55],[1.00,1.00],[0.00,1.00]]},
        "line_pass":     {"y": 0.30, "direction": "horizontal"},
    })
    raw = "```json\n" + inner + "\n```"
    out = parse_zones_response(raw)
    assert "zones" in out


def test_validate_rejects_out_of_range():
    bad = {
        "zones": {
            "zone_aware":    {"polygon": [[0,0],[1.5,0],[1,1],[0,1]]},  # 1.5 > 1
            "zone_approach": {"polygon": [[0,0],[1,0],[1,1],[0,1]]},
            "zone_engage":   {"polygon": [[0,0],[1,0],[1,1],[0,1]]},
        },
        "line_pass": {"y": 0.5, "direction": "horizontal"},
    }
    with pytest.raises(ZonesValidationError):
        validate_zones(bad)


def test_validate_rejects_polygon_too_short():
    bad = {
        "zones": {
            "zone_aware":    {"polygon": [[0,0],[1,0]]},
            "zone_approach": {"polygon": [[0,0],[1,0],[1,1],[0,1]]},
            "zone_engage":   {"polygon": [[0,0],[1,0],[1,1],[0,1]]},
        },
        "line_pass": {"y": 0.5, "direction": "horizontal"},
    }
    with pytest.raises(ZonesValidationError):
        validate_zones(bad)


def test_validate_rejects_missing_zone():
    bad = {
        "zones": {
            "zone_aware":    {"polygon": [[0,0],[1,0],[1,1],[0,1]]},
            "zone_approach": {"polygon": [[0,0],[1,0],[1,1],[0,1]]},
        },
        "line_pass": {"y": 0.5, "direction": "horizontal"},
    }
    with pytest.raises(ZonesValidationError):
        validate_zones(bad)
