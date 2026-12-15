"""Prompt templates for the booth_wine_agent flow.

Single Pegasus call: 10s wine-corner clip → analysis JSON. No follow-up
Claude pass; the model is asked directly for the action card.

Booth wine SKUs (AWS Summit Seoul 2026 Industry Village):
  A. Sylvain Pataille Marsannay 2023  · 검은색 실링 / 보라색 레이블
  B. Grove Mill Sauvignon Blanc       · 청록색 실링 / 청록색 레이블
  C. Voerzio Barolo 2021              · 빨강색 실링 / 베이지 아트 레이블
  D. Odyssee 319 Champagne            · 금색 실링 / 흰색 아트 레이블

The seal (foil capsule covering the cork) sits at the bottle neck and is
the most reliable identifier from a ceiling camera — label text OCR is
unreliable at this angle/resolution, but seal color is large and
distinctly coloured (검정/청록/빨강/금색).
"""

WINE_ANALYSIS_PROMPT = """이것은 매장 와인 코너의 10초 CCTV 클립입니다.
카메라는 천장형 또는 측면형 둘 다 가능합니다 — 4병이 놓인 테이블에 사람이 다가오면
와인에 관심을 보이는 것입니다.
이 영상에서 고객의 행동을 분석하여 어떤 와인을 보고 있는지, 그리고 직원 응대가 필요한지 판단하세요.

테이블에 진열된 와인 4종 (위치는 매번 달라질 수 있음):
  A. Sylvain Pataille Marsannay 2023  · 검은색 실링 / 보라색 레이블 / 부르고뉴 병형(어깨 완만)
  B. Grove Mill Sauvignon Blanc       · 청록색 실링 / 청록색 레이블 / 보르도 병형(어깨 각짐)
  C. Voerzio Barolo 2021              · 빨강색 실링 / 베이지 아트 레이블 / 부르고뉴 병형
  D. Odyssee 319 Champagne            · 금색 실링 / 흰색 아트 레이블 / 샴페인 병형(두껍고 큼)

식별 단서 (우선순위 순):
  1) 실링/캡슐 색 (병 목 부분, 가장 큰 색 단서):
     - 검은색 → A
     - 청록색 → B
     - 빨강색 → C
     - 금색   → D
  2) 레이블 색감 (실링이 가려졌을 때):
     - 보라색 톤  → A
     - 청록색 톤  → B
     - 베이지/크림 + 와인색 글자 → C
     - 흰색 + 금색 글자          → D
  3) 병 모양 (실링·레이블이 안 보일 때):
     - 두껍고 큰 샴페인 병 → D
     - 어깨가 각진 보르도 병 → B
     - 어깨가 완만한 부르고뉴 병 → A 또는 C (이때 색으로 구분)

손에 든 와인의 단서가 (1)/(2)/(3) 중 하나라도 명확하면 그 SKU로 답하세요.
세 가지 단서가 모두 모호할 때만 picked_wine="unknown".
사람이 와인을 만지지 않으면 picked_wine="none".

다음 JSON 포맷으로만 응답:
{
  "situation": "한 줄 상황 (25자 이내, 한국어)",
  "behavior": "관찰된 시간적 행동 시퀀스 (30자 이내, 한국어)",
  "picked_wine": "A | B | C | D | none | unknown",
  "engagement": "approach | inspect | compare | hesitate | decide | leave",
  "estimate": "예상 의사결정 (15자 이내)",
  "action": "직원 권장 액션 (25자 이내)",
  "urgency": "high | medium | low",
  "confidence": 0.0~1.0
}

engagement 정의 (행동 시퀀스 기반):
- approach : 다가오는 중, 아직 와인을 잡지 않음
- inspect  : 한 병을 잡고 5초+ 가만히 살펴봄 (한 곳만 응시)
- compare  : 두 병 이상을 들었다 놨다 반복 (8초+ 머묾)
- hesitate : 한 손에 든 채 8초+ 결정 못 하고 망설임
- decide   : 한 병을 들고 자리를 뜨려는 동작
- leave    : 와인을 만지지 않고 통과

engagement → urgency 매핑:
- approach              → low    (아직 응대 시점 아님)
- inspect               → low    (스스로 결정 중, 방해 금물)
- compare               → medium (취향 비교 중 — 직원 추천 효과적)
- hesitate              → high   (결정 도움 절실)
- decide                → high   (구매 직전 — 보조/계산 안내)
- leave                 → low    (관심 없음)

주의:
- 시선 방향과 표정은 추론 금지 (카메라/해상도 한계)
- 라벨 글자(OCR)도 추론 금지 — 색감/톤만 사용
- 행동 시퀀스(접근/들었다/놨다/머묾) + 실링·레이블 색 + 병 모양으로만 판단
- 사람이 안 보이면 confidence=0.0, picked_wine="none", engagement="leave", urgency="low"
- 두 병 이상을 동시에 보는 중이면 picked_wine은 "마지막으로 손에 든" 와인
- picked_wine이 A/B/C/D 중 하나로 식별됐을 때 confidence는 0.6 이상으로 설정
"""

# Test contract anchor: the canonical 8-field analysis shape. Used by tests to
# assert the parser/prompt stay in sync; handler.py does not validate against it.
EXPECTED_FIELDS = (
    "situation", "behavior", "picked_wine", "engagement",
    "estimate", "action", "urgency", "confidence",
)
ALLOWED_URGENCY = ("high", "medium", "low")
ALLOWED_PICKED_WINE = ("A", "B", "C", "D", "none", "unknown")
ALLOWED_ENGAGEMENT = (
    "approach", "inspect", "compare", "hesitate", "decide", "leave",
)

