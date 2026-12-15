# cloud/lambdas/zones_calibrator/bedrock_vision.py
"""Claude Sonnet 4.6 vision invoke + zone JSON parser/validator.
"""
import json
import re
import time

import boto3
from botocore.config import Config

# Claude Sonnet 4.6 is only invocable through a cross-region inference profile;
# the bare anthropic.claude-sonnet-4-6 model id rejects InvokeModel with
# "Invocation … with on-demand throughput isn't supported." Use the global
# inference profile id (works across enabled regions in ap-northeast-2 too).
CLAUDE_MODEL_ID = "global.anthropic.claude-sonnet-4-6"

PROMPT = """당신은 AWS Summit Seoul 2026 텔코 부스 앞을 비추는 카메라 시점의 정지 사진을
보고, 매장분석용 zone polygon을 추천합니다. 카메라는 부스 모서리 상단에서
부스 앞 통로를 45도 각도로 내려다봅니다. 부스(직원이 응대하는 위치)는 사진의
**하단**(카메라에 가장 가까운 쪽)에 있고, 통로의 먼 끝은 사진 **상단**입니다.

좌표는 모두 정규화 (0..1)로 사용하세요. (0,0)=좌상단, (1,1)=우하단.
다음 JSON 스키마를 정확히 따라 응답하세요. JSON 외 텍스트 금지.

{
  "zone_aware":    {"polygon": [[x,y], [x,y], [x,y], [x,y]]},
  "zone_approach": {"polygon": [[x,y], [x,y], [x,y], [x,y]]},
  "zone_engage":   {"polygon": [[x,y], [x,y], [x,y], [x,y]]},
  "line_pass":     {"y": 0.0, "direction": "horizontal"}
}

zone 정의 (위→아래 = 멀리→부스 방향, 통행 → 접근 → 응대 깔때기):
- zone_aware: 사진 **상단**(부스에서 가장 먼 영역). 사람이 카메라 시야에 들어와
  부스 쪽으로 향하기 시작하는 영역. 통로 폭 전체로 가장 넓다.
- zone_approach: **중간 띠**. 부스 바로 앞에서 살펴보거나 멈칫하는 자리.
  zone_aware보다 좁고 zone_engage보다 위(멀리).
- zone_engage: 사진 **하단**(카메라/부스에 가장 가까운 영역). 직원과 방문자가
  대화하는 응대 가능 거리. 폭은 부스 정면 폭에 맞춰 가장 넓을 수도 있다.

세 zone은 위→아래 순서대로 zone_aware → zone_approach → zone_engage가 쌓이고
서로 겹치지 않게.

line_pass: zone_aware와 zone_approach의 경계 y값 정도(보통 0.30 근처) 또는
zone_approach와 zone_engage의 경계(보통 0.55 근처) 중 부스 정문 통과선에
가까운 쪽을 선택. direction은 "horizontal".

JSON만 출력하세요.
"""

# Operator-supplied hints are appended to the base PROMPT under this header so
# the model treats them as additional guidance, not as a replacement for the
# zone schema/contract above. Capped to keep token usage and prompt-injection
# surface bounded.
_HINT_HEADER = "\n\n운영자 추가 지시(이 지시가 위 기본 규칙과 충돌하면 기본 규칙을 우선):\n"
MAX_HINT_LEN = 500

_CODE_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*\n?(.*?)\n?```\s*$", re.DOTALL)
_REQUIRED_ZONES = ("zone_aware", "zone_approach", "zone_engage")


def _build_prompt(user_hint: str | None) -> str:
    """Append a sanitized operator hint to the base PROMPT, if provided."""
    if not user_hint:
        return PROMPT
    hint = user_hint.strip()[:MAX_HINT_LEN]
    if not hint:
        return PROMPT
    return PROMPT + _HINT_HEADER + hint + "\n\nJSON만 출력하세요.\n"

_client = None


class ZonesValidationError(ValueError):
    pass


def _get_client():
    global _client
    if _client is None:
        _client = boto3.client(
            "bedrock-runtime",
            config=Config(read_timeout=30, retries={"max_attempts": 1}),
        )
    return _client


def invoke(image_b64: str, user_hint: str | None = None) -> tuple[str, int]:
    """Invoke Claude Sonnet 4.6 with the image and an optional operator hint.

    Returns (raw_text, latency_ms).
    """
    body = {
        "anthropic_version": "bedrock-2023-05-31",
        "max_tokens": 1024,
        "messages": [{
            "role": "user",
            "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                              "data": image_b64}},
                {"type": "text", "text": _build_prompt(user_hint)},
            ],
        }],
    }
    t0 = time.time()
    resp = _get_client().invoke_model(
        modelId=CLAUDE_MODEL_ID,
        body=json.dumps(body),
        contentType="application/json",
        accept="application/json",
    )
    latency_ms = int((time.time() - t0) * 1000)
    payload = json.loads(resp["body"].read())
    parts = payload.get("content") or []
    for p in parts:
        if isinstance(p, dict) and p.get("type") == "text":
            return p.get("text", ""), latency_ms
    return "", latency_ms


def _strip_code_fence(raw: str) -> str:
    m = _CODE_FENCE_RE.match(raw.strip())
    return m.group(1).strip() if m else raw.strip()


def parse_zones_response(raw: str) -> dict:
    """Parse Claude raw text into {zones, line_pass}. Caller still must validate()."""
    stripped = _strip_code_fence(raw)
    parsed = json.loads(stripped)
    out = {
        "zones": {
            zid: {"polygon": parsed[zid]["polygon"]} for zid in _REQUIRED_ZONES
            if zid in parsed
        },
        "line_pass": parsed.get("line_pass") or {},
    }
    return out


def validate_zones(out: dict) -> None:
    """Raise ZonesValidationError on schema/range issues."""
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
