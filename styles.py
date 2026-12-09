"""화면 스타일(영상마다 돌려 쓰기)과 채널 캐릭터 '동전이'.

스타일
  burst : 다크 그라데이션 + 회전 빛줄기 + 흰 카드 (기존)
  paper : 노트 종이 배경 + 노란 포스트잇 카드 + 검은 자막
  chat  : 메신저 대화 배경 + 동전이 말풍선 카드 + 노란 내 말풍선 자막
  neon  : 어두운 격자 + 네온 테두리 카드 + 민트 강조

고르는 순서: script["style"] → 환경변수 VIDEO_STYLE → 업로드 기록 수로 순환(연속 영상이 같은 스타일이 되지 않게).
"""
from __future__ import annotations

import json
import math
import os
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

import config

STYLES = ["flat", "paper", "chat", "flat", "neon", "burst"]  # flat은 팔레트×바탕 조합이라 두 번 넣는다

# ---------------------------------------------------------------- flat: video-design 스킬 규칙 (2026-12-09)
# 막(훅·핵심·행동)마다 색 면 하나, 이웃 면은 명도가 다르게. 강조색은 읽는 숫자에만.
# (ground, ink, accent) × 3막
PALETTES = {
    "돈노랑": [((255, 212, 0), (17, 17, 17), (214, 40, 40)), ((255, 248, 225), (17, 17, 17), (214, 40, 40)),
              ((22, 22, 21), (244, 241, 234), (255, 212, 0))],
    "민트": [((46, 196, 182), (11, 29, 58), (255, 255, 255)), ((238, 246, 245), (11, 29, 58), (14, 140, 126)),
            ((11, 29, 58), (255, 255, 255), (46, 196, 182))],
    "코랄": [((255, 107, 74), (17, 17, 17), (255, 255, 255)), ((255, 243, 238), (17, 17, 17), (220, 60, 36)),
            ((30, 26, 26), (255, 243, 238), (255, 107, 74))],
    "블루": [((55, 113, 224), (255, 255, 255), (255, 224, 102)), ((238, 242, 248), (50, 62, 102), (55, 113, 224)),
            ((50, 62, 102), (255, 255, 255), (240, 104, 89))],
    "라임": [((197, 245, 61), (17, 17, 17), (124, 58, 237)), ((255, 255, 255), (17, 17, 17), (124, 58, 237)),
            ((24, 25, 27), (239, 240, 241), (197, 245, 61))],
    "핑크": [((255, 143, 177), (17, 17, 17), (255, 255, 255)), ((255, 245, 248), (17, 17, 17), (220, 50, 100)),
            ((42, 16, 32), (255, 245, 248), (255, 143, 177))],
}
# 주제의 생김새를 바탕으로: 세금=장부 줄, 월급=달력, 집=평면도, 저축=모눈+상승선
GROUNDS = [("blueprint", r"월세|전세|집|청약|주택|아파트"), ("calendar", r"월급|최저임금|시급|연금|주휴"),
           ("graph", r"적금|저축|금리|투자|이자|목돈"), ("ledger", r".")]
CTX: dict = {"palette": "돈노랑", "ground": "ledger"}


def configure(script: dict) -> dict:
    """영상마다 팔레트와 바탕을 정한다. 팔레트는 업로드 기록 수로 돌리고, 바탕은 대본 주제로 고른다."""
    text = " ".join(c.get("narration", "") for c in script.get("clips", [])) + script.get("title", "")
    try:
        n = len(json.loads(Path(config.HISTORY_FILE).read_text(encoding="utf-8")))
    except Exception:
        n = sum(map(ord, script.get("title", "")))
    names = list(PALETTES)
    forced = script.get("palette") or os.getenv("VIDEO_PALETTE")
    CTX["palette"] = forced if forced in PALETTES else names[n % len(names)]
    CTX["ground"] = next(g for g, rx in GROUNDS if re.search(rx, text))
    return CTX


def field(idx: int):
    acts = PALETTES[CTX["palette"]]
    return acts[min(idx, len(acts) - 1)]