# Wine SKU catalogue — surfaced to the dashboard so the modal can render
# a chip with the human-readable name + seal/label colour cues without
# duplicating the constants on the frontend.
# ─────────────────────────────────────────────────────────────────────────
# Source-of-truth catalogue for the 4 booth wines. Surfaced verbatim to the
# dashboard via picked_wine_meta (GuideCardPayload + StaffNotification) and
# rendered by GuideCard / BoothEventModal / WineDetailPanel. Schema mirrors
# dashboard/src/types/booth.ts:WineCatalogEntry — keep in lockstep.
#
# Sensory profile is on a 1–5 ordinal scale (5 = highest). Pairings is a
# short curated list (3–6 items) the booth staff can read out loud. The
# `price_low_krw` is the lowest verified retail in KRW (정적 — the demo
# does NOT call wine-searcher / external APIs at runtime, per AWS-First
# constraint C-02). When the wine market drifts, edit this file.
# ─────────────────────────────────────────────────────────────────────────
WINE_CATALOG = {
    "A": {
        "code": "A",
        "name": "Sylvain Pataille Marsannay 2023",
        "name_ko": "실뱅 파타이 마르사네 2023",
        "seal_color": "검은색",
        "label_color": "보라색",
        "region": "프랑스 부르고뉴 · 코트 드 뉘 · 마르사네",
        "varietal": ["Pinot Noir 100%"],
        "vintage_year": 2023,
        "abv": 13.0,
        "body": 3,
        "sweetness": 1,
        "acidity": 4,
        "tannin": 3,
        "oak": 2,
        "tasting_notes": "체리·라즈베리·제비꽃 향에 부드러운 흙 미네랄. 가벼운 탄닌과 산뜻한 산미가 균형을 잡는 우아한 부르고뉴.",
        "pairings": [
            "오리 가슴살 로스트",
            "버섯 리조토",
            "한우 등심 미디엄레어",
            "참치 타다키",
            "까망베르 치즈",
        ],
        "serving_temp_c": "14–16",
        "decant_minutes": 30,
        "price_low_krw": 95000,
        "awards": ["Decanter 92pt", "James Suckling 91pt"],
        "producer_url": "https://www.sylvain-pataille.fr/",
    },
    "B": {
        "code": "B",
        "name": "Grove Mill Sauvignon Blanc",
        "name_ko": "그로브 밀 소비뇽 블랑",
        "seal_color": "청록색",
        "label_color": "청록색",
        "region": "뉴질랜드 말보로",
        "varietal": ["Sauvignon Blanc 100%"],
        "vintage_year": 2024,
        "abv": 12.5,
        "body": 2,
        "sweetness": 1,
        "acidity": 5,
        "tannin": 1,
        "oak": 1,
        "tasting_notes": "구즈베리·패션후르츠·풋고추의 강렬한 향에 라임 같은 산뜻한 산미. 여름에 차게 마시기 좋은 클래식 말보로 스타일.",
        "pairings": [
            "굴 / 조개찜",
            "샐러드 + 산양 치즈",
            "봉골레 파스타",
            "초밥 / 회",
            "타이 그린 커리",
        ],
        "serving_temp_c": "8–10",
        "decant_minutes": 0,
        "price_low_krw": 39000,
        "awards": ["Wine Enthusiast 90pt", "Sustainable Winegrowing NZ 인증"],
        "producer_url": "https://www.grovemill.co.nz/",
    },
    "C": {
        "code": "C",
        "name": "Voerzio Barolo 2021",
        "name_ko": "보에르치오 바롤로 2021",
        "seal_color": "빨강색",
        "label_color": "베이지 아트",
        "region": "이탈리아 피에몬테 · 바롤로 DOCG",
        "varietal": ["Nebbiolo 100%"],
        "vintage_year": 2021,
        "abv": 14.5,
        "body": 5,
        "sweetness": 1,
        "acidity": 4,
        "tannin": 5,
        "oak": 4,
        "tasting_notes": "장미·말린 체리·타르·가죽의 복합적인 향에 단단한 탄닌이 길게 이어지는 풀바디. '와인의 왕'이라 불리는 바롤로의 정수.",
        "pairings": [
            "송로버섯 파스타",
            "오소부코",
            "비스테카 알라 피오렌티나",
            "숙성 파르미지아노",
            "사슴 / 멧돼지 스튜",
        ],
        "serving_temp_c": "16–18",
        "decant_minutes": 90,
        "price_low_krw": 185000,
        "awards": ["Wine Spectator 95pt", "Robert Parker 94pt"],
        "producer_url": "https://www.voerzio.it/",
    },
    "D": {
        "code": "D",
        "name": "Odyssee 319 Champagne",
        "name_ko": "오디세 319 샹파뉴",
        "seal_color": "금색",
        "label_color": "흰색 아트",
        "region": "프랑스 샹파뉴 · 코트 데 블랑",
        "varietal": ["Chardonnay 60%", "Pinot Noir 30%", "Pinot Meunier 10%"],
        "vintage_year": 2019,
        "abv": 12.5,
        "body": 3,
        "sweetness": 2,
        "acidity": 5,
        "tannin": 1,
        "oak": 2,
        "tasting_notes": "흰꽃·브리오슈·구운 아몬드의 섬세한 향에 정밀한 버블과 크리미한 무스. 코트 데 블랑 특유의 미네랄 피니시가 길다.",
        "pairings": [
            "캐비어 / 굴",
            "농어 카르파초",
            "랍스터 그라탕",
            "트러플 리소토",
            "딸기 디저트",
        ],
        "serving_temp_c": "6–8",
        "decant_minutes": 0,
        "price_low_krw": 165000,
        "awards": ["Wine Advocate 93pt", "Champagne Magazine Editor's Pick"],
        "producer_url": "https://odyssee319.com/",
    },
}
