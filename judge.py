"""대본 심사관: 4개 기준 100점 채점 + 제목/훅 A/B 후보 3개 + 선택 근거 로그.

기준 (각 25점)
  1. hook      초반 2초 훅 강도: 첫 2초에 돈 숫자, 시청자 호명, 손해/이득 단어, 인사말 없음
  2. pacing    분량·호흡: 글자 수 범위, 예상 발화 시간, 자막용 짧은 문장, 컷 비율
  3. retention 반복시청·구독 유도: 마지막 질문, 댓글/저장/구독/다음 편 CTA, 열린 고리, 고정댓글
  4. accuracy  정확성·과장 배제: 팩트에 없는 숫자 0개, 나레이션 과장어 없음, 공식 확인 안내

규칙 기반이라 API 키 없이 동작한다. 키가 있으면 scriptwriter가 이 피드백으로 재작성한다.
"""
from __future__ import annotations

import datetime as dt
import json
import re

import config

# TTS_RATE(edge-tts InJoon) 실측 초당 글자 수. 사이 값은 선형 보간.
_RATE_CPS = [(25, 8.16), (60, 10.45), (85, 12.08), (100, 13.06)]
_MONEY = re.compile(r"\d[\d,.]*\s*(?:만|천|억)?\s*(?:\d[\d,]*\s*)?(?:천\s*)?(?:원|%|퍼센트)|\d{2}\s*세(?!금)")  # 연금 주제는 수령 나이가 핵심 숫자
_AUDIENCE = re.compile(r"\d+년대?생|형누나들|직장인|자취생|신혼|사회초년생|맞벌이|50대|60대|5060|중장년|은퇴|퇴직|노후|부모님|"
                       r"\S+(?:는|하는|있는|쓰는|사는|받는|앞둔|내는|다니는|드신|이라면) (?:사람|분)|\S+이라면")
_LOSS_GAIN = re.compile(r"손해|날려|날아|놓치|모르면|아끼|아껴|돌려받|환급|공짜|무료|더 받|덜 내|새는|버리는|떼간|빠져")
_GREETING = re.compile(r"안녕|여러분|반가워|오늘은 .{0,10}(?:알려|소개)")
_HYPE = re.compile(r"무조건|100% |절대|역대급|미쳤|충격|대박|레전드")
_CTA = re.compile(r"댓글|저장|구독|다음 편|다음편|공유|알려줘")
_LOOP = re.compile(r"이거|딱|이 방법|\d가지|하나만|진짜")
# AI 티 (korean-humanizer 스킬의 패턴 카탈로그 중 쇼츠 대본에 해당하는 것만, 2026-12-09)
# (정규식, 감점, 이름) — 나레이션 기준. 감점 합계는 최대 20.
_CONNECTIVE_COMMA = re.compile(r"(?<=[가-힣])(고|며|지만|면서|어서|아서|해서|는데|니까|으면|하면|려면),(?=\s)")
_AI_TELLS = [
    (_CONNECTIVE_COMMA, 2, "C-11 연결어미 뒤 쉼표"),
    (re.compile(r"[—–]"), 3, "J-2 줄표"),
    (re.compile(r"·"), 1, "J-2 가운뎃점 나열(TTS가 끊어 읽음)"),
    (re.compile(r"을 통해|를 통해|에 대해|에 대한|에 있어서|의 경우|중 하나|라는 사실"), 2, "A-1 번역체 조사"),
    (re.compile(r"되어지|보여지|여겨지|에 의해"), 2, "A-8 피동"),
    (re.compile(r"다채로운|진정한|궁극적|필수적|혁신적|획기적|압도적|선사|자리매김|담아내|녹여내"), 3, "D-4 AI 상투어"),
    (re.compile(r"결론적으로|요약하면|정리하면|따라서|그러므로|이를 통해"), 2, "D-1 결산 피벗"),
    (re.compile(r"것이 중요|필요가 있|명심|살펴보|알아보겠|알아볼게"), 2, "I-4 설교·예고 멘트"),
    (re.compile(r"인 것이다|한 것이다|는 것이다"), 2, "I-1 ~인 것이다"),
    (re.compile(r"물론이|도움이 되|궁금한 점|좋은 질문"), 3, "챗봇 말투"),
    (re.compile(r"또한|아울러|더불어|나아가|게다가"), 1, "H-1 문두 접속사"),
]


