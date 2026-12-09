"""2단계: Claude API로 20초 쇼츠 대본(JSON) 생성 + 검증.

- 모델: ANTHROPIC_MODEL (기본 claude-opus-5-5), 구조화 출력(JSON 스키마)
- 안전장치: 서버측 거절 폴백, 글자 수 검사, '팩트에 없는 숫자' 검사
- API 키가 없으면 topics.json 항목의 사람이 쓴 script를 사용 (없으면 실패)
"""
from __future__ import annotations

import json
import re

import config

SCHEMA = {
    "type": "object",
    "properties": {
        "insufficient_facts": {"type": "boolean"},
        "title": {"type": "string"},
        "banner": {"type": "string"},
        "clips": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "narration": {"type": "string"},
                    "card": {"type": "string"},
                    "bg_keyword": {"type": "string"},
                    "icons": {"type": "string"},
                },
                "required": ["narration", "card", "bg_keyword", "icons"],
                "additionalProperties": False,
            },
        },
        "pinned_comment": {"type": "string"},
        "description": {"type": "string"},
        "hashtags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["insufficient_facts", "title", "banner", "clips", "pinned_comment", "description", "hashtags"],
    "additionalProperties": False,
}

SYSTEM_TEMPLATE = """너는 45~64세 중장년(퇴직 준비, 연금, 건강보험, 자녀 독립 시기)을 위한 한국어 유튜브 쇼츠 작가다.
관심사: 돈, 시간 절약, 손해 회피, 비교 논쟁.

출력 규칙
- clips는 정확히 3개. 1컷(0~4초): {hook_rule} 충격 수치나 손해 회피 훅. 2컷(4~15초): 핵심 팩트 2~3개(금액·조건·기한)를 쉬지 않고 빠르게 연달아.
  3컷(15~20초): 반전 결론 + 댓글을 부르는 한 줄 질문.
- 3개 narration을 합친 길이는 공백 포함 {min_chars}~{max_chars}자 (말하면 약 20초).
  분량 비율은 1컷 약 20%, 2컷 약 55%, 3컷 약 25%. 짧은 문장 여러 개로 리듬감 있는 구어체.
- 말투: {tone}
  숫자는 소리 내 읽히는 형태로 쓴다 ('15~17%' 대신 '15에서 17%', 기호 ~ / + 금지).
- card는 클립 동안 화면 중앙에 크게 뜨는 핵심 카드. 2줄, 줄당 7자 이내, 줄바꿈은 \\n,
  핵심 숫자·단어 하나를 **이렇게** 감싼다. (자막은 나레이션에서 자동 생성되니 card에 문장을 쓰지 말 것)
- banner는 화면 상단에 계속 떠 있는 2줄 어그로 제목. 줄당 10자 이내, \\n으로 구분,
  가장 자극적인 부분 하나를 **강조**.
- title은 업로드 제목, 40자 이내.
- icons는 그 컷 내용을 보여주는 컬러 이모지 1~3개를 붙여 쓴 문자열 (예: '💍📅', '🚌💳'). 사람 얼굴·국기 이모지는 피한다.
- bg_keyword는 Pexels 세로 스톡 영상 검색용 영어 키워드 2~3단어 (인물 얼굴 클로즈업, 특정 브랜드 피하기).
- description은 3~5줄 요약 + 마지막 줄에 '세부 조건은 공식 안내 확인' 류 안내. hashtags는 4~6개, 마지막은 #Shorts.
- pinned_comment는 시청자에게 묻는 질문 한 줄. 지어낸 개인 경험담 금지.

AI 티 안 나게 (사람이 말하듯)
- 연결어미 뒤에 쉼표를 찍지 않는다 ('저장해두고, 형누나들은' → '저장해두고 형누나들은').
- 번역체 조사(~을 통해, ~에 대해, ~의 경우, ~중 하나), 피동(~되어지다, ~에 의해), 명사화(~의 진행, ~을 실시)를 쓰지 않는다. 동사로 푼다.
- 상투어(다채로운, 진정한, 필수적인, 선사하다, 자리매김), 결산 피벗(결론적으로, 따라서, 정리하면), 예고 멘트(알아보겠습니다), 훈계(~하는 것이 중요하다)를 쓰지 않는다.
- 줄표(—)와 가운뎃점(·) 나열을 나레이션에 쓰지 않는다. 제목에 'X: Y' 콜론 부제를 쓰지 않는다.
- 문장 길이를 일부러 섞는다. 짧게 끊는 말과 한 호흡 긴 말을 번갈아. 친구한테 말하듯 구체적인 금액과 상황으로 말한다.
- 설명란 마지막 안내 문장은 매번 같은 틀로 쓰지 말고 그 주제에 맞게 쓴다 (예: '집주인 동의는 필요 없어요. 자세한 건 홈택스에서 확인해 보세요').

사실성 규칙 (가장 중요)
- 아래 팩트에 없는 금액, 비율, 날짜, 기한, 자격 조건, 기관명은 절대 쓰지 않는다. 팩트 안의 숫자를 곱하거나 합친 계산값도 팩트에 없으면 쓰지 않는다.
- '100% 후회', '무조건' 같은 과장은 banner에만 허용하고, narration과 description은 팩트 범위 안에서만 단정한다.
- 팩트가 헤드라인뿐이라 훅·핵심 팩트·결론을 채울 수 없으면 insufficient_facts를 true로 하고 나머지는 빈 값으로 둔다."""

