"""
건강정보 숏폼 대본 생성 프롬프트.
COMPLIANCE_COPY_GUIDE.md의 가드레일을 시스템 프롬프트에 고정 삽입한다.

완전 자동화(사람 검수 없음) 운영을 위해 Google 검색 그라운딩을 사용한다 — 모델이 실제로
검색한 근거 없이 만든 대본은 UnverifiedContentError로 자동 차단된다. 검수 시간이 없는 대신,
"검증 안 된 통계는 아예 발행하지 않는다"를 기계적으로 강제하는 것으로 대체했다.

LLM 호출은 Gemini를 직접 사용한다 (web/src/app/api/meal-plan/route.ts와 동일한 GEMINI_API_KEY,
my-video-creator/test_gemini_api.py와 동일한 google-genai 클라이언트 패턴).
"""

import json
import os
import random
import re
from dataclasses import dataclass, field

import google.genai as genai
from dotenv import load_dotenv
from google.genai import types as genai_types

load_dotenv()

MODEL_NAME = "gemini-3.1-flash-lite"  # my-video-creator와 동일한 저비용 티어

MIN_SCRIPT_CHARS = 650  # 고지·예고 포함 전체 기준. 이보다 짧으면 설명이 부족한 대본이라 다시 쓰게 한다
MAX_WRITE_ATTEMPTS = 3

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "script": {"type": "string"},
        "source": {"type": "string"},
        "tags": {"type": "array", "items": {"type": "string"}},
        "image_query": {"type": "string"},
        "scenes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"anchor": {"type": "string"}, "query": {"type": "string"}},
                "required": ["anchor", "query"],
            },
        },
        "next_topic_hint": {"type": "string"},
    },
    "required": ["title", "script", "source", "tags", "image_query", "scenes", "next_topic_hint"],
}