def ai_tells(script: dict) -> tuple[int, list[str]]:
    """나레이션의 AI 티 감점과 메모. 제목의 'X: Y' 콜론 부제도 본다."""
    text = " ".join(c["narration"] for c in script["clips"])
    pen, notes = 0, []
    for rx, w, name in _AI_TELLS:
        hits = rx.findall(text)
        if hits:
            pen += w * len(hits)
            ex = [h if isinstance(h, str) else h[0] for h in hits][:3]
            notes.append(f"{name} {len(hits)}회 ({', '.join(ex)})")
    if re.search(r"\S: \S", script.get("title", "")):
        pen += 2
        notes.append("C-10 제목 콜론 부제 'X: Y'")
    return min(20, pen), notes


_OFFICIAL = re.compile(r"공식|국세청|홈택스|정부24|금융감독원|금융위|고용노동부|복지로|서민금융|국토교통부|안내를 확인|확인하세요|확인해 보세요|확인해보세요")


def chars_per_sec(rate: str | None = None) -> float:
    m = re.match(r"([+-]?\d+)%", (rate or config.TTS_RATE).strip())
    r = int(m.group(1)) if m else 0
    pts = _RATE_CPS
    if r <= pts[0][0]:
        return pts[0][1] * (1 + (r - pts[0][0]) / 100 * 0.8)
    for (r0, c0), (r1, c1) in zip(pts, pts[1:]):
        if r <= r1:
            return c0 + (c1 - c0) * (r - r0) / (r1 - r0)
    return pts[-1][1] + (r - pts[-1][0]) * (pts[-1][1] - pts[-2][1]) / (pts[-1][0] - pts[-2][0])


def estimate_seconds(script: dict) -> float:
    import scriptwriter

    return len(scriptwriter.narration_text(script)) / chars_per_sec() + config.CLIP_PAD * len(script["clips"])


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