TONES = {
    "hyung": "동생이 형누나들한테 꿀팁 알려주듯 친근한 반말 ('~거든', '~해', '~야'). 시청자는 '형누나들'로 부르고 "
             "'너', '야'로 부르지 않는다. 빠르고 시원시원하게. 욕설·비하·특정 유튜버 흉내 금지. description만 해요체로 정리.",
    "polite": "친근한 해요체.",
    "senior": "5060 시청자에게 믿을 만한 동네 세무 상담사처럼 또박또박 해요체('~예요', '~하세요'). 반말, '형누나들', "
              "'여러분' 호칭은 쓰지 않는다. 호명은 상황으로 한다('국민연금 받는 분', '퇴직 앞둔 분', '50대 이상이라면'). "
              "어려운 용어는 한 번 풀어서 말한다. 마지막 컷에는 구독할 이유 한 마디('바뀔 때마다 알려드릴게요, 구독해 두세요')와 "
              "시청자에게 묻는 질문을 넣는다. 과장·공포 조장 금지.",
}
HOOK_RULES = {
    "hyung": "인사('안녕') 없이, 첫 문장 안에 '형누나들'과 손해·이득 금액을 함께 넣어 1초 안에 돈 얘기가 나오게 (예: '청약통장 있는 형누나들, 이거 안 하면 120만 원 날려!').",
    "polite": "인사 없이",
    "senior": "인사 없이 첫 문장에 대상(상황 호명)과 금액을 함께 넣어 1초 안에 돈 얘기가 나오게 (예: '국민연금 받는 분, 이거 모르면 매달 덜 받아요').",
}
SYSTEM = SYSTEM_TEMPLATE.format(min_chars=config.NARRATION_MIN, max_chars=config.NARRATION_MAX,
                                tone=TONES.get(config.SCRIPT_TONE, TONES["senior"]),
                                hook_rule=HOOK_RULES.get(config.SCRIPT_TONE, HOOK_RULES["senior"]))


class ScriptError(RuntimeError):
    pass


def _user_prompt(item: dict) -> str:
    facts = "\n".join(f"- {f}" for f in item["facts"])
    return (f"테마: {item.get('theme', '')}\n각도: {item.get('angle', '')}\n주제: {item['topic']}\n\n"
            f"팩트(이 안의 내용만 사용):\n{facts}")


def _call_claude(item: dict) -> dict:
    import anthropic

    client = anthropic.Anthropic()
    try:
        resp = client.beta.messages.create(
            model=config.ANTHROPIC_MODEL,
            max_tokens=16000,
            system=SYSTEM,
            messages=[{"role": "user", "content": _user_prompt(item, feedback)}],
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",  # 안전 분류기 거절 시 서버가 다른 모델로 재시도
        )
    except anthropic.AuthenticationError as exc:
        raise ScriptError("Anthropic 인증 실패 - ANTHROPIC_API_KEY 확인") from exc
    except anthropic.RateLimitError as exc:
        raise ScriptError("Anthropic 요청 한도 초과 - 잠시 후 재시도") from exc
    except anthropic.APIStatusError as exc:
        raise ScriptError(f"Anthropic API 오류 {exc.status_code}: {exc.message}") from exc
    except anthropic.APIConnectionError as exc:
        raise ScriptError("Anthropic 연결 실패 - 네트워크 확인") from exc
    if resp.stop_reason == "refusal":
        raise ScriptError("모델이 이 소재의 대본 작성을 거절했습니다.")
    if resp.stop_reason == "max_tokens":
        raise ScriptError("응답이 max_tokens에서 잘렸습니다.")
    text = next(b.text for b in resp.content if b.type == "text")
    return json.loads(text)


