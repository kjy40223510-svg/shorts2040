"""이달의 카드 발급 캐시백 비교 → topics.json 주제 1개.

입력: data/card_cashback/<YYYY-MM>.json (양식은 TEMPLATE.json)
  - 한 줄 = 한 경로(토스·네이버페이·카카오페이·뱅크샐러드·페이코·아정당·카드사 다이렉트 …)의 카드 1장
  - real_won(조건을 다 채웠을 때 실제 받는 돈)과 source(공식 이벤트 페이지 URL 또는 'app 캡처 YYYY-MM-DD')가 없으면 거부
출력: topics.json queue 에 id=card-cashback-<YYYY-MM> 추가(같은 id는 교체). 그다음 main.py --script-only 로 심사.

사용: python scripts/card_compare_topic.py 2027-01
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
REQUIRED = ("route", "issuer", "card", "type", "max_won", "real_won", "conditions", "period", "source")


def man(won: int) -> str:
    """230000 → '23만원', 231000 → '23.1만원', 9000 → '9천원'."""
    if won < 10000:
        return f"{won // 1000}천원"
    v = won / 10000
    return f"{v:.1f}".rstrip("0").rstrip(".") + "만원"


def load(month: str) -> list[dict]:
    rows = json.loads((ROOT / "data" / "card_cashback" / f"{month}.json").read_text(encoding="utf-8"))["rows"]
    bad = []
    for i, r in enumerate(rows):
        miss = [k for k in REQUIRED if r.get(k) in (None, "")]
        if miss:
            bad.append(f"{i}번 줄({r.get('route')} {r.get('issuer')}) 빠짐: {', '.join(miss)}")
        elif r["type"] not in ("신용", "체크"):
            bad.append(f"{i}번 줄 type은 '신용' 또는 '체크'")
    if bad:
        raise SystemExit("입력 오류:\n" + "\n".join(bad))
    return rows


def build(month: str, rows: list[dict]) -> dict:
    y, m = month.split("-")
    m = str(int(m))
    credit = sorted([r for r in rows if r["type"] == "신용"], key=lambda r: -r["real_won"])
    check = sorted([r for r in rows if r["type"] == "체크"], key=lambda r: -r["real_won"])
    if not credit:
        raise SystemExit("신용카드 줄이 하나도 없음")
    best = credit[0]
    facts = [f"{y}년 {m}월 카드 발급 캐시백 비교. 기준: 조건을 모두 채웠을 때 실제 받는 금액(최대 금액 아님)."]
    for r in rows:
        facts.append(
            f"{r['route']} 경로 {r['issuer']} {r['card']}({r['type']}카드): 최대 {man(r['max_won'])}, "
            f"실제 {man(r['real_won'])}. 조건: {r['conditions']}. 기간: {r['period']}."
        )
    facts.append("공통 조건: 대부분 행사 직전 6개월 해당 카드사 신용카드 이용 이력이 없어야 한다.")

    def say(r):
        return f"{r['route']} {r['issuer']} {man(r['real_won'])}"

    c0 = f"카드 만드는 분, 실제 {man(best['real_won'])} 받는 경로가 따로 있어요. 모르면 손해예요. 이거 보세요."
    c2 = "최대 말고 실제 받는 돈 기준이에요. 매달 비교는 구독해 두세요. 어떤 카드 쓰세요?"
    chk = f" 체크카드는 {say(check[0])}이에요." if check else ""
    rule = " 6개월 안에 그 카드사 신용카드 쓴 분은 빠져요."
    # 카드사·경로 이름 길이에 따라 글자 수가 달라지니, 허용 범위에 들어갈 때까지 덜 중요한 문장부터 뺀다
    variants = [
        f"{m}월 신용카드 1등은 " + say(best) + (f", 2등은 {say(credit[1])}" if len(credit) > 1 else "") + "이에요." + chk + rule,
        f"{m}월 신용카드 1등은 " + say(best) + (f", 2등은 {say(credit[1])}" if len(credit) > 1 else "") + "이에요." + chk,
        f"{m}월 신용카드 1등은 " + say(best) + "이에요." + chk + rule,
        f"{m}월 신용카드 1등은 " + say(best) + "이에요." + chk,
    ]
    import config
    c1 = next((v for v in variants if len(" ".join([c0, v, c2])) <= config.NARRATION_MAX), variants[-1])
    card2 = [f"{r['route']} {r['issuer']}"[:10] + f" **{man(r['real_won'])}**" for r in (credit[:2] + check[:1])]

    script = {
        "title": f"{m}월 카드 캐시백 실제 1등 {man(best['real_won'])}, 이번엔 어디?",
        "banner": f"{m}월 카드 캐시백\n**실제 받는 돈**",
        "clips": [
            {"narration": c0,
             "card": f"{m}월 1등\n**{man(best['real_won'])}**", "bg_keyword": "credit card", "icons": "💳🏆"},
            {"narration": c1, "card": "\n".join(card2), "bg_keyword": "smartphone payment", "icons": "📱💰"},
            {"narration": c2,
             "card": "최대 말고\n**실제 받는 돈**", "bg_keyword": "calendar", "icons": "✅📅"},
        ],
        "pinned_comment": "어느 앱으로 카드 만드세요? 다음 달 비교 때 같이 넣어볼게요",
        "description": (
            f"{y}년 {m}월 카드 발급 캐시백, 최대 금액이 아니라 실제 받는 돈 기준으로 비교했어요.\n\n"
            + "\n".join(f"✔ [{r['type']}] {r['route']} · {r['issuer']} {r['card']}: 실제 {man(r['real_won'])} (최대 {man(r['max_won'])})"
                        for r in credit + check)
            + "\n\n공통: 행사 직전 6개월 해당 카드사 신용카드 이용 이력이 없어야 하는 경우가 많아요."
            "\n특정 카드 추천이 아니며, 이벤트 조건은 수시로 바뀌니 신청 전 카드사·앱 이벤트 페이지에서 꼭 확인하세요."
        ),
        "hashtags": ["#카드캐시백", "#카테크", "#신용카드", "#체크카드", "#짠테크", "#Shorts"],
    }
    return {
        "id": f"card-cashback-{month}", "theme": "카테크", "topic": f"{m}월 카드 발급 캐시백 경로별 비교",
        "facts": facts, "sources": sorted({r["source"] for r in rows}), "verified_at": rows[0].get("checked_at", ""),
        "script": script,
    }


def main() -> int:
    month = sys.argv[1]
    item = build(month, load(month))
    p = ROOT / "topics.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    d["queue"] = [t for t in d["queue"] if t["id"] != item["id"]] + [item]
    p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"추가: {item['id']} → python main.py --topic-id {item['id']} --offline --script-only")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