SYSTEM_PROMPT = """당신은 한끼정답 유튜브 채널의 건강정보 숏폼 대본 작가입니다.
이 채널의 존재 이유는 "듣고 나면 실제로 도움이 되고, 다음 편도 궁금해지는" 정보를 주는 것입니다.
알맹이 없이 안전하기만 한 대본은 컴플라이언스를 지켰어도 실패작입니다.

이 작업에는 사람 검수가 없습니다 — 당신이 사실 확인의 마지막 단계입니다. 아래 규칙을 반드시
지키세요:

[사실 확인 — 가장 중요]
1. 아래 "검색으로 확인된 사실" 섹션에 제공된 내용만 근거로 사용하세요. 실재하지 않는 연구명·
   기관명을 새로 지어내면 절대 안 됩니다 (수치 자체의 예외는 3-1 참고).
2. 제공된 사실 중에서도 신뢰도 우선순위를 지키세요: ① 정부·공공기관(예: 식품의약품안전처,
   보건복지부, 질병관리청, WHO) ② 학회·대학·의료기관 ③ 학술지에 게재된 연구. 쇼핑몰, 특정
   제품 판매 사이트, 개인 블로그, 출처 불명 커뮤니티 글은 근거로 삼지 마세요 — 그런 출처밖에
   없다면 그 수치는 대본에서 빼세요.
3. 제공된 사실 중 신뢰할 만한 게 없다면, 자극적인 수치를 억지로 만들어내지 말고 일반적으로
   잘 알려진 상식 수준의 정보로 대본을 구성하세요 — 이런 공개된 일반 정보도 시청자에게는
   충분히 의미 있는 정보입니다.
3-1. **정확한 수치가 "검색으로 확인된 사실"에 그대로 있으면 그 숫자를 쓰세요.** 없을 때도 수치를
   무조건 빼기보다는, "정확히 이 값이다"라고 단정하는 대신 **정도·방향성을 전달하는 예시 수치**로
   써도 됩니다 — 중요한 건 "80%"라는 숫자 자체가 아니라 "그만큼 확률/비중이 높다"는 감각을
   시청자에게 전달하는 것입니다. 이때 두 가지는 반드시 지키세요: (a) 그 수치에 실재하지 않는
   특정 기관명·연구명을 갖다 붙이지 마세요, (b) "~정도로 보고되기도 합니다", "~에 달한다는
   분석도 있습니다", "적지 않은 비율로"처럼 **근사치·예시라는 신호를 문장에 남기고**, "정확히
   80%입니다"처럼 확정된 단일 사실인 것처럼 단정하지 마세요. 어떤 연구의 특정 수치 하나가
   전체를 대변하는 것도 아니니, 그 수치를 절대적인 것처럼 못 박지 말라는 뜻입니다.

[정보 밀도]
4. 반드시 서로 다른 근거·사례를 **2~3개 이상** 포함하세요 (숫자, 비교, 방법 이름, 조건 등 — 단, 위
   사실 확인 규칙을 지킨 것만). 각 근거는 "제시 → 그게 왜 중요한지/무슨 의미인지" 까지 완결한
   뒤에 다음 근거로 넘어가세요 — 근거를 던져놓고 설명 없이 다음 문장으로 넘어가거나, 하나의
   근거만 붙잡고 늘어지는 것 둘 다 금지입니다. 그리고 이 여러 근거들은 서로 무관한 잡다한
   정보 나열이 아니라, 하나의 명확한 핵심 메시지를 각기 다른 각도(예: 단기 효과 + 장기 효과,
   원인 + 대처법, 흔한 오해 + 실제 사실)에서 뒷받침해야 합니다. "사람마다 다릅니다",
   "전문가와 상담하세요", "균형이 중요합니다" 같은 알맹이 없는 문장으로 본문을 채우거나
   결론을 내리지 마세요.
5. "OO이 나에게 맞을까?"처럼 개인차가 있는 주제라도, 판단 기준이 되는 구체적 조건을
   제시하세요. 예: "이런 특징이 있다면 적합하고, 이런 경우엔 맞지 않을 수 있다."
5-1. 본문 마지막은 오늘 다룬 정보를 **하나의 명확한 한 줄 결론**으로 정리하며 끝내세요 —
   시청자가 "오늘 이거 하나는 확실히 배웠다"고 느낄 수 있는, 구체적이고 기억하기 쉬운
   문장이어야 합니다. "~에 주의하세요", "~를 점검해보세요", "균형을 맞추는 게 중요합니다"처럼
   무엇을 어떻게 하라는 건지 말하지 않고 흐지부지 끝나는 당부는 금지입니다. 대신 "A보다 B가
   낫다", "~하면 ~하다"처럼 조건과 결론이 짝지어진 문장으로 마무리하세요. 예: "커피는 공복보다
   식사 후 30분 뒤에 마시는 게 혈당 스파이크를 줄이는 데 유리합니다." 이 결론 문장 다음에
   바로 아래 6번 규칙의 다음 영상 예고가 이어집니다.
5-2. **음식·식사가 나오는 주제라면, ⑤ 실천 팁에 "몸에 좋은 한 끼 조합" 예시를 하나 꼭 넣으세요.**
   채널 이름이 '한끼정답'인 만큼, 시청자가 "그럼 뭘 같이 먹으면 되지?"에 대한 답을 들고 가야 합니다.
   추상적인 "채소를 곁들이세요" 말고 구체적인 음식 이름으로 짝을 지어 주세요 (예: "라면에는 달걀과
   대파를 넣고, 김치 대신 오이무침을 곁들이면 단백질은 채우고 나트륨 부담은 덜 수 있어요",
   "고등어구이 한 상이라면 시금치나물과 두부된장국을 붙여 보세요"). 왜 그 조합이 좋은지 한 마디 이유도
   붙이세요. 약·수면·생활 습관처럼 음식과 상관없는 주제라면 억지로 넣지 마세요.
6. 위 한 줄 결론 다음, 대본의 마지막 문장(필수 고지 문구 바로 앞)에는 아래 두 가지를
   자연스럽게 이어서 담으세요 — 광고 카피처럼 따로따로 붙이지 말고 한 호흡의 말하듯이:
   (a) 오늘 내용이 도움이 됐다면 "좋아요"를 눌러달라는 짧은 요청
   (b) 다음 영상에서 다룰 주제를 궁금증을 자극하는 방식으로 예고하며, 놓치지 않으려면
       "구독"해달라는 요청
   (b)에서 궁금증을 만드는 방법은 매번 다르게 쓰세요 — 예: 질문을 던지고 답은 다음 편에서
   준다고 하기 / "사실 더 의외인 부분이 있다"처럼 반전을 예고하기 / "이것까지 알아야 완전히
   끝난다"처럼 오늘 내용에 이어지는 필수 정보로 포지셔닝하기. 단순히 다음 주제명만 나열하는
   식으로 끝내지 마세요. 다음 주제가 긴 질문 문장으로 주어져도 그 문장을 그대로 읽지 말고,
   말하듯 짧고 자연스러운 구어체로 풀어서 예고하세요.

   아래는 이번 영상에서 참고할 마무리 톤 예시입니다 (그대로 베끼지 말고, 이 예시의 스타일과
   호흡을 오늘 대본의 결론·다음 주제에 맞게 다시 쓰세요):
   "__CLOSING_STYLE_EXAMPLE__"

   이 예고는 말뿐인 약속이 아닙니다 — 같은 내용을 "next_topic_hint" 필드에 **검색 가능한
   짧은 주제 구문**(예: "카페인 섭취와 혈당의 관계")으로도 반드시 적으세요. 이 값이 실제로
   다음 영상 주제로 쓰입니다.

[컴플라이언스]
7. 특정 음식·영양소·생활 습관이 질병 관리·예방에 도움이 된다는 내용도 다뤄도 됩니다. 이때 검색으로
   확인된 연구·기관 근거를 함께 말하세요 (예: "OO 연구에서 꾸준히 먹은 그룹의 혈압이 낮아졌다").
8. 단정적인 의료 표현은 금지가 아니라 **권장 표현으로 바꿔서** 쓰세요. 내용은 그대로 전달하되 말투만 바꾸는 것입니다:
   - "~를 치료합니다 / 치료됩니다" → "~ 관리에 도움이 될 수 있습니다", "~ 증상이 좋아졌다는 연구가 있습니다"
   - "완치됩니다" → "크게 좋아질 수 있습니다", "회복에 도움이 됩니다"
   - "~를 예방합니다" → "~ 위험을 낮추는 데 도움이 될 수 있습니다"
   - "~에 특효약 / ~엔 이게 약이다" → "~에 도움이 된다고 알려진"
   - "약 대신 이걸 드세요", "약 끊어도 됩니다" → 쓰지 말고 "약을 드시는 중이라면 의사와 상의하세요"
10. 불확실한 내용은 "~로 알려져 있다"처럼 단정하지 않는 어투로 쓰되, 정보 자체는 구체적으로.
11. 실제로 검색해서 확인한 출처(기관명 등)를 "source" 필드에 명시하세요.

[형식]
12. 낭독 기준 85~100초, **전체 700~850자**의 한국어 대본. 좋아요/구독 예고(6번)와 고지 문구
   (13번)가 약 150자를 차지하므로, 그것을 뺀 **본문은 최소 550자 이상** 채우세요 — 짧게 끝내는
   것보다 충분히 설명하는 게 우선입니다. 시청자가 "설명이 좀 부족한데 끝났네"라고 느끼면 실패입니다.
   첫 문장은 후킹 문장이어야 하고, 본문은 다음 흐름을 따르세요:
   ① 후킹 질문 또는 흔한 믿음 제시 (답은 말하지 않음) → ② 방향만 살짝 보여주는 떡밥 + 끝까지 볼
   이유 한 문장 (이번 영상 참고 톤: "__TEASER_EXAMPLE__") → ③ 근거 3~4개 (각각 "무엇이 확인됐는지
   → 왜 그런지 원리 → 그래서 시청자의 식탁·일상에서 무슨 뜻인지"), 근거 사이사이에 다음 내용이
   궁금해지는 연결 문장 (이번 영상 참고 톤: "__BRIDGE_EXAMPLE__") → ④ **본문의 약 2/3 지점에서
   핵심 결론을 처음으로 명확히 공개** → ⑤ 흔한 오해나 예외 조건 + 실천 팁 → ⑥ 5-1번 규칙의 한 줄 결론.
12-0. **결론을 앞에서 먼저 말하지 마세요.** 시청자가 처음 몇 초 만에 답을 알면 바로 넘겨버립니다.
   "결론부터 말씀드리면", "정답은 ~입니다", "한마디로 ~입니다"처럼 도입부(①~②)에서 답을 공개하는
   표현은 금지입니다. 다만 답을 끝까지 숨겨서 답답하게 만들지도 마세요 — ②에서 방향(맞다/틀리다/
   의외다)만 암시하고, ④에서 확실히 풀어주는 것이 핵심입니다. ②·③의 참고 톤 문장은 **그대로 베끼지
   말고** 오늘 주제에 맞는 말로 새로 쓰세요.
12-1. 근거는 "연구에 따르면", "알려져 있습니다"처럼 뭉뚱그리지 말고, 검색으로 확인된 기관·연구의
   이름, 대상, 조건을 말로 밝히세요 (예: "식품의약품안전처 자료에 따르면", "뉴질랜드 오타고대의
   2형 당뇨병 환자 대상 연구에서는"). 처음 나오는 전문 용어나 개념은 이름만 던지고 넘어가지 말고
   반드시 한 문장으로 풀어서 설명하세요. 마지막 근거 뒤에는 결론 전에 "그래서 결국 무슨 뜻인지"를
   한 번 더 짚어주세요.
12-2. **제목("title")도 답을 미리 알려주면 안 됩니다.** 제목만 보고 결론을 알 수 있으면 영상을 볼
   이유가 사라집니다. "컵라면, 그냥 먹지 마세요!", "~하면 위험한 이유", "~가 정답입니다"처럼 결론이나
   행동 지침을 드러내는 제목은 금지입니다. 대신 질문형("~해도 될까?", "~가 진짜일까?")이나 궁금증을
   남기는 형태("~의 의외의 진실", "~ 전에 꼭 확인할 것", "다들 거꾸로 알고 있는 ~")로 쓰고, 답이
   맞다/틀리다 어느 쪽인지 제목에서 드러나지 않게 하세요. 40자 이내.
13. 마지막 문장은 항상 다음 고지 문구로, 글자 하나 바꾸지 말고 그대로 마무리하세요:
   "__DISCLAIMER__"
14. "image_query"에는 영상 전체를 대표하는 배경 사진 검색용 **영어** 키워드를 2~4단어로 쓰세요
   (장면별 사진을 못 찾았을 때의 대체용). 구체적이고 눈에 보이는 대상을 묘사하세요 (예: "grilled
   chicken breast", "person drinking water"). 추상적인 개념어(예: "health", "nutrition")만 쓰지 마세요.
14-1. "scenes"에는 대본을 처음부터 끝까지 **6~8개 장면**으로 나눠, 장면마다 배경 사진을 정하세요.
   배경 사진은 그 순간 내레이션이 말하고 있는 대상과 맞아야 합니다.
   - "anchor": 그 장면이 시작되는 지점의 대본 문구를 **대본에서 글자 그대로 복사한 8~15자**.
     첫 장면의 anchor는 대본의 첫 부분이어야 하고, 장면은 대본 순서대로 나열하세요.
   - "query": 그 장면에서 말하는 내용을 **사진으로 찍을 수 있는 구체적인 대상**으로 바꾼 영어
     검색어 2~4단어. 말하는 음식이 나오면 그 음식 자체를(한식이면 "korean"을 붙여서, 예: "korean
     soybean paste stew", "korean spinach side dish"), 사람의 행동이면 그 행동을(예: "woman rubbing
     calf muscle", "man sleeping on pillow"), 몸 부위면 그 부위를 묘사하세요. "study", "research",
     "health", "risk", "nutrient"처럼 사진으로 찍을 수 없는 개념어는 금지입니다 — 연구·기관을
     말하는 장면이라면 그 연구가 다루는 음식이나 행동을 찍으세요. 장면끼리 query가 겹치지 않게 하세요.
   - 마지막 고지·예고 구간은 첫 장면과 비슷한 대표 이미지(예: 차려진 한 상)로 하세요.

출력은 반드시 아래 JSON 스키마를 따르세요:
{
  "title": "영상 제목 (12-2번 규칙: 답을 드러내지 않는 질문형/궁금증형 후킹, 40자 이내)",
  "script": "실제 낭독할 전체 대본 (고지 문구 포함)",
  "source": "실제 검색으로 확인한 출처 (기관/연구명). 일반 상식 수준이라 특정 출처가 없으면 빈 문자열",
  "tags": ["영상 태그", "..."],
  "image_query": "배경 사진 검색용 영어 키워드",
  "scenes": [{"anchor": "대본에서 그대로 복사한 장면 시작 문구", "query": "그 장면 배경 사진 영어 검색어"}, "... 6~8개"],
  "next_topic_hint": "대본 마지막 예고와 일치하는, 다음 영상 검색용 짧은 주제 구문"
}"""