def _lum(c) -> float:
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def draw_ground(img: Image.Image, ink, kind: str, alpha: int = 34) -> None:
    """바탕 무늬: 잉크색 10~16% 가는 선."""
    w, h = img.size
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    col = tuple(ink) + (alpha,)
    if kind == "ledger":
        for y in range(80, h, 110):
            d.line([(0, y), (w, y)], fill=col, width=3)
        d.line([(w - 260, 0), (w - 260, h)], fill=col, width=3)
        d.line([(w - 250, 0), (w - 250, h)], fill=col, width=3)
    elif kind == "calendar":
        cw = w / 7
        for k in range(1, 7):
            d.line([(k * cw, 0), (k * cw, h)], fill=col, width=3)
        for y in range(60, h, 190):
            d.line([(0, y), (w, y)], fill=col, width=3)
    elif kind == "graph":
        for x in range(0, w, 70):
            d.line([(x, 0), (x, h)], fill=col, width=2)
        for y in range(0, h, 70):
            d.line([(0, y), (w, y)], fill=col, width=2)
        pts = [(x, h * 0.85 - (x / w) * h * 0.55 - 60 * math.sin(x / 90)) for x in range(0, w + 40, 40)]
        d.line(pts, fill=tuple(ink) + (alpha * 2,), width=8)
    else:  # blueprint
        for (x0, y0, x1, y1) in [(80, 120, 620, 700), (620, 120, 1160, 520), (620, 520, 1160, 1100),
                                 (80, 700, 620, 1400), (80, 1400, 1160, 1900)]:
            d.rectangle([x0, y0, x1, y1], outline=col, width=5)
        for (x, y) in [(350, 700), (890, 520), (620, 900)]:
            d.arc([x - 70, y - 70, x + 70, y + 70], 0, 90, fill=col, width=4)
    img.alpha_composite(layer)




WHITE, BLACK = (255, 255, 255), (0, 0, 0)
YELLOW, RED, INK = (255, 221, 0), (229, 36, 33), (17, 17, 17)
MINT = (0, 240, 170)

# 스타일별 색: 패널 강조, 자막(기본, 강조, 외곽선, 외곽선 색), 떠다니는 아이콘 수
THEME = {
    "burst": {"panel_hi": YELLOW, "cap": (WHITE, YELLOW, True, BLACK), "floaters": 6},
    "paper": {"panel_hi": YELLOW, "cap": (INK, RED, True, WHITE), "floaters": 2},
    "chat": {"panel_hi": YELLOW, "cap": (INK, RED, False, None), "floaters": 0},
    "neon": {"panel_hi": MINT, "cap": (WHITE, MINT, True, BLACK), "floaters": 0},
    "flat": {"panel_hi": YELLOW, "cap": None, "floaters": 0},  # 자막색은 막마다 field()에서
}


def pick_style(script: dict) -> str:
    s = (script.get("style") or os.getenv("VIDEO_STYLE") or "").strip().lower()
    if s in STYLES:
        return s
    try:
        n = len(json.loads(Path(config.HISTORY_FILE).read_text(encoding="utf-8")))
    except Exception:
        n = sum(map(ord, script.get("title", "")))
    return STYLES[n % len(STYLES)]


