"""레퍼런스 쇼츠의 제목·형식 특징별 조회수 비교.

  python scripts/analyze_shorts_bench.py                  # 표 출력 + benchmark/money_shorts/analysis.md 저장
  python scripts/analyze_shorts_bench.py --refs other.json

references.json 형식: {"external": [{"title", "views", "visual"}], "own": [...]}
표본이 작으면 경향만 본다. 특징이 있는 쪽 / 없는 쪽 조회수 중앙값을 비교한다.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmark" / "money_shorts"

FEATURES = {
    "숫자 금액/비율": lambda r: bool(re.search(r"\d[\d,.]*\s*(만\s*)?(원|%)", r["title"])),
    "손실회피(모르면·손해·토해·못 받)": lambda r: bool(re.search(r"모르면|손해|토해|못 받|날려|날아", r["title"])),
    "N가지·TOP·모음": lambda r: bool(re.search(r"\d가지|TOP|모음", r["title"])),
    "기한(12월·~전)": lambda r: bool(re.search(r"\d+월|전에|전 |지나면", r["title"])),
    "시리즈(2탄·③·첫번째·#)": lambda r: bool(re.search(r"\d탄|[①-⑩]|첫번째|#\d|\d편", r["title"])),
    "질문형(?)": lambda r: "?" in r["title"],
    "타깃 호명(직장인 등)": lambda r: bool(re.search(r"직장인|형누나|신혼|자취|사회초년생", r["title"])),
    "권위(세무사·국세청·KBS)": lambda r: bool(re.search(r"세무사|국세청|KBS|전문가", r["title"])),
    "사람/캐릭터 화면": lambda r: r.get("visual") in {"face_talking", "cartoon_character", "character_ai", "broadcast_clip"},
    "텍스트 카드형 화면": lambda r: r.get("visual") in {"infographic", "stock_photo_text"},
}


def _fmt(v: float) -> str:
    return f"{v / 10000:.1f}만" if v >= 10000 else f"{v:,.0f}"


def analyze(rows: list[dict]) -> list[dict]:
    out = []
    for name, fn in FEATURES.items():
        yes = [r["views"] for r in rows if fn(r)]
        no = [r["views"] for r in rows if not fn(r)]
        out.append({"feature": name, "n_yes": len(yes), "n_no": len(no),
                    "median_yes": statistics.median(yes) if yes else 0,
                    "median_no": statistics.median(no) if no else 0})
    out.sort(key=lambda x: (x["median_yes"] + 1) / (x["median_no"] + 1), reverse=True)
    return out


def report(data: dict) -> str:
    rows = data["external"]
    res = analyze(rows)
    lines = [f"# 레퍼런스 분석 ({data.get('collected_at', '')}, 외부 {len(rows)}개)", "",
             "> 표본이 작다. 최상위 1개(238만)가 중앙값을 크게 흔들 수 있으니 방향만 본다.", "",
             "| 특징 | 있음 n | 있음 중앙값 | 없음 n | 없음 중앙값 | 배율 |", "|---|---|---|---|---|---|"]
    for r in res:
        ratio = (r["median_yes"] + 1) / (r["median_no"] + 1)
        lines.append(f"| {r['feature']} | {r['n_yes']} | {_fmt(r['median_yes'])} | {r['n_no']} | "
                     f"{_fmt(r['median_no'])} | x{ratio:.1f} |")
    own = data.get("own", [])
    if own:
        lines += ["", "## 우리 채널", "", "| 제목 | 조회수 | 계속 시청함 |", "|---|---|---|"]
        for r in own:
            lines.append(f"| {r['title']} | {r['views']:,} | {r.get('viewed_pct', '-')}{'%' if 'viewed_pct' in r else ''} |")
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refs", default=str(BENCH / "references.json"))
    ap.add_argument("--out", default=str(BENCH / "analysis.md"))
    a = ap.parse_args()
    data = json.loads(Path(a.refs).read_text(encoding="utf-8"))
    md = report(data)
    Path(a.out).write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