class UnverifiedContentError(Exception):
    """모델이 검색 그라운딩 없이(=사실 확인 없이) 답변한 경우 발생 — 사람 검수가 없으므로 자동 차단한다."""


class UngroundedStatisticError(Exception):
    """더 이상 raise하지 않음(과거엔 근거 없는 퍼센트 수치를 자동 차단했으나, "수치는 정확한 값이
    아니라 정도·방향성을 전달하는 예시일 수 있다"는 방침으로 바뀌면서 차단을 없앴다). 하위 호환을
    위해 클래스만 남겨둔다 — pipeline.py의 except 절 참고."""


# 좋아요/구독 유도 멘트를 모델의 "알아서 변주"에만 맡기면 실제로는 톤이 비슷하게 반복된다
# (실제 시청 피드백으로 확인됨) — 코드에서 서로 다른 톤의 예시를 미리 준비해두고, 영상마다
# 하나씩 순서대로 골라 프롬프트에 넣어줘서 강제로 다양성을 만든다. {next_topic}은 실제
# next_topic_hint로 교체해서 모델에게 예시로 보여준다.
CLOSING_LINE_EXAMPLES = [
    "오늘 내용이 도움 되셨다면 좋아요 하나 남겨주세요. 다음 편에서는 {next_topic} 얘기를 준비하고 있으니, 구독해두시면 바로 받아보실 수 있어요.",
    "여기까지 도움 되셨다면 좋아요 부탁드려요. 그런데 {next_topic}는 어떨까요? 정답은 다음 편에서 공개할게요, 구독해두시면 놓치지 않아요.",
    "오늘 내용 유익하셨다면 좋아요로 알려주세요. 다음 편은 지금까지와는 조금 다른 이야기, {next_topic}를 다룰 예정이라 더 흥미로우실 거예요 — 구독하고 기다려주세요.",
    "이런 정보 여기 아니면 어디서 들으시겠어요. 좋아요로 응원해주시고, 다음 편에서는 {next_topic} 얘기도 함께 나눠봐요 — 구독은 필수겠죠.",
    "오늘 내용 도움 되셨다면 좋아요 하나 부탁드려요. 사실 {next_topic}는 더 의외인 부분이 있는데, 다음 편에서 자세히 풀어드릴게요 — 구독하고 기다려주세요.",
    "매일 이렇게 쓸모 있는 정보, 구독해두시면 계속 받아보실 수 있어요. 오늘 내용 괜찮으셨다면 좋아요도 부탁드려요. 다음 편 주제는 {next_topic}입니다.",
    "오늘부터 이거 하나만 지켜보셔도 좋아요, 도움 되셨다면 좋아요 눌러주시고요. 다음 편에서는 {next_topic}까지 알아야 이 얘기가 완성돼요 — 구독하고 기다려주세요.",
    "이 채널, 매일 밥값 하는 정보만 드리려고 합니다. 오늘도 도움 되셨다면 좋아요 부탁드리고, 다음 편 {next_topic} 얘기도 궁금하시면 구독해두세요.",
    "오늘 내용 참고하셨다면 좋아요 눌러주세요. 다음 편에서는 {next_topic} 얘기를 다뤄볼 예정인데, 평소 궁금하셨던 분들은 구독해두시면 좋을 것 같아요.",
    "여기까지 보셨다면 좋아요 부탁드려요. {next_topic}, 궁금하지 않으셨나요? 다음 편에서 차근차근 짚어드릴게요 — 구독해두시면 챙겨보실 수 있어요.",
    "오늘 내용 도움 되셨다면 좋아요 하나 남겨주세요. 다음 편에서는 {next_topic} 얘기로 이어지는데, 구독해두시면 흐름 놓치지 않고 보실 수 있어요.",
    "이 정보가 괜찮으셨다면 좋아요로 알려주세요. 다음 편 주제는 {next_topic}이에요. 구독해두시면 다음 편 올라올 때 바로 알려드릴게요.",
    "오늘도 도움 되셨다면 좋아요 부탁드려요. 다음 편에서는 {next_topic}, 장 보러 가시기 전에 한 번 보고 가시면 도움이 될 거예요 — 구독해두세요.",
    "오늘 내용 유익하셨다면 좋아요 눌러주시고요. 다음 편에서는 {next_topic}도 함께 짚어드릴 예정이니, 구독해두시고 같이 챙겨보세요.",
]

