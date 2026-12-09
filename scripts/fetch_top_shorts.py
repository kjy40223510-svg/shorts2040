"""잘 나가는 돈 쇼츠를 모아서 피드백을 만든다 (API 키 없이 yt-dlp로 공개 정보만).

  python scripts/fetch_top_shorts.py                 # 기본 해시태그, 상위 30개 상세 조회
  python scripts/fetch_top_shorts.py --tags 연말정산 월급 --top 20

하는 일
  1. 해시태그 Shorts 피드(/hashtag/<태그>/shorts)에서 영상마다 조회수를 모은다.
  2. 조회수 상위 N개는 상세 정보(제목, 채널, 구독자 수, 업로드일, 좋아요, 댓글)를 가져온다.
  3. 조회수 ÷ 구독자(채널 크기 대비 얼마나 터졌나), 제목 특징별 중앙값, 주제 수요를 계산한다.
  4. benchmark/money_shorts/trends/<날짜>.json 과 feedback_<날짜>.md 를 쓴다.

숫자는 수집한 그대로만 쓴다. 지어내지 않는다.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import statistics
import subprocess
import sys
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "benchmark" / "money_shorts" / "trends"

# 시청자 다수가 45~64세라 중장년 돈 주제 위주 (2026-12-09)
DEFAULT_TAGS = ["국민연금", "노후준비", "연금", "은퇴", "실업급여", "기초연금", "건강보험료", "퇴직금", "연말정산", "절세"]
# 주제 수요를 볼 키워드 (제목에 나오면 그 주제로 센다)
TOPIC_WORDS = {
    "연금·노후": r"연금|노후|IRP|퇴직",
    "세금·연말정산": r"세금|연말정산|환급|공제|종소세|부가세",
    "월급·실수령": r"월급|연봉|실수령|급여|최저임금|시급",
    "적금·예금·금리": r"적금|예금|금리|이자|파킹",
    "카드·소비": r"카드|할인|포인트|캐시백",
    "집·청약·대출": r"청약|전세|월세|대출|집값|아파트|주택",
    "주식·투자": r"주식|ETF|투자|배당|코인|미장|S&P",
    "보험": r"보험|실비|실손",
    "정부지원·청년": r"지원금|청년|정부|혜택|복지|장려금",
    "절약·짠테크": r"절약|짠테크|아끼|무지출|가계부|통신비|구독",
}
TITLE_FEATURES = {
    "질문형(?)": lambda t: "?" in t,
    "숫자 금액/비율": lambda t: bool(re.search(r"\d[\d,.]*\s*(만\s*)?(원|%)", t)),
    "타깃 호명": lambda t: bool(re.search(r"직장인|50대|60대|5060|중년|은퇴|퇴직|노후|부모님|월급쟁이", t)),
    "연도·달라지는": lambda t: bool(re.search(r"20\d\d|달라지|바뀌", t)),
    "손실·충격 단어": lambda t: bool(re.search(r"손해|모르면|날려|충격|폭탄|망|토해|0원", t)),
    "N가지·TOP": lambda t: bool(re.search(r"\d가지|TOP|\d개", t)),
    "비교(vs·차이)": lambda t: bool(re.search(r"vs|VS|차이|비교|어느", t)),
    "이유·왜": lambda t: bool(re.search(r"이유|왜", t)),
}


def _ytdlp(args: list[str], timeout: int = 120) -> dict | None:
    try:
        p = subprocess.run([sys.executable, "-m", "yt_dlp", *args], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
        return json.loads(p.stdout) if p.stdout.strip() else None
    except Exception:
        return None


def collect(tags: list[str], per_tag: int, top: int) -> list[dict]:
    seen: dict[str, dict] = {}
    for tag in tags:
        url = f"https://www.youtube.com/hashtag/{urllib.parse.quote(tag)}/shorts"
        d = _ytdlp(["--flat-playlist", "-J", "--playlist-end", str(per_tag), url])
        for e in (d or {}).get("entries", []):
            vid = e.get("id")
            if vid and e.get("view_count") is not None and vid not in seen:
                seen[vid] = {"id": vid, "views": e["view_count"], "tag": tag, "title": e.get("title") or ""}
        print(f"[trend] #{tag}: 누적 {len(seen)}개")
    rows = sorted(seen.values(), key=lambda r: r["views"], reverse=True)[: top * 2]
    for r in rows:  # 상세 정보
        d = _ytdlp(["-J", "--skip-download", "--no-warnings", f"https://www.youtube.com/shorts/{r['id']}"], 90) or {}
        r.update({
            "title": d.get("title") or r["title"],
            "channel": d.get("channel") or d.get("uploader") or "",
            "subs": d.get("channel_follower_count"),
            "upload_date": d.get("upload_date"),
            "duration": d.get("duration"),
            "likes": d.get("like_count"),
            "comments": d.get("comment_count"),
            "views": d.get("view_count") or r["views"],
        })
        r["ratio"] = round(r["views"] / r["subs"], 2) if r.get("subs") else None
        print(f"[trend] {r['views']:>10,}  x{r['ratio'] or '-':<6}  {r['channel'][:14]:<14} {r['title'][:40]}")
    money = "|".join(TOPIC_WORDS.values()) + r"|돈|원|%|억|만원"
    rows = [r for r in rows if re.search(money, r["title"])]  # 해시태그만 붙인 무관한 영상(개그·연예)은 뺀다
    return rows[:top]


def _fmt(v) -> str:
    if v is None:
        return "-"
    return f"{v / 10000:.1f}만" if v >= 10000 else f"{v:,}"


def covered_topics() -> str:
    try:
        q = json.loads((ROOT / "topics.json").read_text(encoding="utf-8"))["queue"]
        return " ".join(x.get("topic", "") + " " + x.get("id", "") for x in q)
    except Exception:
        return ""


def feedback(rows: list[dict], day: str) -> str:
    L = [f"# 돈 쇼츠 트렌드 피드백 ({day})", "",
         f"해시태그 Shorts 피드에서 조회수 상위 {len(rows)}개를 상세 조회했다. 조회수·구독자는 수집 시점 공개값이다.", ""]
    L += ["## 1. 조회수 상위", "", "| 조회수 | 구독자 | 조회/구독 | 업로드 | 채널 | 제목 |", "|---|---|---|---|---|---|"]
    for r in rows[:15]:
        L.append(f"| {_fmt(r['views'])} | {_fmt(r.get('subs'))} | {('x' + str(r['ratio'])) if r.get('ratio') else '-'} | "
                 f"{r.get('upload_date') or '-'} | {r.get('channel', '')[:14]} | [{r['title'][:45]}](https://youtube.com/shorts/{r['id']}) |")
    out = [r for r in rows if r.get("ratio") and r["ratio"] >= 3]
    L += ["", "## 2. 채널 크기보다 크게 터진 영상 (조회 ≥ 구독자 x3)", "",
          "구독자가 적은데도 터진 영상은 형식·주제 자체가 먹힌 것이다. 가장 먼저 참고한다.", ""]
    L += [f"- x{r['ratio']}: {r['title'][:60]} ({r.get('channel', '')}, {_fmt(r['views'])})" for r in
          sorted(out, key=lambda r: r["ratio"], reverse=True)[:10]] or ["- 없음"]
    L += ["", "## 3. 제목 특징별 조회수 중앙값", "", "| 특징 | 있음 n | 있음 중앙값 | 없음 중앙값 |", "|---|---|---|---|"]
    for name, fn in TITLE_FEATURES.items():
        y = [r["views"] for r in rows if fn(r["title"])]
        n = [r["views"] for r in rows if not fn(r["title"])]
        L.append(f"| {name} | {len(y)} | {_fmt(statistics.median(y)) if y else '-'} | {_fmt(statistics.median(n)) if n else '-'} |")
    cov = covered_topics()
    L += ["", "## 4. 주제 수요 (상위 영상 제목 기준, 조회수 합)", "", "| 주제 | 영상 수 | 조회수 합 | 우리 채널에서 다룸 |", "|---|---|---|---|"]
    dem = []
    for name, rx in TOPIC_WORDS.items():
        hit = [r for r in rows if re.search(rx, r["title"])]
        if hit:
            dem.append((sum(r["views"] for r in hit), name, len(hit), bool(re.search(rx, cov))))
    for v, name, n, done in sorted(dem, reverse=True):
        L.append(f"| {name} | {n} | {_fmt(v)} | {'O' if done else '**X**'} |")
    todo = [name for v, name, n, done in sorted(dem, reverse=True) if not done]
    L += ["", "## 5. 다음 영상에 반영할 것", ""]
    if todo:
        L.append(f"- 수요는 큰데 아직 안 다룬 주제: {', '.join(todo[:4])}. 공식 자료로 팩트를 확인한 뒤 topics.json에 추가한다.")
    L += ["- 2번 목록의 제목·첫 문장 구조를 우리 주제에 맞게 바꿔 쓴다 (문장 복사 금지, 구조만).",
          "- 3번에서 '있음'이 확실히 높은 특징은 title_candidates 후보에 넣는다.",
          "- 같은 틀 반복은 억제되니(youtube-shorts 스킬) 매번 새 정보 한 가지를 넣는다."]
    return "\n".join(L) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tags", nargs="*", default=DEFAULT_TAGS)
    ap.add_argument("--per-tag", type=int, default=40)
    ap.add_argument("--top", type=int, default=30)
    a = ap.parse_args()
    day = dt.date.today().isoformat()
    OUT.mkdir(parents=True, exist_ok=True)
    rows = collect(a.tags, a.per_tag, a.top)
    (OUT / f"{day}.json").write_text(json.dumps({"collected_at": day, "tags": a.tags, "rows": rows},
                                                ensure_ascii=False, indent=1), encoding="utf-8")
    md = feedback(rows, day)
    (OUT / f"feedback_{day}.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
