"""vlm_shared — VLM Gateway 공유 모듈 (Lambda Layer).

Unit A에서 추출. Gateway + street_narrator + zones_calibrator + booth_wine_agent 공유.

- dtos:    도메인 DTO (StreetInsight, ZoneSuggestion, ModelChoice, ...)
- parsers: provider-agnostic 응답 파서/검증 (parse_street_insight, parse_zones, ...)
- media:   영상 정규화 (remux_to_mp4)
- prompts: task별 프롬프트 템플릿
"""
from . import dtos, parsers, media, prompts  # noqa: F401

__all__ = ["dtos", "parsers", "media", "prompts"]
