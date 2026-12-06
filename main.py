"""데일리 20초 쇼츠 파이프라인 엔트리포인트.

  python main.py --dry-run                 # 수집 → 대본 → 음성/배경 → 편집 (업로드 생략)
  python main.py                           # 위 + YouTube 업로드 (YT_PRIVACY, 기본 private)
  python main.py --dry-run --topic-id rent-tax-credit   # topics.json 특정 주제
  python main.py --theme "부동산·청약 분석"             # 테마 지정 (기본: 날짜별 5개 순환)

API 키가 없으면 topics.json의 사람이 쓴 대본으로 동작한다 (--offline 으로 강제 가능).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import os
import re
import shutil
import sys
import time
import traceback
from pathlib import Path

import config

log = logging.getLogger("shorts")


def setup_logging() -> Path:
    config.LOG_DIR.mkdir(exist_ok=True)
    path = config.LOG_DIR / f"{dt.date.today().isoformat()}.log"
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%H:%M:%S")
    log.setLevel(logging.INFO)
    for h in (logging.FileHandler(path, encoding="utf-8"), logging.StreamHandler(sys.stdout)):
        h.setFormatter(fmt)
        log.addHandler(h)
    return path


def notify(message: str) -> None:
    """에러 알림: 콘솔 + (설정 시) 웹훅. Slack/Discord 호환 JSON."""
    log.error(message)
    if config.NOTIFY_WEBHOOK_URL:
        try:
            import requests

            requests.post(config.NOTIFY_WEBHOOK_URL, json={"text": message, "content": message}, timeout=10)
        except Exception as exc:
            log.warning(f"웹훅 알림 실패: {exc}")


def check_env() -> list[str]:
    problems = []
    if not config.FFMPEG:
        problems.append("ffmpeg 없음 (pip install imageio-ffmpeg 또는 시스템 ffmpeg 설치)")
    if not config.FONT_PATH:
        problems.append("한글 굵은 폰트 없음 (FONT_PATH 설정 또는 assets/fonts/ 에 폰트)")
    return problems


def has_llm_credentials() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN"))


def step(name: str):
    def deco(fn):
        def wrapper(*a, **kw):
            t0 = time.time()
            log.info(f"▶ {name}")
            try:
                r = fn(*a, **kw)
            except Exception as exc:
                raise RuntimeError(f"[{name}] {exc}") from exc
            log.info(f"✔ {name} ({time.time() - t0:.1f}s)")
            return r
        return wrapper
    return deco


def main(argv: list[str] | None = None) -> int:
    config.setup_console()
    ap = argparse.ArgumentParser(description="2040 데일리 20초 쇼츠 파이프라인")
    ap.add_argument("--dry-run", action="store_true", help="업로드 생략 (인증 없이 로컬 테스트)")
    ap.add_argument("--theme", help="테마 이름 지정 (collector.THEMES)")
    ap.add_argument("--topic-id", help="topics.json 의 특정 id")
    ap.add_argument("--offline", action="store_true", help="API 키가 있어도 사람이 쓴 대본만 사용")
    ap.add_argument("--no-bgm", action="store_true")
    ap.add_argument("--privacy", choices=["private", "unlisted", "public"], help="기본: .env YT_PRIVACY")
    args = ap.parse_args(argv)

    log_path = setup_logging()
    if problems := check_env():
        notify("환경 점검 실패: " + " / ".join(problems))
        return 2
    use_llm = has_llm_credentials() and not args.offline
    log.info(f"ffmpeg={config.FFMPEG}")
    log.info(f"font={config.FONT_PATH}")
    log.info(f"대본: {'Claude ' + config.ANTHROPIC_MODEL if use_llm else '사람이 쓴 대본(topics.json)'}"
             f" / TTS: {config.TTS_ENGINE} {config.TTS_RATE} / Pexels: {'on' if config.PEXELS_API_KEY else 'off(그라데이션)'}"
             f" / {'DRY-RUN' if args.dry_run else '업로드 ' + (args.privacy or config.YT_PRIVACY)}")

    import asset_generator
    import collector
    import scriptwriter
    import video_editor

    work = config.WORK_DIR
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    try:
        # 1) 소재 수집 (팩트 부족 판정 시 다음 소재로 최대 3회)
        item = script = None
        skipped: list[str] = []
        for _ in range(3):
            item = step("1. 소재 수집")(collector.collect)(args.theme, args.topic_id)
            try:
                script = step("2. 대본 생성")(scriptwriter.write_script)(item, use_llm)
                break
            except RuntimeError as exc:
                if args.topic_id or "팩트가 부족" not in str(exc):
                    raise
                log.warning(f"{exc} → 건너뜀: {item['topic']}")
                collector.append_history({"key": item["key"], "topic": item["topic"], "status": "skipped",
                                          "date": dt.date.today().isoformat()})
                skipped.append(item["topic"])
        if script is None:
            raise RuntimeError("쓸 만한 소재를 찾지 못했습니다: " + " | ".join(skipped))
        log.info(f"제목: {script['title']} / 배너: {script['banner']} / "
                 f"나레이션 {len(scriptwriter.narration_text(script))}자")

        # 3) 음성 + 배경
        voices = step("3a. 음성 생성")(asset_generator.make_voice)([c["narration"] for c in script["clips"]], work)
        bgs = step("3b. 배경 준비")(asset_generator.make_backgrounds)([c["bg_keyword"] for c in script["clips"]], work)

        # 4) 편집
        slug = re.sub(r"[^\w가-힣]+", "_", script["title"]).strip("_")[:30]
        out_dir = config.OUTPUT_DIR / f"{dt.date.today().isoformat()}_{slug}"
        out_dir.mkdir(parents=True, exist_ok=True)
        video = step("4. 영상 편집")(video_editor.assemble)(script, voices, bgs, out_dir / "short.mp4", work,
                                                          use_bgm=not args.no_bgm)
        meta = {**script, "topic": item["topic"], "theme": item.get("theme"), "facts": item["facts"],
                "sources": item.get("sources", []), "video": video,
                "generated_by": config.ANTHROPIC_MODEL if use_llm else "topics.json"}
        (out_dir / "script.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

        # 5) 업로드
        upload = None
        if args.dry_run:
            log.info("5. 업로드 생략 (--dry-run)")
        else:
            import uploader

            upload = step("5. 업로드")(uploader.upload)(Path(video["path"]), script, args.privacy)
            (out_dir / "upload.json").write_text(json.dumps(upload, ensure_ascii=False, indent=2), encoding="utf-8")

        # dry-run 은 테스트이므로 history에 '사용함'으로 남기지 않는다 (실제 업로드 때만 기록)
        if upload:
            collector.append_history({"key": item["key"], "topic": item["topic"], "title": script["title"],
                                      "date": dt.date.today().isoformat(), "dir": str(out_dir),
                                      "url": upload["url"], "status": "uploaded"})
        log.info(f"완료 → {out_dir}")
        return 0
    except Exception as exc:
        notify(f"쇼츠 파이프라인 실패: {exc}\n로그: {log_path}")
        log.debug(traceback.format_exc())
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(traceback.format_exc())
        return 1


if __name__ == "__main__":
    sys.exit(main())
