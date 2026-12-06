"""1단계: 오늘의 소재와 팩트 수집.

우선순위
  1) topics.json 대기열의 미사용 주제 (사람이 검증한 팩트, 가장 안전)
  2) 오늘의 테마(5개 순환)에 맞는 구글 뉴스 RSS 헤드라인 + 요약

처리한 주제는 history.json에 기록해 다시 쓰지 않는다.
RSS는 헤드라인과 짧은 요약만 주므로, 대본 생성기는 그 안의 내용만 쓰고 부족하면 거절한다.
(네이버 데이터랩은 API 키가 필요해 아직 연결하지 않았다. README 참고)
"""
from __future__ import annotations

import datetime as dt
import hashlib
import html
import json
import re
import urllib.parse
import xml.etree.ElementTree as ET

import requests

import config

THEMES = [
    {"name": "지원금·정책 혜택", "angle": "손해 회피: 신청 안 하면 놓치는 돈",
     "queries": ["지원금 신청 마감", "청년 지원금", "신혼부부 지원 정책", "근로장려금"]},
    {"name": "고가 vs 가성비 비교", "angle": "극단 비교와 논쟁 유도",
     "queries": ["가성비 비교", "가격 인상", "최저가 비교 가전", "프리미엄 vs 가성비"]},
    {"name": "신상 핫플·오픈런", "angle": "웨이팅·주차 현실 후기",
     "queries": ["오픈런", "팝업스토어 웨이팅", "신규 오픈 핫플", "주말 나들이 혼잡"]},
    {"name": "부동산·청약 분석", "angle": "분양가·시세 냉정 분석",
     "queries": ["청약 분양가", "아파트 분양 일정", "신혼부부 특별공급", "전세 시세"]},
    {"name": "직장인 AI·칼퇴", "angle": "업무 시간 단축 치트키",
     "queries": ["AI 업무 자동화", "생성형 AI 직장인", "엑셀 AI 기능", "업무 생산성 AI"]},
]


def theme_for_today(today: dt.date | None = None) -> dict:
    today = today or dt.date.today()
    return THEMES[today.toordinal() % len(THEMES)]


# ---------------------------------------------------------------- history
def load_history() -> list[dict]:
    if config.HISTORY_FILE.exists():
        return json.loads(config.HISTORY_FILE.read_text(encoding="utf-8"))
    return []


def append_history(entry: dict) -> None:
    hist = load_history()
    hist.append(entry)
    config.HISTORY_FILE.write_text(json.dumps(hist, ensure_ascii=False, indent=2), encoding="utf-8")


def _key(text: str) -> str:
    norm = re.sub(r"[^\w가-힣]", "", text.lower())
    return hashlib.sha1(norm.encode("utf-8")).hexdigest()[:12]


# ---------------------------------------------------------------- sources
def from_queue(used: set[str], topic_id: str | None = None) -> dict | None:
    if not config.TOPICS_FILE.exists():
        return None
    queue = json.loads(config.TOPICS_FILE.read_text(encoding="utf-8")).get("queue", [])
    for item in queue:
        if topic_id and item.get("id") != topic_id:
            continue
        if not topic_id and _key(item["id"]) in used:
            continue
        return {**item, "key": _key(item["id"]), "source_type": "queue"}
    return None


_BLOCKED = re.compile(r"블로그|blog|tistory|카페|cafe|brunch|포스트|광고|\[AD\]", re.I)


def _clean(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", html.unescape(text or ""))
    return re.sub(r"\s+", " ", text).strip()


def google_news(query: str, limit: int = 8) -> list[dict]:
    url = ("https://news.google.com/rss/search?q=" + urllib.parse.quote(query + " when:3d")
           + "&hl=ko&gl=KR&ceid=KR:ko")
    resp = requests.get(url, timeout=15, headers={"User-Agent": "Mozilla/5.0 (shorts-collector)"})
    resp.raise_for_status()
    items = []
    for it in list(ET.fromstring(resp.content).iter("item"))[:limit * 2]:
        title, source = _clean(it.findtext("title")), _clean(it.findtext("source"))
        # 블로그·카페·한글 없는 출처는 팩트 근거로 쓰지 않는다
        if _BLOCKED.search(title + " " + source) or not re.search(r"[가-힣]", source):
            continue
        title = re.sub(r"\s+-\s+[^-]+$", "", title)  # " - 언론사" 꼬리 제거
        items.append({
            "title": title,
            "summary": _clean(it.findtext("description")),
            "link": it.findtext("link") or "",
            "published": it.findtext("pubDate") or "",
            "source": source,
        })
    return items[:limit]


def from_rss(theme: dict, used: set[str]) -> dict | None:
    """테마 검색어로 헤드라인을 모아 '같은 이슈' 기사 묶음을 하나의 소재로 만든다."""
    for q in theme["queries"]:
        try:
            news = google_news(q)
        except Exception as exc:
            print(f"[collector] RSS 실패({q}): {exc}")
            continue
        for lead in news:
            k = _key(lead["title"])
            if k in used:
                continue
            # 리드 기사와 단어가 2개 이상 겹치는 기사를 같은 이슈로 묶어 팩트 교차 확인
            words = set(re.findall(r"[가-힣A-Za-z0-9]{2,}", lead["title"]))
            related = [n for n in news if n is not lead
                       and len(words & set(re.findall(r"[가-힣A-Za-z0-9]{2,}", n["title"])) ) >= 2][:3]
            facts = []
            for n in [lead, *related]:
                line = n["title"]
                # 구글 뉴스 요약은 대개 제목 반복이라, 제목과 다를 때만 붙인다
                if n["summary"] and not n["summary"].startswith(n["title"][:20]):
                    line += f" — {n['summary']}"
                facts.append(f"[{n['source'] or '뉴스'} {n['published'][:16]}] {line}")
            return {
                "id": f"rss-{k}", "key": k, "theme": theme["name"], "topic": lead["title"],
                "facts": facts, "sources": [n["link"] for n in [lead, *related]],
                "source_type": "rss",
            }
    return None


def collect(theme_name: str | None = None, topic_id: str | None = None) -> dict:
    used = {h["key"] for h in load_history() if "key" in h}
    if item := from_queue(used, topic_id):
        print(f"[collector] 대기열 주제: {item['topic']}")
        return item
    if topic_id:
        raise RuntimeError(f"topics.json 에 id={topic_id} 주제가 없습니다.")
    theme = next((t for t in THEMES if t["name"] == theme_name), None) or theme_for_today()
    if item := from_rss(theme, used):
        item["angle"] = theme["angle"]
        print(f"[collector] [{theme['name']}] RSS 주제: {item['topic']}")
        return item
    raise RuntimeError("새 소재를 찾지 못했습니다. topics.json에 주제를 추가하거나 네트워크를 확인하세요.")


if __name__ == "__main__":
    config.setup_console()
    print(json.dumps(collect(), ensure_ascii=False, indent=2))