# ------------------------------------------------------------------ 채점
def score(script: dict, item: dict) -> dict:
    import scriptwriter

    clips = script["clips"]
    full = scriptwriter.narration_text(script)
    head = full[: int(chars_per_sec() * 2) + 4]  # 첫 2초에 들리는 범위
    notes: dict[str, list[str]] = {"hook": [], "pacing": [], "retention": [], "accuracy": []}

    # 1) hook
    h = 0
    if _MONEY.search(head):
        h += 9
    else:
        notes["hook"].append("첫 2초 안에 금액·비율 숫자가 없음")
    if _AUDIENCE.search(head):
        h += 5
    else:
        notes["hook"].append("첫 2초에 시청자 호명(형누나들/직장인 등)이 없음")
    if _LOSS_GAIN.search(clips[0]["narration"]):
        h += 6
    else:
        notes["hook"].append("1컷에 손해/이득 단어(손해·날려·돌려받 등)가 없음")
    if _GREETING.search(head):
        h -= 8
        notes["hook"].append("인사말로 시작함")
    else:
        h += 3
    first = _sentences(clips[0]["narration"])[:1] or [""]
    if len(first[0]) <= 45:
        h += 2
    else:
        notes["hook"].append(f"첫 문장이 {len(first[0])}자로 김")
    h = max(0, min(25, h))

    # 2) pacing
    p = 0
    n = len(full)
    if config.NARRATION_MIN <= n <= config.NARRATION_MAX:
        p += 10
    else:
        notes["pacing"].append(f"나레이션 {n}자 (목표 {config.NARRATION_MIN}~{config.NARRATION_MAX}자)")
    est = estimate_seconds(script)
    if abs(est - config.TARGET_SECONDS) <= 1.5:
        p += 6
    elif abs(est - config.TARGET_SECONDS) <= 3:
        p += 3
        notes["pacing"].append(f"예상 {est:.1f}초 (목표 {config.TARGET_SECONDS:.0f}초, 속도 보정 필요)")
    else:
        notes["pacing"].append(f"예상 {est:.1f}초 — 목표 {config.TARGET_SECONDS:.0f}초와 차이 큼")
    sents = _sentences(full)
    long = [s for s in sents if len(s) > 45]
    if not long:
        p += 5
    else:
        p += max(0, 5 - 2 * len(long))
        notes["pacing"].append(f"45자 넘는 문장 {len(long)}개 (자막 호흡 불리)")
    ratio = [len(c["narration"]) / max(1, n) for c in clips]
    if 0.12 <= ratio[0] <= 0.32 and 0.40 <= ratio[1] <= 0.68:
        p += 4
    else:
        notes["pacing"].append("컷 비율이 훅 20% / 핵심 55% / 결론 25%에서 벗어남")
    p = max(0, min(25, p))

    # 3) retention
    r = 0
    last = clips[-1]["narration"].strip()
    if last.endswith("?") or "?" in last[-25:]:
        r += 8
    else:
        notes["retention"].append("마지막이 질문으로 끝나지 않음 (댓글 유도 약함)")
    if _CTA.search(last) or _CTA.search(script.get("pinned_comment", "")):
        r += 5
    else:
        notes["retention"].append("댓글/저장/구독/다음 편 CTA 없음")
    if _LOOP.search(clips[0]["narration"]):
        r += 5
    else:
        notes["retention"].append("1컷에 열린 고리(이거/딱/N가지)가 없음")
    pc = script.get("pinned_comment", "").strip()
    if pc.endswith("?") or pc.endswith("요"):
        r += 4
    else:
        notes["retention"].append("고정댓글이 질문형이 아님")
    if re.search(r"\d가지|편|시리즈|다음", script.get("title", "") + last):
        r += 3
    else:
        notes["retention"].append("시리즈/다음 편 연결 없음")
    r = max(0, min(25, r))

    # 4) accuracy
    a = 0
    problems = [x for x in scriptwriter.validate(dict(script, hashtags=list(script.get("hashtags", []))), item)
                if x.startswith("팩트에 없는 숫자")]
    if not problems:
        a += 15
    else:
        notes["accuracy"].extend(problems)
    hype = _HYPE.findall(full + " " + script.get("description", ""))
    if not hype:
        a += 5
    else:
        notes["accuracy"].append(f"나레이션/설명 과장어: {', '.join(sorted(set(hype)))}")
    if _OFFICIAL.search(script.get("description", "")):
        a += 5
    else:
        notes["accuracy"].append("설명에 공식 안내 확인 문구 없음")
    a = max(0, min(25, a))

    nat_pen, nat_notes = ai_tells(script)
    if nat_notes:
        notes["natural"] = nat_notes
    total = max(0, h + p + r + a - nat_pen)
    return {"total": total, "hook": h, "pacing": p, "retention": r, "accuracy": a, "ai_tell_penalty": nat_pen,
            "est_seconds": round(est, 1), "chars": n, "notes": {k: v for k, v in notes.items() if v}}


def feedback(result: dict) -> str:
    lines = [f"- [{k}] {m}" for k, ms in result["notes"].items() for m in ms]
    return ("심사 점수 {total}/100 (훅 {hook}, 호흡 {pacing}, 유도 {retention}, 정확 {accuracy}, AI 티 -{pen}). 고칠 점:\n"
            .format(pen=result.get("ai_tell_penalty", 0), **result) + "\n".join(lines))