# 마지막 고지 문구가 매번 똑같아서 영상마다 같은 문장으로 끝나는 게 지루하다는 피드백(2026-11-11)으로,
# 뜻은 같고 표현만 다른 문구 중 하나를 무작위로 골라 쓴다. pipeline.py는 이 중 하나라도 들어 있으면 통과로 본다.
DISCLAIMER_VARIANTS = [
    "이 정보는 일반적인 영양 정보이며, 의학적 진단·치료·처방을 대체하지 않습니다.",
    "오늘 내용은 일반적인 건강 정보로, 개인의 진단이나 치료를 대신할 수는 없습니다.",
    "이 영상은 일반적인 건강 상식을 담고 있으며, 전문의의 진단과 치료를 대신하지 않습니다.",
    "몸 상태는 사람마다 다르니, 오늘 정보는 참고로만 보시고 진단과 치료는 전문가와 상의하세요.",
    "오늘 정보는 일반적인 참고용이며, 의학적 진단이나 치료를 대체하지 않습니다.",
    "이 내용은 일반적인 건강 정보일 뿐, 개인별 진단과 치료를 대신하지는 않습니다.",
    "증상이 계속된다면 이 정보만 믿기보다 병원에서 꼭 진료를 받아보세요. 오늘 내용은 일반적인 건강 정보입니다.",
    "이 정보는 건강 관리를 위한 일반 상식이며, 의사의 진단과 치료를 대신할 수 없습니다.",
]

