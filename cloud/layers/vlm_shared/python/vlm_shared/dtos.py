"""vlm_shared.dtos — VLM Gateway 도메인 엔티티.

StreetInsight는 v1 street_narrator의 ParsedResponse를 그대로 옮긴
것이다(필드/의미 동일). degraded_reason 필드로 C-04 폴백 신호를 전달한다.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any


# ── 분석 결과 DTO ────────────────────────────────────────────────────────────

@dataclass
class StreetInsight:
    """부스 응대 vision insight. 기존 ParsedResponse와 동일 스키마."""
    scene_label: str
    engagement_level: str
    service_state: str
    visitor_count_est: int
    staff_visible: bool
    summary: str
    recommendation: str
    highlight: list[str]
    evidence: list[str]
    anomaly: dict | None
    degraded_reason: str | None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ZoneSuggestion:
    """존 polygon 추천 결과."""
    zones: dict                      # {zone_id: {"polygon": [[x,y], ...]}}
    line_pass: dict                  # {"y": float, "direction": str}
    degraded_reason: str | None = None

    def to_dict(self) -> dict:
        return {"zones": self.zones, "line_pass": self.line_pass}


# ── 라우팅/비용 DTO ──────────────────────────────────────────────────────────

@dataclass(frozen=True)
class ModelChoice:
    provider: str                    # "pegasus" | "claude"
    model_id: str                    # 실제 Bedrock model/profile id
    input_kind: str                  # "image" | "video"


@dataclass
class BillableUnits:
    image_tokens: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    video_seconds: float = 0.0

    def merged_with(self, other: "BillableUnits") -> "BillableUnits":
        """캐스케이드 시 1차+2차 단위 합산."""
        return BillableUnits(
            image_tokens=self.image_tokens + other.image_tokens,
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            video_seconds=self.video_seconds + other.video_seconds,
        )


# ── 요청/응답 DTO ────────────────────────────────────────────────────────────

# 허용 task / input_kind (SECURITY-05 BR-V3)
TASKS = {"street_insight", "zone_suggest", "safety"}
INPUT_KINDS = {"image", "video"}


@dataclass
class AnalyzeRequest:
    thing: str
    role: str
    task: str
    input_kind: str
    request_id: str
    image_b64: str | None = None
    clip_b64: str | None = None
    signals: dict | None = None
    prompt_override: str | None = None
    model_override: str | None = None
    t0: str | None = None
    t1: str | None = None
    # 인입 트리거(periodic/dwell/burst/manual). 대시보드가 n.trigger로 소비하므로
    # Gateway가 그대로 통과시켜야 회귀가 없다. 미지정 시 "gateway".
    trigger: str = "gateway"

    @staticmethod
    def from_event(event: dict) -> "AnalyzeRequest":
        return AnalyzeRequest(
            thing=event.get("thing", ""),
            role=event.get("role", "street"),
            task=event.get("task", "street_insight"),
            input_kind=event.get("input_kind")
            or ("video" if event.get("clip_b64") else "image"),
            request_id=event.get("request_id", ""),
            image_b64=event.get("image_b64"),
            clip_b64=event.get("clip_b64"),
            signals=event.get("signals"),
            prompt_override=event.get("prompt_override"),
            model_override=event.get("model_override"),
            t0=event.get("t0"),
            t1=event.get("t1"),
            trigger=event.get("trigger") or "gateway",
        )

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class AnalyzeResult:
    dto: Any                         # StreetInsight | ZoneSuggestion
    model_id: str
    usd: float | None
    latency_ms: int
    degraded_reason: str | None
    cascaded: bool
    estimated: bool = True
