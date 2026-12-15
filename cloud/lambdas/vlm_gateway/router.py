"""ModelRouter — task+input → ModelChoice, 캐스케이드 다음 단계 결정.

Spec: business-logic-model.md §2, business-rules.md BR-Routing/BR-Cascade.

- select: 정책 테이블 + 저장된 오버라이드(SSM, FA2). 결정성(TP-12).
- next_in_cascade: degraded OR 저신뢰(unknown/anomaly) → 2차 모델 (FA1, max 1회).
"""
from __future__ import annotations

import logging
import os

from vlm_shared.dtos import ModelChoice
from vlm_shared.parsers import _SERVICE_ENUM  # noqa: F401 (의미 참조용)

from adapters.pegasus import PEGASUS_MODEL_ID
from adapters.claude import CLAUDE_SONNET_MODEL_ID, CLAUDE_HAIKU_MODEL_ID

log = logging.getLogger(__name__)


# 기본 정책 테이블. (task, input_kind) → (provider, model_id)
# 영상 분석은 Pegasus, 존 제안(정지 이미지)은 Claude.
POLICY: dict[tuple[str, str], tuple[str, str]] = {
    ("street_insight", "video"): ("pegasus", PEGASUS_MODEL_ID),
    ("zone_suggest", "image"): ("claude", CLAUDE_SONNET_MODEL_ID),
    ("safety", "video"): ("pegasus", PEGASUS_MODEL_ID),
}

# 캐스케이드 2차 모델 (저가 1차 → 정밀 2차). task → (provider, model_id)
CASCADE: dict[str, tuple[str, str]] = {
    "street_insight": ("claude", CLAUDE_HAIKU_MODEL_ID),
    "safety": ("claude", CLAUDE_HAIKU_MODEL_ID),
    "zone_suggest": ("claude", CLAUDE_SONNET_MODEL_ID),  # 이미 claude면 캐스케이드 안 함
}

_PROVIDER_INPUT_KINDS = {
    "claude": {"image"},
    "pegasus": {"video"},
}


class OverrideStore:
    """대시보드 모델 오버라이드를 SSM에서 read (FA2). 미설정 시 None.

    파라미터 경로: /demo/vlm/override/{thing}/{task} → provider 문자열.
    """
    def __init__(self, ssm_client=None, prefix: str = "/demo/vlm/override"):
        self._ssm = ssm_client
        self._prefix = prefix

    def _get_ssm(self):
        if self._ssm is None:
            import boto3
            self._ssm = boto3.client("ssm")
        return self._ssm

    def get(self, thing: str, task: str) -> str | None:
        if os.environ.get("VLM_OVERRIDE_DISABLED") == "1":
            return None
        name = f"{self._prefix}/{thing}/{task}"
        try:
            resp = self._get_ssm().get_parameter(Name=name)
            return (resp.get("Parameter") or {}).get("Value") or None
        except Exception:
            # 미설정/조회 실패는 정책 fallback (BR-R2). 조용히 None.
            return None


def _resolve(provider: str, input_kind: str) -> ModelChoice | None:
    """provider + input_kind → ModelChoice (provider가 input_kind 지원 시)."""
    if input_kind not in _PROVIDER_INPUT_KINDS.get(provider, set()):
        return None
    model_id = {
        "pegasus": PEGASUS_MODEL_ID,
        "claude": CLAUDE_SONNET_MODEL_ID,
    }[provider]
    return ModelChoice(provider=provider, model_id=model_id, input_kind=input_kind)


def select(task: str, input_kind: str, override: str | None = None) -> ModelChoice:
    """1차 모델 결정. override(provider 문자열)가 유효하면 우선(BR-R1/R4)."""
    if override:
        choice = _resolve(override, input_kind)
        if choice is not None:
            return choice
        log.warning("override provider %s unsupported for input_kind %s; policy fallback",
                    override, input_kind)
    key = (task, input_kind)
    if key not in POLICY:
        raise ValueError(f"unsupported task/input combo: {key}")
    provider, model_id = POLICY[key]
    return ModelChoice(provider=provider, model_id=model_id, input_kind=input_kind)


def _low_confidence(task: str, dto) -> bool:
    """저신뢰 신호 (FA1, BR-C3)."""
    if task in ("street_insight", "safety"):
        if dto.scene_label == "unknown" or dto.service_state == "unknown":
            return True
        if dto.anomaly is not None and dto.anomaly.get("severity") in ("warn", "danger"):
            return True
        return False
    if task == "zone_suggest":
        return dto is None or getattr(dto, "degraded_reason", None) is not None
    return False


def next_in_cascade(task: str, prev: ModelChoice, dto) -> ModelChoice | None:
    """에스컬레이션 판단 (BR-C1~3, max 1회). 없으면 None."""
    if prev.provider == "claude":      # 이미 최상위 (BR-C1)
        return None
    degraded = getattr(dto, "degraded_reason", None)
    if degraded is None and not _low_confidence(task, dto):
        return None
    if task not in CASCADE:
        return None
    provider, model_id = CASCADE[task]
    # 캐스케이드 2차는 이미지 입력 가정 (Claude). 1차가 video였어도 2차는 스냅샷으로.
    return ModelChoice(provider=provider, model_id=model_id, input_kind="image")