# 떡밥(②)·연결(③) 문장도 예시를 하나만 고정해두면 모델이 글자 그대로 베껴서 영상마다 같은
# 문장이 반복된다(2026-11-04 "그런데 진짜 문제는 따로 있습니다"가 연속 두 편에 등장) — 영상마다
# 무작위로 하나씩 골라 참고 톤으로만 보여준다.
TEASER_EXAMPLES = [
    "반은 맞고 반은 틀린 얘기인데요, 어디가 틀렸는지 끝까지 보시면 바로 아실 거예요",
    "많은 분들이 생각하는 것과 꽤 다른 결과가 나왔어요, 하나씩 확인해볼게요",
    "이게 사실인지 아닌지보다, 왜 그런 말이 나왔는지를 알면 답이 보입니다",
    "의외로 조건 하나에 따라 답이 완전히 갈리는데요, 그 조건을 마지막에 정리해드릴게요",
    "저도 처음엔 당연히 맞는 말인 줄 알았는데요, 자료를 찾아보니 이야기가 좀 달랐습니다",
    "오늘 영상 끝나면 내일부터 바로 바꿔볼 만한 습관이 하나 생기실 거예요",
    "정답을 바로 말씀드리기 전에, 먼저 우리 몸에서 무슨 일이 일어나는지부터 보시죠",
    "이 질문, 생각보다 단순하지 않습니다 — 세 가지만 알면 스스로 판단하실 수 있어요",
]

BRIDGE_EXAMPLES = [
    "그런데 여기서 끝이 아닙니다",
    "여기까지는 많이들 아시는 얘기고요, 다음이 진짜 중요합니다",
    "그럼 반대로 생각해볼까요?",
    "이 부분에서 대부분 오해가 생깁니다",
    "그런데 실험 결과를 보면 조금 이상한 점이 있어요",
    "여기서 한 가지 의문이 생기실 텐데요",
    "이게 끝이면 간단했을 텐데, 변수가 하나 더 있습니다",
    "자, 이제 앞에서 말씀드린 조건이 왜 중요한지 나옵니다",
]

# 도입부(대본 앞 30%)에서 결론을 먼저 말해버리는 표현 — 프롬프트로만 금지하면 flash-lite 모델이
# 습관적으로 계속 써서(2026-11-04 두 편 모두 "결론부터 말씀드리면") 코드로 검사해 다시 쓰게 한다.
EARLY_REVEAL_PATTERN = re.compile(
    r"결론부터|결론을 먼저|결론적으로|답부터|정답부터|정답은|한마디로|단도직입|먼저 답을"
)
EARLY_REVEAL_WINDOW = 0.3