# ================================================================ 배경 이미지 (1240x2000, 편집기가 천천히 스크롤)
def background_image(style: str, dest: Path, seed: int) -> Path | None:
    if style == "burst":
        return None  # 기존 그라데이션 그대로
    w, h = 1240, 2000
    rng = np.random.default_rng(seed)
    if style == "flat":  # seed = 클립(막) 번호
        ground, ink, _ = field(seed)
        img = Image.new("RGBA", (w, h), tuple(ground) + (255,))
        draw_ground(img, ink, CTX["ground"], 30 if _lum(ground) < 90 else 38)
        img.convert("RGB").save(dest)
        return dest
    if style == "paper":
        img = Image.new("RGB", (w, h), (250, 244, 228))
        d = ImageDraw.Draw(img)
        for y in range(60, h, 92):
            d.line([(0, y), (w, y)], fill=(196, 214, 236), width=4)
        d.line([(170, 0), (170, h)], fill=(238, 150, 150), width=5)
        noise = (rng.normal(0, 5, (h, w, 1)) * np.ones((1, 1, 3)))
        img = Image.fromarray(np.clip(np.asarray(img, dtype=float) + noise, 0, 255).astype("uint8"))
    elif style == "chat":
        img = Image.new("RGB", (w, h), (174, 197, 217))
        d = ImageDraw.Draw(img)
        for y in range(40, h, 120):
            for x in range(40 + (y // 120 % 2) * 60, w, 120):
                d.ellipse([x - 6, y - 6, x + 6, y + 6], fill=(186, 207, 225))
    else:  # neon
        a = np.zeros((h, w, 3))
        a[:] = (10, 10, 24)
        yy, xx = np.mgrid[0:h, 0:w]
        for cy, cx, col in [(500, 300, (120, 40, 200)), (1300, 950, (0, 140, 120))]:
            g = np.exp(-((yy - cy) ** 2 + (xx - cx) ** 2) / (2 * 380 ** 2))[..., None]
            a += g * np.array(col) * 0.55
        img = Image.fromarray(np.clip(a, 0, 255).astype("uint8"))
        d = ImageDraw.Draw(img)
        for x in range(0, w, 90):
            d.line([(x, 0), (x, h)], fill=(38, 38, 78), width=2)
        for y in range(0, h, 90):
            d.line([(0, y), (w, y)], fill=(38, 38, 78), width=2)
    img.save(dest)
    return dest


# ================================================================ 카드
def card(style: str, lines: list[str], size: int, tw: float, draw_rich, font, idx: int = 0) -> Image.Image:
    """style별 핵심 카드. burst는 video_editor.render_card가 그린다."""
    if style == "flat":  # 상자 없이 면 위에 큰 글씨, 읽는 숫자만 강조색
        _, ink, acc = field(idx)
        big = int(size * 1.25)
        img = Image.new("RGBA", (int(tw * 1.25 + 120), int(big * 1.05 * len(lines) + 80)), (0, 0, 0, 0))
        draw_rich(ImageDraw.Draw(img), lines, big, img.height / 2, ink, acc, 0, None, 1.02, canvas_w=img.width)
        return img
    cw, ch = int(tw + 140), int(size * 1.18 * len(lines) + 110)
    pad = 50
    img = Image.new("RGBA", (cw + 2 * pad, ch + 2 * pad + (60 if style == "chat" else 0)), (0, 0, 0, 0))
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    if style == "paper":
        ImageDraw.Draw(sh).rectangle([pad + 10, pad + 22, pad + cw + 10, pad + ch + 22], fill=(0, 0, 0, 90))
        img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(12)))
        d = ImageDraw.Draw(img)
        d.rectangle([pad, pad, pad + cw, pad + ch], fill=(255, 233, 120, 255))
        d.polygon([(pad + cw - 60, pad + ch), (pad + cw, pad + ch - 60), (pad + cw, pad + ch)], fill=(232, 205, 90, 255))
        tape_w = min(260, cw // 2)
        d.rectangle([pad + cw / 2 - tape_w / 2, pad - 26, pad + cw / 2 + tape_w / 2, pad + 30], fill=(255, 255, 255, 150))
        draw_rich(d, lines, size, pad + ch / 2 + 6, INK, RED, 0, None, 1.18, canvas_w=img.width)
        return img.rotate(-2.5, resample=Image.BICUBIC, expand=True)
    if style == "chat":
        ImageDraw.Draw(sh).rounded_rectangle([pad, pad + 12, pad + cw, pad + ch + 12], 56, fill=(0, 0, 0, 70))
        img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(12)))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([pad, pad, pad + cw, pad + ch], 56, fill=WHITE + (255,))
        # 아래 왼쪽(동전이 쪽)으로 꼬리
        d.polygon([(pad + 70, pad + ch - 10), (pad + 160, pad + ch - 10), (pad + 30, pad + ch + 70)], fill=WHITE + (255,))
        draw_rich(d, lines, size, pad + ch / 2 + 6, INK, RED, 0, None, 1.18, canvas_w=img.width)
        return img
    # neon
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(glow).rounded_rectangle([pad, pad, pad + cw, pad + ch], 40, outline=MINT + (255,), width=18)
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(16)))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([pad, pad, pad + cw, pad + ch], 40, fill=(16, 16, 34, 240), outline=MINT + (255,), width=7)
    draw_rich(d, lines, size, pad + ch / 2 + 6, WHITE, MINT, 0, None, 1.18, canvas_w=img.width)
    return img


