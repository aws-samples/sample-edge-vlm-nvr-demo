"""vlm_shared.parsers — provider-agnostic 응답 파서/검증.

v1 street_narrator(parse_response) + zones_calibrator/
bedrock_vision.py(parse_zones_response/validate_zones)에서 검증된 로직을 추출.
동작은 원본과 동일 — raise 대신 (DTO, degraded_reason)을 반환하여 Gateway가
캐스케이드/폴백을 흐름으로 처리한다.
"""
from __future__ import annotations

import json
import re

from .dtos import StreetInsight, ZoneSuggestion


# ── 공통: 코드펜스 제거 (Claude가 ```json 으로 감싸는 경우) ──────────────
_CODE_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*\n?(.*?)\n?```\s*$", re.DOTALL)


def strip_code_fence(raw: str) -> str:
    m = _CODE_FENCE_RE.match(raw.strip())
    return m.group(1).strip() if m else raw.strip()


# ── street_insight 파서 (v1 street_narrator에서 추출) ────────────────────────
_SCENE_ENUM = {"idle", "passing", "browsing", "queueing", "engaged", "crowded"}
_ENGAGEMENT_ENUM = {"none", "low", "medium", "high"}
_SERVICE_ENUM = {"staffed", "gap", "busy", "unknown"}
_SEVERITY_ENUM = {"info", "warn", "danger"}
MAX_HIGHLIGHT_LEN = 30
MAX_HIGHLIGHTS = 3
MAX_RECO_LEN = 120
MAX_SUMMARY_LEN = 220
MAX_EVIDENCE_LEN = 80
MAX_EVIDENCE = 5
MAX_VISITOR_EST = 20


def _normalize_anomaly(a) -> dict | None:
    if a is None or not isinstance(a, dict):
        return None
    label = a.get("label")
    if not isinstance(label, str) or not label.strip():
        return None
    severity = a.get("severity")
    if severity not in _SEVERITY_ENUM:
        severity = "info"
    return {"label": label.strip()[:80], "severity": severity}


def _street_fallback(reason: str) -> StreetInsight:
    return StreetInsight(
        scene_label="unknown", engagement_level="none", service_state="unknown",
        visitor_count_est=0, staff_visible=False, summary="", recommendation="",
        highlight=[], evidence=[], anomaly=None, degraded_reason=reason,
    )


def parse_street_insight(raw: str) -> StreetInsight:
    """Pegasus/Claude 텍스트 → StreetInsight. 실패 시 degraded_reason 설정(raise 안 함)."""
    if not raw or not raw.strip():
        return _street_fallback("empty")

    stripped = strip_code_fence(raw)
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError:
        return _street_fallback("parse_fallback")
    if not isinstance(parsed, dict):
        return _street_fallback("parse_fallback")

    scene = parsed.get("scene_label")
    engagement = parsed.get("engagement_level")
    service = parsed.get("service_state")
    degraded: str | None = None

    if scene not in _SCENE_ENUM:
        scene = "unknown"
        degraded = "scene_label_invalid"
    if engagement not in _ENGAGEMENT_ENUM:
        engagement = "none"
        degraded = degraded or "engagement_invalid"
    if service not in _SERVICE_ENUM:
        service = "unknown"
        degraded = degraded or "service_invalid"

    visitor = parsed.get("visitor_count_est", 0)
    if not isinstance(visitor, int) or visitor < 0:
        visitor = 0
    visitor = min(visitor, MAX_VISITOR_EST)

    staff_visible = bool(parsed.get("staff_visible", False))

    summary = parsed.get("summary") or ""
    if not isinstance(summary, str):
        summary = ""
    summary = summary.strip()
    if len(summary) > MAX_SUMMARY_LEN:
        summary = summary[:MAX_SUMMARY_LEN] + "…"

    reco = parsed.get("recommendation") or ""
    if not isinstance(reco, str):
        reco = ""
    reco = reco.strip()
    if len(reco) > MAX_RECO_LEN:
        reco = reco[:MAX_RECO_LEN] + "…"

    raw_highlight = parsed.get("highlight") or []
    if not isinstance(raw_highlight, list):
        raw_highlight = []
    highlight: list[str] = []
    for h in raw_highlight[:MAX_HIGHLIGHTS]:
        if not isinstance(h, str):
            continue
        s = h.strip()
        if not s:
            continue
        if len(s) > MAX_HIGHLIGHT_LEN:
            s = s[:MAX_HIGHLIGHT_LEN] + "…"
        highlight.append(s)

    raw_evidence = parsed.get("evidence") or []
    if not isinstance(raw_evidence, list):
        raw_evidence = []
    evidence: list[str] = []
    for e in raw_evidence[:MAX_EVIDENCE]:
        if not isinstance(e, str):
            continue
        s = e.strip()
        if not s:
            continue
        if len(s) > MAX_EVIDENCE_LEN:
            s = s[:MAX_EVIDENCE_LEN] + "…"
        evidence.append(s)

    anomaly = _normalize_anomaly(parsed.get("anomaly"))

    return StreetInsight(
        scene_label=scene, engagement_level=engagement, service_state=service,
        visitor_count_est=visitor, staff_visible=staff_visible,
        summary=summary, recommendation=reco, highlight=highlight,
        evidence=evidence, anomaly=anomaly, degraded_reason=degraded,
    )


# ── zone_suggest 파서/검증 (bedrock_vision.py에서 추출) ───────────────────────
_REQUIRED_ZONES = ("zone_aware", "zone_approach", "zone_engage")


class ZonesValidationError(ValueError):
    pass


def _parse_zones_raw(raw: str) -> dict:
    """텍스트 → {zones, line_pass}. 검증은 별도. (bedrock_vision.parse_zones_response)"""
    stripped = strip_code_fence(raw)
    parsed = json.loads(stripped)
    return {
        "zones": {
            zid: {"polygon": parsed[zid]["polygon"]} for zid in _REQUIRED_ZONES
            if zid in parsed
        },
        "line_pass": parsed.get("line_pass") or {},
    }


def validate_zones(out: dict) -> None:
    """스키마/범위 검증. 위반 시 ZonesValidationError. (bedrock_vision.validate_zones)"""
    zones = out.get("zones") or {}
    for zid in _REQUIRED_ZONES:
        if zid not in zones:
            raise ZonesValidationError(f"missing zone: {zid}")
        poly = zones[zid].get("polygon")
        if not isinstance(poly, list) or len(poly) < 3:
            raise ZonesValidationError(f"polygon for {zid} must have >=3 points")
        for pt in poly:
            if not (isinstance(pt, list) and len(pt) == 2):
                raise ZonesValidationError(f"polygon point in {zid} must be [x,y]")
            x, y = pt
            if not (0 <= x <= 1 and 0 <= y <= 1):
                raise ZonesValidationError(f"polygon point in {zid} out of [0..1]: {pt}")
    lp = out.get("line_pass") or {}
    if "y" not in lp or not (0 <= float(lp["y"]) <= 1):
        raise ZonesValidationError("line_pass.y missing or out of [0..1]")
    if lp.get("direction") not in ("horizontal", "vertical"):
        raise ZonesValidationError("line_pass.direction must be horizontal|vertical")


def parse_zone_suggestion(raw: str) -> ZoneSuggestion:
    """텍스트 → ZoneSuggestion. 실패 시 degraded_reason 설정(raise 안 함)."""
    if not raw or not raw.strip():
        return ZoneSuggestion(zones={}, line_pass={}, degraded_reason="empty")
    try:
        out = _parse_zones_raw(raw)
        validate_zones(out)
    except (json.JSONDecodeError, ZonesValidationError, KeyError, TypeError, ValueError):
        return ZoneSuggestion(zones={}, line_pass={}, degraded_reason="zone_validate_fail")
    return ZoneSuggestion(zones=out["zones"], line_pass=out["line_pass"], degraded_reason=None)


# ── Gateway 진입점: task → DTO ───────────────────────────────────────────────
def normalize(task: str, raw_text: str):
    """task별 파서 디스패치. (DTO, degraded_reason) 반환."""
    if task in ("street_insight", "safety"):
        dto = parse_street_insight(raw_text)
        return dto, dto.degraded_reason
    if task == "zone_suggest":
        dto = parse_zone_suggestion(raw_text)
        return dto, dto.degraded_reason
    raise ValueError(f"unknown task: {task}")
