"""ClaudeAdapter — Anthropic Claude (이미지 비전).

기존 zones_calibrator/bedrock_vision.py:invoke 패턴 보존 (Anthropic Messages,
이미지 base64 블록 먼저, 그다음 text). cross-region inference profile id 사용
(bare model id는 on-demand InvokeModel 거부).

용도: zone_suggest 정밀(Sonnet 4.6) + street_insight 캐스케이드 2차(Haiku 4.5).
과금: 입력/출력 토큰 (이미지=visual tokens, 입력에 합산).
"""
from __future__ import annotations

from vlm_shared.dtos import BillableUnits

from .base import BaseBedrockAdapter, estimate_tokens_from_b64_image

CLAUDE_SONNET_MODEL_ID = "global.anthropic.claude-sonnet-4-6"
CLAUDE_HAIKU_MODEL_ID = "apac.anthropic.claude-haiku-4-5-20251001-v1:0"


class ClaudeAdapter(BaseBedrockAdapter):
    provider = "claude"
    input_kinds = {"image"}
    _read_timeout = 10

    def __init__(self, model_id: str = CLAUDE_SONNET_MODEL_ID, client=None,
                 max_tokens: int = 1024):
        super().__init__(client=client)
        self.model_id = model_id
        self._max_tokens = max_tokens

    def format_request(self, *, image_b64=None, clip_b64=None, prompt: str) -> dict:
        if not image_b64:
            raise ValueError("ClaudeAdapter requires image_b64 (image input)")
        # 기존 bedrock_vision.invoke body: 이미지 블록 먼저, text 나중.
        return {
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": self._max_tokens,
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "image", "source": {"type": "base64",
                                                 "media_type": "image/jpeg",
                                                 "data": image_b64}},
                    {"type": "text", "text": prompt},
                ],
            }],
        }

    def extract_text(self, response: dict) -> str:
        # Anthropic content-block format: 첫 text 블록
        parts = response.get("content") or []
        for p in parts:
            if isinstance(p, dict) and p.get("type") == "text":
                return p.get("text", "")
        return ""

    def billable_units(self, *, image_b64=None, clip_b64=None, response=None,
                       prompt="") -> BillableUnits:
        usage = (response or {}).get("usage") or {}
        # Bedrock Claude는 usage에 input_tokens/output_tokens 제공
        input_tokens = usage.get("input_tokens")
        output_tokens = usage.get("output_tokens")
        if input_tokens is None:
            # usage 없으면 근사: 이미지 토큰 + 프롬프트 토큰
            input_tokens = estimate_tokens_from_b64_image(image_b64) + max(1, len(prompt) // 3)
        if output_tokens is None:
            out_text = self.extract_text(response or {})
            output_tokens = max(1, len(out_text) // 3)
        return BillableUnits(input_tokens=input_tokens, output_tokens=output_tokens)


def build(model_id: str = CLAUDE_SONNET_MODEL_ID, client=None) -> ClaudeAdapter:
    return ClaudeAdapter(model_id=model_id, client=client)