def caption_bubble(img: Image.Image) -> Image.Image:
    """chat 스타일: 자막을 노란 '내 말풍선'에 넣는다."""
    padx, pady = 40, 14
    out = Image.new("RGBA", (img.width + 2 * padx + 30, img.height + 2 * pady), (0, 0, 0, 0))
    d = ImageDraw.Draw(out)
    d.rounded_rectangle([0, 0, img.width + 2 * padx, out.height - 1], 44, fill=(255, 229, 0, 255))
    d.polygon([(img.width + 2 * padx - 30, out.height - 50), (img.width + 2 * padx + 28, out.height - 8),
               (img.width + 2 * padx - 60, out.height - 18)], fill=(255, 229, 0, 255))
    out.alpha_composite(img, (padx, pady))
    return out


# ================================================================ 동전이 (채널 캐릭터)
_MASCOT: dict = {}


def mascot(size: int, mouth_open: bool, blink: bool) -> Image.Image:
    key = (size, mouth_open, blink)
    if key in _MASCOT:
        return _MASCOT[key]
    S = 600  # 크게 그린 뒤 줄여서 계단 현상 제거
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    sh = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(sh).ellipse([90, 130, 530, 570], fill=(0, 0, 0, 110))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(18)))
    d = ImageDraw.Draw(img)
    cx, cy, r = 300, 300, 225
    # 팔
    d.line([(cx - r + 20, cy + 60), (cx - r - 40, cy + 10)], fill=(200, 140, 0), width=26)
    d.line([(cx + r - 20, cy + 60), (cx + r + 40, cy + 0)], fill=(200, 140, 0), width=26)
    d.ellipse([cx - r - 70, cy - 20, cx - r - 15, cy + 35], fill=(255, 205, 50), outline=(200, 140, 0), width=8)
    d.ellipse([cx + r + 15, cy - 30, cx + r + 70, cy + 25], fill=(255, 205, 50), outline=(200, 140, 0), width=8)
    # 몸통(동전)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 200, 40), outline=(196, 132, 0), width=18)
    d.ellipse([cx - r + 34, cy - r + 34, cx + r - 34, cy + r - 34], outline=(236, 170, 20), width=8)
    for k in range(48):  # 동전 테두리 톱니
        ang = 2 * math.pi * k / 48
        d.line([(cx + (r - 14) * math.cos(ang), cy + (r - 14) * math.sin(ang)),
                (cx + (r + 2) * math.cos(ang), cy + (r + 2) * math.sin(ang))], fill=(176, 112, 0), width=6)
    shine = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(shine).ellipse([cx - 160, cy - 190, cx - 40, cy - 110], fill=(255, 255, 255, 120))
    img.alpha_composite(shine.filter(ImageFilter.GaussianBlur(6)))
    d = ImageDraw.Draw(img)
    # 눈
    for ex in (cx - 72, cx + 72):
        ey = cy - 30
        if blink:
            d.arc([ex - 34, ey - 20, ex + 34, ey + 24], 200, 340, fill=(60, 30, 0), width=10)
        else:
            d.ellipse([ex - 34, ey - 44, ex + 34, ey + 44], fill=WHITE, outline=(60, 30, 0), width=6)
            d.ellipse([ex - 16, ey - 12, ex + 22, ey + 30], fill=(25, 20, 20))
            d.ellipse([ex - 4, ey - 6, ex + 10, ey + 8], fill=WHITE)
    # 볼
    blush = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    bd = ImageDraw.Draw(blush)
    for bx in (cx - 130, cx + 130):
        bd.ellipse([bx - 36, cy + 22, bx + 36, cy + 58], fill=(255, 110, 110, 140))
    img.alpha_composite(blush.filter(ImageFilter.GaussianBlur(4)))
    d = ImageDraw.Draw(img)
    # 입
    if mouth_open:
        d.ellipse([cx - 42, cy + 40, cx + 42, cy + 120], fill=(120, 20, 30), outline=(60, 30, 0), width=6)
        d.ellipse([cx - 26, cy + 82, cx + 26, cy + 116], fill=(255, 120, 130))
    else:
        d.arc([cx - 46, cy + 20, cx + 46, cy + 90], 20, 160, fill=(60, 30, 0), width=10)
    out = img.resize((size, size), Image.LANCZOS)
    _MASCOT[key] = out
    return out


def mouth_open_at(tt: float, words_abs: list[tuple[float, float]], fps: int) -> bool:
    """말하는 단어 구간 안이면 3프레임마다 입을 여닫는다."""
    for s, e in words_abs:
        if s <= tt < e:
            return int((tt - s) * fps / 3) % 2 == 0
        if s > tt:
            break
    return False


def blink_at(tt: float) -> bool:
    return (tt % 3.1) < 0.12