# ------------------------------------------------------------------ 자동 보정 (오프라인)
def auto_fix(script: dict) -> dict:
    """API 없이 할 수 있는 안전한 수정만: 인사말 제거, 마지막 CTA 질문 보강, 고정댓글 질문화.
    숫자·사실은 건드리지 않는다."""
    s = json.loads(json.dumps(script, ensure_ascii=False))
    c0 = s["clips"][0]
    c0["narration"] = re.sub(r"^(?:[^.!?]*안녕[^.!?]*[.!?]\s*)", "", c0["narration"]).strip() or c0["narration"]
    last = s["clips"][-1]
    if "?" not in last["narration"][-25:]:
        tail = ". 형누나들은 어때?" if config.SCRIPT_TONE == "hyung" else ". 어떻게 하고 계세요?"
        last["narration"] = last["narration"].rstrip(".! ") + tail
    for c in s["clips"]:  # AI 티 중 기계적으로 고칠 수 있는 것: 연결어미 뒤 쉼표, 줄표, 가운뎃점
        c["narration"] = _CONNECTIVE_COMMA.sub(r"\1", c["narration"])
        c["narration"] = re.sub(r"\s*[—–]\s*", ", ", c["narration"]).replace("·", ", ")
    s["title"] = re.sub(r"^(.+?): (.+)$", r"\2 (\1)", s.get("title", "")) if re.search(r"\S: \S", s.get("title", "")) else s.get("title", "")
    pc = s.get("pinned_comment", "").strip()
    if pc and not (pc.endswith("?") or pc.endswith("요")):
        s["pinned_comment"] = pc.rstrip(".!") + "?"
    return s


# ------------------------------------------------------------------ 제목/훅 A/B
_KEY_NUM = re.compile(r"(?:최대\s*)?\d[\d,]*(?:\s*만)?(?:\s*\d[\d,]*\s*천)?(?:\s*\d[\d,]*)?\s*원|\d+(?:\.\d+)?%")


def _key_number(script: dict) -> str | None:
    for text in (script["clips"][0]["card"].replace("**", ""), script["clips"][0]["narration"], script["title"]):
        m = _KEY_NUM.search(text.replace("\n", " "))
        if m:
            return re.sub(r"\s+", " ", m.group(0)).strip()
    return None


def title_score(title: str) -> tuple[int, list[str]]:
    """가중치는 benchmark/money_shorts/analysis.md(2026-12-07, 외부 14개) 경향을 따른다:
    타깃 호명·시리즈·질문형이 강했고, 숫자·손실회피·기한만 있는 텍스트형은 약했다. 표본이 작아 차이를 크게 두지 않는다."""
    why, s = [], 0
    t = title.replace("#shorts", "").strip()
    if re.search(r"\S: \S", t):
        s -= 1; why.append("콜론 부제(AI 티) -1")
    if len(t) <= 34:
        s += 2; why.append("짧음(모바일 한 줄)")
    if re.search(r"월급|직장인|형누나|신혼|자취|사회초년생|맞벌이|50대|60대|5060|중년|은퇴|노후|퇴직|부모님|연금 받는|\d+년생|년대생", t):
        s += 3; why.append("타깃 호명·공감")
    if re.search(r"\d탄|\d편|첫번째|[①-⑩]|시리즈", t):
        s += 3; why.append("시리즈")
    if "?" in t:
        s += 2; why.append("질문형")
    if _MONEY.search(t):
        s += 2; why.append("금액/비율 숫자")
    if re.search(r"모르면|손해|날려|놓치", t):
        s += 1; why.append("손실회피 단어")
    if re.search(r"\d+월 \d+일|전에|까지|이번", t):
        s += 1; why.append("기한/시의성")
    if re.search(r"\d가지", t):
        s += 1; why.append("목록형")
    return s, why


def _series_no() -> int:
    """'돈꿀팁 N편' 번호: 업로드·예약 기록 중 'N편'이 붙은 제목 수 + 1."""
    try:
        hist = json.loads(config.HISTORY_FILE.read_text(encoding="utf-8"))
    except Exception:
        return 1
    return 1 + sum(1 for h in hist if re.search(r"돈꿀팁 \d+편", h.get("title", "")))


