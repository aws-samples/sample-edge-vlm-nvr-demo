"""PegasusAdapter — TwelveLabs Pegasus 1.2 (영상 네이티브).

v1 street_narrator의 invoke_pegasus 패턴을 그대로 보존.
중요: body는 inputPrompt + mediaSource만. temperature/maxOutputTokens 추가 시
일부 fragmented MP4가 ValidationException으로 거부됨(2026-05-28 디버그). 출력 길이는
프롬프트 + 파서 truncation으로 통제 (BR-Cp3).

과금: 영상 초당 $0.00049 + 출력 토큰. 입력 프롬프트 무료.
"""
from __future__ import annotations


from vlm_shared.dtos import BillableUnits

from .base import BaseBedrockAdapter

PEGASUS_MODEL_ID = "twelvelabs.pegasus-1-2-v1:0"


class PegasusAdapter(BaseBedrockAdapter):
    provider = "pegasus"
    model_id = PEGASUS_MODEL_ID
    input_kinds = {"video"}
    _read_timeout = 20

    def format_request(self, *, image_b64=None, clip_b64=None, prompt: str) -> dict:
        if not clip_b64:
            raise ValueError("PegasusAdapter requires clip_b64 (video input)")
        # 기존 패턴: inputPrompt + mediaSource만. sampling 파라미터 금지.
        return {
            "inputPrompt": prompt,
            "mediaSource": {"base64String": clip_b64},
        }

    def extract_text(self, response: dict) -> str:
        # 기존 invoke_pegasus 응답 디코드 로직 보존
        msg = response.get("message")
        if isinstance(msg, str):
            return msg
        if isinstance(msg, dict) and isinstance(msg.get("content"), str):
            return msg["content"]
        return response.get("text") or response.get("output") or ""

    def billable_units(self, *, image_b64=None, clip_b64=None, response=None,
                       prompt="") -> BillableUnits:
        # 영상 길이는 clip duration. 윈도우 5초가 기본(NarrativeWindowSecs).
        # 정확한 초는 ffprobe 필요하나 비용 추정엔 설정 윈도우(5s) 사용.
        video_seconds = 5.0
        # 출력 토큰 근사: 응답 텍스트 길이 / 3 (한국어 대략)
        out_text = self.extract_text(response or {})
        output_tokens = max(1, len(out_text) // 3)
        return BillableUnits(video_seconds=video_seconds, output_tokens=output_tokens)


def build(client=None) -> PegasusAdapter:
    return PegasusAdapter(client=client)