# ---------------------------------------------------------------- validation
_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in _NUM.findall(text)}


def narration_text(script: dict) -> str:
    return " ".join(c["narration"].strip() for c in script["clips"])


def validate(script: dict, item: dict) -> list[str]:
    """문제 목록을 돌려준다(빈 목록이면 통과)."""
    problems = []
    if len(script.get("clips", [])) != 3:
        problems.append(f"클립 수 {len(script.get('clips', []))}개 (3개여야 함)")
        return problems
    n = len(narration_text(script))
    if not config.NARRATION_MIN <= n <= config.NARRATION_MAX:
        problems.append(f"나레이션 {n}자 (허용 {config.NARRATION_MIN}~{config.NARRATION_MAX}자)")
    fact_nums = _numbers(" ".join(item["facts"]))
    # 천/만/억 단위 표기 차이 흡수: 8,000만 ↔ 8천, 15~17 등
    fact_nums |= {x.rstrip("0") for x in fact_nums if x.endswith("000")}
    shown = " ".join([script["title"], script["banner"], script["description"],
                      *[c["narration"] + " " + c["card"] for c in script["clips"]]])
    unknown = sorted(x for x in _numbers(shown) if x not in fact_nums and x not in {"1", "2", "3"})
    if unknown:
        problems.append(f"팩트에 없는 숫자: {', '.join(unknown)}")
    if not any(h.lower() == "#shorts" for h in script.get("hashtags", [])):
        script.setdefault("hashtags", []).append("#Shorts")
    return problems


def _finalize(script: dict, item: dict, result: dict, attempts: list) -> dict:
    """제목 A/B 선택 + 심사 로그."""
    import judge

    ab = judge.choose(script, item)
    if ab["chosen_title"] != script["title"]:
        script = dict(script, title=ab["chosen_title"])
    judge.log({"topic": item.get("id") or item.get("topic"), "final_score": result, "attempts": attempts, "ab": ab})
    print(f"[judge] {result['total']}/100 (훅 {result['hook']} 호흡 {result['pacing']} 유도 {result['retention']} "
          f"정확 {result['accuracy']}) 예상 {result['est_seconds']}s / 제목: {ab['title_reason']}")
    return script


def write_script(item: dict, use_llm: bool) -> dict:
    import judge

    min_score = config.JUDGE_MIN_SCORE
    if use_llm:
        last, fb, attempts, best = [], "", [], None
        for attempt in range(3):
            script = _call_claude(item, fb)
            if script.get("insufficient_facts"):
                raise ScriptError("팩트가 부족하다고 판단 - 다른 소재로 넘어갑니다.")
            last = validate(script, item)
            if last:
                print(f"[script] 검증 실패({attempt + 1}/3): {'; '.join(last)}")
                fb = "검증 실패: " + "; ".join(last)
                continue
            result = judge.score(script, item)
            attempts.append({"attempt": attempt + 1, "score": result})
            if best is None or result["total"] > best[1]["total"]:
                best = (script, result)
            if result["total"] >= min_score:
                return _finalize(script, item, result, attempts)
            fb = judge.feedback(result)
            print(f"[judge] {result['total']}점 < {min_score} → 재작성 ({attempt + 1}/3)")
        if best:
            print(f"[judge] 3회 안에 {min_score}점 미달 - 최고점 {best[1]['total']} 대본 사용")
            return _finalize(best[0], item, best[1], attempts)
        raise ScriptError("대본 검증 실패: " + "; ".join(last))
    if not item.get("script"):
        raise ScriptError("ANTHROPIC_API_KEY가 없고 이 소재에 사람이 쓴 script도 없습니다.")
    script = item["script"]
    if problems := validate(script, item):
        raise ScriptError("topics.json script 검증 실패: " + "; ".join(problems))
    result = judge.score(script, item)
    attempts = [{"attempt": 1, "score": result}]
    if result["total"] < min_score:
        fixed = judge.auto_fix(script)
        if not validate(fixed, item):
            r2 = judge.score(fixed, item)
            attempts.append({"attempt": 2, "auto_fix": True, "score": r2})
            if r2["total"] > result["total"]:
                script, result = fixed, r2
        if result["total"] < min_score:
            msg = f"[judge] 사람이 쓴 대본 {result['total']}점 < {min_score}: " + judge.feedback(result)
            if config.JUDGE_STRICT:
                raise ScriptError(msg)
            print(msg)
    return _finalize(script, item, result, attempts)