def title_candidates(script: dict, item: dict) -> list[str]:
    """A: 원본 / B: 타깃 호명 + 질문형 / C: 시리즈형. 숫자는 대본에 이미 있는 것만 쓴다."""
    topic = re.sub(r"\s*\(.*?\)", "", item.get("topic", "")).strip()
    num = _key_number(script)
    # '손해' 틀은 놓치면 실제로 못 받는 돈(공제·환급·지원)일 때만. 보험료 인상 같은 주제엔 과장이 된다.
    benefit = bool(re.search(r"공제|환급|장려금|지원|혜택|적금|할인|돌려", item.get("topic", "")))
    cands = [script["title"]]
    senior = config.SCRIPT_TONE != "hyung"
    who = "" if senior else "직장인 "
    if num and benefit:
        cands.append(f"{who}{topic}, {num} 챙기셨어요?" if senior else f"{who}{topic}, {num} 챙겼어?")
    elif num:
        cands.append(f"{topic}, {num} 바뀌는 거 아세요?" if senior else f"{who}{topic}, {num} 바뀌는 거 알아?")
    else:
        cands.append(f"{topic}, 이거 아세요?" if senior else f"{who}{topic}, 이거 알아?")
    series = "돈꿀팁" if senior else "직장인 돈꿀팁"
    cands.append(f"{topic}" + (f" {num}" if num else "") + f" ({series} {_series_no()}편)")
    out = []
    for c in cands:
        c = re.sub(r"\s+", " ", c).strip()
        if c and c not in out and len(c) <= 40:
            out.append(c)
    return out[:3]


def hook_candidates(script: dict, item: dict) -> list[str]:
    """1컷 훅 후보 3개. 원본 + 숫자 앞세움 + 질문형. 숫자는 대본에 이미 있는 것만 쓴다."""
    orig = script["clips"][0]["narration"].strip()
    num = _key_number(script)
    topic = re.sub(r"\s*\(.*?\)", "", item.get("topic", "")).strip()
    cands = [orig]
    benefit = bool(re.search(r"공제|환급|장려금|지원|혜택|적금|할인|돌려", item.get("topic", "")))
    if config.SCRIPT_TONE != "hyung":
        if num and benefit:
            cands.append(f"{num}, 이거 모르면 그냥 못 받아요.")
            cands.append(f"{topic} 챙기셨어요? 안 하면 {num} 손해예요.")
        elif num:
            cands.append(f"{num}, 이거 바뀌는 거 아세요?")
            cands.append(f"{num}! 내년부터 이렇게 바뀝니다.")
    elif num and benefit:
        cands.append(f"{num}, 형누나들 이거 모르면 그냥 날려!")
        cands.append(f"형누나들, {topic} 챙겼어? 안 하면 {num} 손해야!")
    elif num:
        cands.append(f"형누나들, {num} 이거 바뀌는 거 알아?")
        cands.append(f"{num}! 형누나들 월급에서 이렇게 바뀌어.")
    out = []
    for c in cands:
        if c not in out:
            out.append(c)
    return out[:3]


def choose(script: dict, item: dict) -> dict:
    """제목 A/B: 점수 최고안을 고르고(동점이면 원본), 근거를 남긴다. 훅은 후보만 기록(분량 변화 때문에 자동 교체 안 함)."""
    titles = title_candidates(script, item)
    scored = [(title_score(t), t) for t in titles]
    best_i = max(range(len(scored)), key=lambda i: (scored[i][0][0], i == 0))
    hooks = hook_candidates(script, item)
    hook_scored = []
    for hk in hooks:
        trial = dict(script, clips=[dict(script["clips"][0], narration=hk), *script["clips"][1:]])
        hook_scored.append({"hook": hk, "hook_score": score(trial, item)["hook"]})
    return {
        "titles": [{"title": t, "score": sc, "why": why} for (sc, why), t in scored],
        "chosen_title": titles[best_i],
        "title_reason": f"후보 {best_i + 1} 선택: 점수 {scored[best_i][0][0]} ({', '.join(scored[best_i][0][1])})"
                        + ("" if best_i == 0 else f" > 원본 {scored[0][0][0]}"),
        "hooks": hook_scored,
        "best_hook": max(hook_scored, key=lambda x: x["hook_score"])["hook"],
    }


def log(entry: dict) -> None:
    d = config.LOG_DIR / "judge"
    d.mkdir(parents=True, exist_ok=True)
    entry = {"at": dt.datetime.now().isoformat(timespec="seconds"), **entry}
    with open(d / f"{dt.date.today().isoformat()}.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