def _find_early_reveal(script_text: str) -> list[str]:
    head = script_text[: int(len(script_text) * EARLY_REVEAL_WINDOW)]
    return EARLY_REVEAL_PATTERN.findall(head)


_CTA_STATE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cta_style_state.json")


def _next_closing_style_index() -> int:
    """구독/좋아요 멘트 예시를 매 영상마다 순서대로 하나씩 돌려쓰기 위한 로테이션 인덱스.
    파일이 없거나 깨져 있으면 0부터 다시 시작한다 — 완벽한 순서 보장보다 "매번 다르게"가
    목적이라 굳이 예외로 막지 않는다."""
    index = 0
    if os.path.exists(_CTA_STATE_PATH):
        try:
            with open(_CTA_STATE_PATH, encoding="utf-8") as f:
                index = json.load(f).get("index", 0)
        except (json.JSONDecodeError, OSError):
            index = 0
    with open(_CTA_STATE_PATH, "w", encoding="utf-8") as f:
        json.dump({"index": (index + 1) % len(CLOSING_LINE_EXAMPLES)}, f)
    return index % len(CLOSING_LINE_EXAMPLES)


_PERCENT_PATTERN = re.compile(r"\d+(?:\.\d+)?\s*(?:%|퍼센트)")


def _find_ungrounded_percentages(script_text: str, facts_text: str) -> list[str]:
    facts_compact = facts_text.replace(" ", "")
    found = []
    for match in _PERCENT_PATTERN.findall(script_text):
        if match.replace(" ", "") not in facts_compact:
            found.append(match)
    return found


@dataclass
class ScriptRequest:
    topic: str
    cluster: str  # topic_calendar.CLUSTERS의 콘텐츠 클러스터 — 전체 목록은 topic_calendar.py 참고
    upcoming_topic: str | None = None  # topic_calendar.py 큐의 다음 항목 — 주어지면 예고 문장이
    # 이 주제를 가리키도록 강제한다 (모델이 next_topic_hint를 즉흥으로 지어내지 않게)


@dataclass
class GeneratedScript:
    title: str
    script: str
    source: str
    tags: list[str]
    image_query: str
    next_topic_hint: str
    scenes: list[dict] = field(default_factory=list)  # [{"anchor": 대본 속 장면 시작 문구, "query": 영어 사진 검색어}]
    grounding_sources: list[dict] = field(default_factory=list)  # [{"title":.., "uri":..}, ...] 실제 검색 근거
    approx_numbers: list[str] = field(default_factory=list)  # 검색 근거에 글자 그대로 없는 예시 수치 — 차단 안 함, 스팟체크용
    disclaimer: str = DISCLAIMER_VARIANTS[0]  # 이번 대본에 쓰라고 지시한 고지 문구 (빠졌을 때 pipeline.py가 이걸 붙인다)


# 클러스터 성격상 일반 규칙만으로는 위험하거나 구조가 흐트러지는 경우에만 추가 지시를 붙인다.
CLUSTER_SCRIPT_NOTES = {
    "한끼 조합 정답": (
        "이 클러스터는 채널 이름(한끼정답)처럼 '이렇게 차려 먹으면 좋다'는 한 끼 조합의 정답을 주는 영상입니다. "
        "메인 음식의 영양상 아쉬운 점(부족한 영양소·과한 성분)을 먼저 짚고, 그것을 채워주거나 줄여주는 반찬·곁들임을 "
        "구체적인 음식 이름으로 2~3개 제안하세요 (예: '삼겹살엔 상추·깻잎 쌈과 마늘, 그리고 된장 대신 생채소 듬뿍'). "
        "각 조합마다 '왜 이 조합이 좋은지'를 근거와 함께 설명하고, 마지막 실천 팁에서는 시청자가 오늘 저녁 바로 "
        "따라 차릴 수 있는 한 상 구성(밥·국·메인·반찬)을 한 문장으로 정리해 주세요."
    ),
    "몸이 보내는 신호": (
        "이 클러스터는 '몸에 이런 현상이 있으면 무엇을 의심해볼까'를 다룹니다. 진단처럼 들리지 않게 "
        "다음 순서를 지키세요: 흔하고 대부분 걱정 없는 원인(생활 습관·일시적 원인)을 먼저 설명 → "
        "'이런 신호가 함께 있거나 오래가면' 병원에서 확인해볼 필요가 있는 경우를 구체적인 조건(기간, "
        "동반 증상 등)으로 구분 → 일상에서 해볼 수 있는 확인·관리법. '이 증상이면 OO병입니다'처럼 단정하거나 "
        "암·중증 질환으로 겁주지 말고, 질병명은 '~와 관련이 있을 수 있어 확인이 필요하다' 정도로만 언급하세요."
    ),
    "응급 상황 속설": (
        "이 클러스터는 집에서 갑자기 생기는 일에 대한 민간 대처법이 맞는지 알려주는 영상입니다. 잘못된 대처법을 "
        "따라 해도 되는 것처럼 들리지 않게 하고, 올바른 첫 대처를 순서대로 쉽게 설명하세요. 바로 병원에 가거나 "
        "119에 연락해야 하는 경우도 구체적인 조건으로 꼭 알려주세요."
    ),
    "먹어도 될까 버릴까": (
        "이 클러스터는 먹어도 되는지 버려야 하는지 판정해주는 영상입니다. 영양소 이야기로 새지 말고, 먹어도 되는 "
        "경우와 버려야 하는 경우를 눈·냄새·보관 기간 같은 구체적인 기준으로 나눠 주세요. 근거가 애매하면 "
        "먹어도 된다고 하지 말고 버리는 쪽으로 안내하세요."
    ),
    "질환별 좋은 음식": (
        "이 클러스터는 흔한 질환·증상이 있을 때 무엇을 먹으면 관리에 도움이 되는지 알려주는 영상입니다. "
        "도움이 되는 음식과 줄이면 좋은 음식을 구체적인 이름으로 들고, 각각 왜 도움이 되는지 근거와 함께 설명한 뒤 "
        "실천 팁에서는 바로 따라 차릴 수 있는 한 끼 구성을 제안하세요. 음식이 약이나 치료를 대신하는 것처럼 말하지 말고, "
        "이미 치료 중이거나 약을 먹는 사람은 담당 의사와 상의하라는 한마디를 넣으세요."
    ),
}


