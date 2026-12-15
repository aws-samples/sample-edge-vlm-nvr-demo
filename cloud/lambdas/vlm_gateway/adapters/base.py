"""ProviderAdapter — provider별 요청 포맷·invoke·응답 추출 추상화.

Strategy 패턴(NFR P4). 공통 인터페이스 뒤에 Pegasus(invoke_model) /
Claude(Messages)의 차이를 격리한다. 새 모델은 이 인터페이스 구현만으로 추가(SCALE-3).
"""
from __future__ import annotations

import time
from typing import Protocol

import boto3
from botocore.config import Config

from vlm_shared.dtos import BillableUnits


def make_bedrock_client(read_timeout: int = 20):
    """공통 bedrock-runtime 클라이언트. retries=1 (기존 패턴, SECURITY-15 fail-fast)."""
    return boto3.client(
        "bedrock-runtime",
        config=Config(read_timeout=read_timeout, retries={"max_attempts": 1}),
    )


class ProviderAdapter(Protocol):
    provider: str
    model_id: str
    input_kinds: set[str]            # {"image"} | {"video"} | {"image", "video"}

    def format_request(self, *, image_b64: str | None, clip_b64: str | None,
                       prompt: str) -> dict: ...

    def extract_text(self, response: dict) -> str: ...

    def billable_units(self, *, image_b64: str | None, clip_b64: str | None,
                       response: dict, prompt: str) -> BillableUnits: ...

    def invoke(self, body: dict) -> tuple[dict, int]: ...


class BaseBedrockAdapter:
    """invoke 공통 구현 (Bedrock invoke_model). 어댑터별로 format/extract만 override."""
    provider: str = ""
    model_id: str = ""
    input_kinds: set[str] = set()
    _read_timeout: int = 20

    def __init__(self, client=None):
        self._client = client

    def _get_client(self):
        if self._client is None:
            self._client = make_bedrock_client(self._read_timeout)
        return self._client

    def invoke(self, body: dict) -> tuple[dict, int]:
        import json
        t0 = time.time()
        resp = self._get_client().invoke_model(
            modelId=self.model_id,
            body=json.dumps(body),
            contentType="application/json",
            accept="application/json",
        )
        latency_ms = int((time.time() - t0) * 1000)
        payload = json.loads(resp["body"].read())
        return payload, latency_ms


def estimate_tokens_from_b64_image(image_b64: str | None) -> int:
    """이미지 토큰 근사 (해상도 미상 시 base64 길이 기반 휴리스틱).

    정확한 토큰은 provider 응답 usage에서 얻는 게 이상적이나, Pegasus/일부 provider는
    이미지 토큰을 노출하지 않으므로 보수적 근사를 둔다. 720p JPEG ≈ 1200-1300 토큰.
    base64 길이 ~200KB → 약 1300. 단순 상수 + 길이 보정.
    """
    if not image_b64:
        return 0
    # 720p 기준 ~1300, 길이에 약하게 비례 (상한 2400 = 1080p 근처)
    approx = 1300
    return min(approx, 2400)
