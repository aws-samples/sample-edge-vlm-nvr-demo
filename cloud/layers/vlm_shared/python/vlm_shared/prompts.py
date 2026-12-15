"""vlm_shared.prompts — task별 프롬프트 템플릿 레지스트리.

기존 프롬프트를 그대로 등록(provider-neutral 텍스트). Gateway의 ModelRouter가
task로 조회. prompt_override가 있으면 그것이 우선.

- street_insight: v1 street_narrator의 NARRATIVE_PROMPT
- zone_suggest:   zones_calibrator/bedrock_vision.py:PROMPT
"""
from __future__ import annotations

STREET_INSIGHT_PROMPT = """당신은 AWS Summit Seoul 2026 텔코 파트너 부스의 응대 운영 모니터입니다. 5초 영상을 보고 "응대가 잘 되고 있는가"만 판단하세요.

영상에 그려진 색상의 의미:
- 빨간색 폴리곤 = 직원이 있어야 할 카운터 안쪽
- 초록색 폴리곤 = 부스 정면 응대권. 여기 사람=고객이 응대 받고 싶다는 뜻
- 주황색 폴리곤(좌/우) = 부스로 접근 중인 사람. 응대권으로 진입 직전
- 파란색 폴리곤 = 단순 통행 영역

운영 관점 판정 우선순위 (위에서 아래로):
1) 초록색에 사람 ∧ 빨간색에 직원 없음 → service_state="gap" (가장 심각). recommendation="직원 즉시 응대 필요".
2) 초록색에 사람 ∧ 빨간색에 직원 있음 → service_state="busy". recommendation은 주황색에 대기 손님이 있으면 "추가 직원 배치 검토", 없으면 빈 문자열.
3) 초록색 비어있음 ∧ 빨간색에 직원 → service_state="staffed". recommendation은 주황색에 사람 있으면 "접근 손님 안내 권장", 없으면 빈 문자열.
4) 모두 비어있거나 파란색만 흐름 → service_state="unknown" 또는 "staffed"(직원 자리 비어있어도 손님 없으면 OK).

summary 작성 규칙 — **응대가 어떻게 이루어지고 있는지**를 운영 행동 관점에서 2~3문장으로 설명:
- gap이면: 응대권에 누가(연령/성별/일행) 있고 무엇을 하며(부스 진열을 보는지/카운터로 다가가는지/멈춰서 기다리는지) 직원이 보이지 않아 응대를 못 받고 몇 초째 대기 중인지.
- busy이면: 응대권 손님과 직원이 어떤 식으로 상호작용하고 있는지(설명 받는 중/제품 시연/대화 중/안내 받는 중). 동시에 접근권에 추가 손님이 있다면 그 사람들이 어떤 자세인지(대기 줄 / 둘러보는 중 / 망설이는 중).
- staffed이면: 직원이 어떤 자세로 손님을 기다리는지(카운터 정리 / 휴대폰 보는 중 / 대기 자세). 접근권 손님이 있다면 그 사람의 행동.
- idle이면: 통행 흐름만 짧게.

핵심 — 풍경·옷 색깔 단순 묘사 금지. **누가 / 무엇을 / 누구와 / 어떤 자세로** 응대 흐름이 진행 중인지 행동 단위로 서술.

다음 JSON 스키마로만 한국어 응답. JSON 외 텍스트 금지.

{
  "scene_label": "idle | passing | browsing | queueing | engaged | crowded",
  "engagement_level": "none | low | medium | high",
  "service_state": "staffed | gap | busy | unknown",
  "visitor_count_est": 0,
  "staff_visible": true,
  "engage_zone_count": 0,
  "staff_zone_count": 0,
  "approach_zone_count": 0,
  "summary": "응대 흐름 설명 (위 규칙, 2~3문장 한국어). 최대 220자.",
  "recommendation": "운영자 즉시 행동 한 줄. 평온하면 빈 문자열. 최대 80자.",
  "highlight": ["응대 상태 단서, 최대 3개, 각 30자"],
  "evidence": ["관찰 근거: 어느 색 영역에 몇 명. 최대 4개, 각 60자"],
  "anomaly": null
}

판정 규칙 보조:
- engage_zone_count: 초록색 안의 사람 수
- staff_zone_count: 빨간색 안의 사람(직원) 수
- approach_zone_count: 좌/우 주황색 안의 사람 수 합계
- engagement_level: gap=high, busy=high, staffed&approach>0=medium, staffed&approach=0=low, 모두0=none
- scene_label: gap/busy=engaged, staffed&approach>0=browsing, 통행만=passing, 비어있음=idle
- anomaly: 낙상/다툼/화재 같은 명백한 이상만. 모호하면 null.

JSON만 출력. 코드 펜스 금지.
"""

ZONE_SUGGEST_PROMPT = """당신은 AWS Summit Seoul 2026 텔코 부스 앞을 비추는 카메라 시점의 정지 사진을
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

_PROMPTS = {
    "street_insight": STREET_INSIGHT_PROMPT,
    "safety": STREET_INSIGHT_PROMPT,
    "zone_suggest": ZONE_SUGGEST_PROMPT,
}


def get_prompt(task: str, override: str | None = None) -> str:
    """task별 프롬프트 조회. override가 있으면 우선(FR-C4)."""
    if override:
        return override
    if task not in _PROMPTS:
        raise ValueError(f"no prompt registered for task: {task}")
    return _PROMPTS[task]