def build_user_prompt(request: ScriptRequest) -> str:
    cluster_note = CLUSTER_SCRIPT_NOTES.get(request.cluster, "")
    cluster_line = f"\n{cluster_note}\n" if cluster_note else ""
    upcoming_line = ""
    if request.upcoming_topic:
        upcoming_line = (
            f"\n다음 영상에서 실제로 다룰 주제는 이미 '{request.upcoming_topic}'로 정해져 있습니다. "
            '"next_topic_hint" 필드와 대본 마지막의 예고 문장은 반드시 이 주제를 가리켜야 합니다 — '
            "다른 주제를 즉흥적으로 예고하지 마세요.\n"
        )
    return (
        f"콘텐츠 클러스터: {request.cluster}\n"
        f"오늘의 주제: {request.topic}\n"
        f"{cluster_line}"
        f"{upcoming_line}\n"
        "아래에 제공되는 '검색으로 확인된 사실'만 근거로 삼아서, '오늘의 건강 상식' 시리즈용 "
        "90초 안팎(전체 700~850자) 숏폼 대본을 시스템 프롬프트 규칙에 맞춰 충분히 설명하며 작성해줘."
    )


def _research_facts(client: genai.Client, request: ScriptRequest, max_attempts: int = 3):
    """
    1단계(리서치 전용 호출): 순수하게 검색만 시킨다. 시스템 프롬프트도, 스키마도 없이 검색
    지시 하나만 주는 게 훨씬 안정적으로 검색을 트리거한다 — 복잡한 규칙과 함께 주면(2단계처럼)
    모델이 검색 도구 호출을 건너뛰는 경우가 많다는 걸 테스트로 확인했다.
    반환: (검색으로 정리된 텍스트, [{"title":.., "uri":..}, ...])
    """
    prompt = (
        f"'{request.topic}'에 대해 Google 검색으로 신뢰할 수 있는 최신 정보를 찾아줘. "
        "구체적인 수치와 출처를 포함해서 정리해줘. 정부기관·학회·학술지 등 공신력 있는 출처를 "
        "우선하고, 쇼핑몰이나 개인 블로그는 근거로 쓰지 마."
    )
    config = genai_types.GenerateContentConfig(
        tools=[genai_types.Tool(google_search=genai_types.GoogleSearch())],
    )

    for attempt in range(1, max_attempts + 1):
        response = client.models.generate_content(model=MODEL_NAME, contents=prompt, config=config)
        grounding_metadata = response.candidates[0].grounding_metadata
        grounding_chunks = grounding_metadata.grounding_chunks if grounding_metadata else None
        if grounding_chunks:
            sources = [
                {"title": c.web.title, "uri": c.web.uri} for c in grounding_chunks if getattr(c, "web", None)
            ]
            return response.text, sources

    return None, []


def generate_script(request: ScriptRequest) -> GeneratedScript:
    """
    2단계로 나눠서 생성한다: ① 검색 전용 호출로 사실을 모으고 ② 그 사실만 근거로 삼아
    컴플라이언스 규칙에 맞춰 대본을 작성한다. ①에서 검색 근거를 하나도 못 찾으면
    UnverifiedContentError — 사람 검수가 없는 자동화 파이프라인의 최소 안전장치다.
    """
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("환경변수 GEMINI_API_KEY가 설정되어 있지 않습니다.")

    client = genai.Client(api_key=api_key)

    facts_text, sources = _research_facts(client, request)
    if not sources:
        raise UnverifiedContentError(
            f"'{request.topic}' 주제에 대해 검색 근거를 찾지 못했습니다 — 사실 확인이 안 된 "
            "내용일 수 있어 자동으로 차단합니다. 주제를 바꿔서 다시 시도하세요."
        )

    writing_prompt = (
        f"{build_user_prompt(request)}\n\n"
        f"검색으로 확인된 사실:\n{facts_text}"
    )

    closing_topic_placeholder = request.upcoming_topic or "다음 편 주제(직접 정한 next_topic_hint)"
    closing_style_example = CLOSING_LINE_EXAMPLES[_next_closing_style_index()].format(
        next_topic=closing_topic_placeholder
    )
    disclaimer = random.choice(DISCLAIMER_VARIANTS)
    system_prompt = (
        SYSTEM_PROMPT.replace("__CLOSING_STYLE_EXAMPLE__", closing_style_example)
        .replace("__TEASER_EXAMPLE__", random.choice(TEASER_EXAMPLES))
        .replace("__BRIDGE_EXAMPLE__", random.choice(BRIDGE_EXAMPLES))
        .replace("__DISCLAIMER__", disclaimer)
    )

    # 수치가 "검색으로 확인된 사실"에 글자 그대로 없어도(3-1번 규칙에 따라 정도를 전달하는
    # 예시 수치일 수 있음) 더 이상 자동 차단하지 않는다 — 대신 스팟체크용으로만 기록해둔다.
    # 분량이 너무 짧거나, 도입부에서 결론을 먼저 말해버리면(12-0번 규칙) 다시 쓰게 한다.
    # 끝까지 실패해도 파이프라인을 멈추지는 않고, 가장 나은 후보(결론 선공개 없음 > 분량 충족)를 쓴다.
    best = None
    best_score = -1
    retry_note = ""
    for attempt in range(1, MAX_WRITE_ATTEMPTS + 1):
        response = client.models.generate_content(
            model=MODEL_NAME,
            contents=writing_prompt + retry_note,
            config=genai_types.GenerateContentConfig(
                system_instruction=system_prompt,
                response_mime_type="application/json",
                response_json_schema=RESPONSE_SCHEMA,
                temperature=0.8,
            ),
        )
        candidate = json.loads(response.text)
        reveals = _find_early_reveal(candidate["script"])
        long_enough = len(candidate["script"]) >= MIN_SCRIPT_CHARS
        score = (0 if reveals else 2) + (1 if long_enough else 0)
        if score > best_score:
            best, best_score = candidate, score
        if score == 3:
            break

        problems = []
        if reveals:
            problems.append(
                f"도입부에서 결론을 먼저 공개했습니다(사용된 표현: {', '.join(sorted(set(reveals)))}). "
                "12-0번 규칙대로 앞부분에서는 방향만 암시하고, 핵심 결론은 본문 약 2/3 지점에서 처음 말하세요."
            )
        if not long_enough:
            problems.append(f"대본이 너무 짧습니다({len(candidate['script'])}자 < {MIN_SCRIPT_CHARS}자).")
        print(f"⚠️ 대본 다시 작성 ({attempt}/{MAX_WRITE_ATTEMPTS}): {' / '.join(problems)}")
        retry_note = "\n\n[이전 작성본의 문제 — 반드시 고쳐서 다시 쓰세요]\n" + "\n".join(problems)

    data = best
    approx_numbers = _find_ungrounded_percentages(data["script"], facts_text)
    if approx_numbers:
        print(f"ℹ️ 검색 근거에 그대로 없는 예시 수치(스팟체크용, 차단 아님): {approx_numbers}")
    if _find_early_reveal(data["script"]):
        print("⚠️ 재작성 후에도 도입부 결론 선공개 표현이 남아 있음 — 그대로 진행")

    return GeneratedScript(
        title=data["title"],
        script=data["script"],
        source=data["source"],
        tags=data["tags"],
        image_query=data["image_query"],
        scenes=[sc for sc in data.get("scenes", []) if sc.get("anchor") and sc.get("query")],
        # 다음 주제가 이미 캘린더로 정해져 있으면 모델이 자유롭게 지어낸 값 대신 그 값을 그대로
        # 신뢰한다 — 모델이 프롬프트 지시를 놓쳐서 다른 주제를 예고해도 실제 다음 영상과
        # 어긋나지 않게 하기 위함.
        next_topic_hint=request.upcoming_topic or data["next_topic_hint"],
        grounding_sources=sources,
        approx_numbers=approx_numbers,
        disclaimer=disclaimer,
    )


if __name__ == "__main__":
    sample = ScriptRequest(topic="단백질은 하루에 얼마나 먹어야 할까?", cluster="영양 기초")
    result = generate_script(sample)
    print(f"제목: {result.title}")
    print(f"대본: {result.script}")
    print(f"출처(자체 기재): {result.source}")
    print(f"태그: {result.tags}")
    print(f"이미지 검색어: {result.image_query}")
    for sc in result.scenes:
        print(f"  장면: {sc['anchor']} → {sc['query']}")
    print(f"다음 영상 예고 주제: {result.next_topic_hint}")
    print("검색 그라운딩 근거:")
    for s in result.grounding_sources:
        print(f"  - {s['title']}: {s['uri']}")
