"""4단계: 1080x1920 세로 쇼츠 편집 (프레임 단위 애니메이션).

레이아웃
  0~600px    검은 상단 패널: 2줄 대형 제목(**강조**는 노랑)  ← 탐색 화면에서 제목이 크게 보이게
  600~612px  빨강 진행바 (끝까지 보게 만드는 장치)
  612~1920px 배경 영상/그라데이션 + 중앙 '핵심 카드'(팝 애니메이션) + 말과 싱크되는 구절 자막
  마지막 클립: '댓글로 알려주세요' 펄스 버튼

PIL로 투명 오버레이 프레임을 그려 ffmpeg에 파이프로 넘기고, 배경·진행바·오디오와 한 번에 합성한다.
"""
from __future__ import annotations

import math
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

import config
import sound_design
import styles

W, H, FPS = config.WIDTH, config.HEIGHT, config.FPS
PANEL_H = 600
BAR_H = 12
MEDIA_Y = PANEL_H + BAR_H
MEDIA_H = H - MEDIA_Y
CARD_CY = 930
CAPTION_CY = 1335
CTA_CY = 1475

WHITE, BLACK = (255, 255, 255), (0, 0, 0)
YELLOW, RED = (255, 221, 0), (229, 36, 33)
INK = (17, 17, 17)


_FONT_CACHE: dict[int, ImageFont.FreeTypeFont] = {}


def _font(size: int) -> ImageFont.FreeTypeFont:
    if not config.FONT_PATH:
        raise RuntimeError("한글 굵은 폰트를 찾지 못했습니다. FONT_PATH 또는 assets/fonts/ 에 폰트를 넣으세요.")
    if size not in _FONT_CACHE:
        f = ImageFont.truetype(config.FONT_PATH, size)
        try:  # 가변 폰트면 굵기 축을 FONT_WEIGHT로
            axes = f.get_variation_axes()
            f.set_variation_by_axes([config.FONT_WEIGHT if a.get("name") in (b"Weight", "Weight")
                                     else a["default"] for a in axes])
        except Exception:
            pass  # 일반 폰트
        _FONT_CACHE[size] = f
    return _FONT_CACHE[size]


def _segments(line: str) -> list[tuple[str, bool]]:
    """'월세 **15%** 공제' → [('월세 ', F), ('15%', T), (' 공제', F)]"""
    parts = re.split(r"(\*\*.+?\*\*)", line)
    return [(p[2:-2], True) if p.startswith("**") else (p, False) for p in parts if p]


def _plain(line: str) -> str:
    return line.replace("**", "")


def _lines(text: str, max_lines: int = 2) -> list[str]:
    return [l.strip() for l in text.replace("\\n", "\n").split("\n") if l.strip()][:max_lines]


def _fit(lines: list[str], start: int, max_w: int, min_size: int = 44) -> int:
    probe = ImageDraw.Draw(Image.new("L", (1, 1)))
    size = start
    while size > min_size and any(probe.textlength(_plain(l), font=_font(size)) > max_w for l in lines):
        size -= 4
    return size


def _draw_rich(draw, lines, size, cy, base, hi, stroke, stroke_fill, spacing=1.2, canvas_w=W):
    f = _font(size)
    lh = int(size * spacing)
    y = cy - lh * len(lines) / 2 + (lh - size) / 2 - size * 0.08
    for line in lines:
        segs = _segments(line)
        x = (canvas_w - sum(draw.textlength(t, font=f) for t, _ in segs)) / 2
        for text, is_hi in segs:
            draw.text((x, y), text, font=f, fill=hi if is_hi else base, stroke_width=stroke, stroke_fill=stroke_fill)
            x += draw.textlength(text, font=f)
        y += lh


# ================================================================ 정적 레이어
def render_panel(banner: str, hi=YELLOW) -> Image.Image:
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, PANEL_H], fill=(10, 10, 12, 255))
    top = 175  # 쇼츠 상단 UI(검색·메뉴 아이콘) 아래부터
    if config.CHANNEL_TAG:
        f = _font(34)
        tw = d.textlength(config.CHANNEL_TAG, font=f)
        d.rounded_rectangle([(W - tw) / 2 - 22, top - 20, (W + tw) / 2 + 22, top + 30], 25, fill=RED)
        d.text(((W - tw) / 2, top - 15), config.CHANNEL_TAG, font=f, fill=WHITE)
        top += 50
    lines = _lines(banner)
    size = _fit(lines, 124, W - 110)
    _draw_rich(d, lines, size, (top + PANEL_H - 30) / 2 + 10, WHITE, hi, max(4, size // 22), BLACK, 1.22)
    return img


def render_card(text: str, style: str = "burst", idx: int = 0) -> Image.Image:
    """흰 카드 + 큰 글씨(**강조**는 빨강). 그림자 포함 RGBA. 다른 스타일은 styles.card."""
    lines = _lines(text, 3)  # 비교 카드(신용 1·2등 + 체크 1등)는 3줄
    size = _fit(lines, 150, 760, 60)
    probe = ImageDraw.Draw(Image.new("L", (1, 1)))
    tw = max(probe.textlength(_plain(l), font=_font(size)) for l in lines)
    if style != "burst":
        return styles.card(style, lines, size, tw, _draw_rich, _font, idx)
    cw, ch = int(tw + 140), int(size * 1.18 * len(lines) + 110)
    pad = 40
    img = Image.new("RGBA", (cw + 2 * pad, ch + 2 * pad), (0, 0, 0, 0))
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([pad, pad + 16, pad + cw, pad + ch + 16], 44, fill=(0, 0, 0, 150))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(14)))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([pad, pad, pad + cw, pad + ch], 44, fill=WHITE + (255,))
    d.rounded_rectangle([pad, pad, pad + cw, pad + 18], 9, fill=RED + (255,))  # 상단 빨강 띠
    _draw_rich(d, lines, size, pad + ch / 2 + 6, INK, RED, 0, None, 1.18, canvas_w=img.width)
    return img


_NUMERIC = re.compile(r"\d[\d,.]*\s*(?:%|(?:천만|백만|만|억|천)\s*원|천만|백만|만|억|천|원|배|개|년|월|일|시간|분|초)?")


def render_caption(text: str, style: str = "burst", idx: int = 0) -> Image.Image:
    """자막: 흰 글씨 + 굵은 검정 외곽선. **표시** 구간(지금 읽는 단어)은 노랑.
    표시가 없으면 숫자 구간을 노랑으로."""
    if "**" in text:
        marked, text = text, text.replace("**", "")
    else:
        marked = _NUMERIC.sub(lambda m: f"**{m.group(0)}**", text)
    if style == "flat":
        _, base, hi = styles.field(idx)
        use_stroke, stroke_col = False, None
    else:
        base, hi, use_stroke, stroke_col = styles.THEME[style]["cap"]
    size = _fit([text], 116 if style != "chat" else 96, 900 if style != "chat" else 760, 56)
    stroke = max(8, size // 9) if use_stroke else 0
    probe = ImageDraw.Draw(Image.new("L", (1, 1)))
    tw = probe.textlength(text, font=_font(size))
    img = Image.new("RGBA", (int(tw + 2 * stroke + 20), int(size * 1.45)), (0, 0, 0, 0))
    _draw_rich(ImageDraw.Draw(img), [marked], size, img.height / 2 + 4, base, hi, stroke, stroke_col,
               canvas_w=img.width)
    return styles.caption_bubble(img) if style == "chat" else img


def render_cta(text: str = "댓글로 알려주세요 ▼") -> Image.Image:
    f = _font(66)
    probe = ImageDraw.Draw(Image.new("L", (1, 1)))
    tw = probe.textlength(text, font=f)
    img = Image.new("RGBA", (int(tw + 110), 122), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, img.width - 1, 121], 61, fill=RED + (255,), outline=WHITE + (255,), width=5)
    d.text((55, 20), text, font=f, fill=WHITE)
    return img


# ================================================================ 타이밍
def align_punctuation(words: list[tuple[float, float, str]], text: str) -> list[tuple[float, float, str]]:
    """TTS 단어 경계에는 문장부호가 빠져 있으므로 원문 어절에 맞춰 되살린다."""
    tokens = text.split()
    out, j = [], 0
    for s, e, w in words:
        core = re.sub(r"[^\w%]", "", w)
        k = j
        while k < len(tokens) and not re.sub(r"[^\w%]", "", tokens[k]).startswith(core[:2] or core):
            k += 1
        if k < len(tokens):
            out.append((s, e, tokens[k]))
            j = k + 1
        else:
            out.append((s, e, w))
    return out


def phrases_from_words(words: list[tuple[float, float, str]], clip_end: float, max_chars: int = 9):
    """단어 → 화면용 구절 [(start, end, text)]. 문장부호에서 끊고, 다음 구절 시작까지 유지."""
    # 1) 문장부호로 문장을 나누고  2) 문장마다 구절 수를 정해 글자 수가 고르게 나눈다
    sentences, cur = [], []
    for w in words:
        cur.append(w)
        if w[2][-1:] in ".,?!":
            sentences.append(cur)
            cur = []
    if cur:
        sentences.append(cur)
    groups = []
    for sent in sentences:
        chars = sum(len(x[2]) for x in sent)
        n = max(1, math.ceil(chars / max_chars))
        per = chars / n
        g, acc = [], 0
        for w in sent:
            if g and acc + len(w[2]) / 2 > per:  # 이 단어 절반 이상이 넘치면 다음 구절로
                groups.append(g)
                g, acc = [], 0
            g.append(w)
            acc += len(w[2])
        if g:
            groups.append(g)
    out = []
    for k, g in enumerate(groups):
        start = g[0][0]
        end = groups[k + 1][0][0] if k + 1 < len(groups) else clip_end
        text = " ".join(x[2] for x in g).rstrip(".,")  # 물음표·느낌표는 남긴다
        out.append((start, end, text))
    return out


_NUM_WORD = re.compile(r"^\d[\d,.]*(?:천만|백만|만|억|천)?$")


# 자막을 끊으면 안 되는 자리 (한국어 어절 규칙)
_GLUE_NEXT = {"안", "못", "잘", "더", "꼭", "다", "딱", "제일", "가장", "최대", "최소", "총", "연", "월", "매년", "매달",
              "매월", "한", "두", "세", "네", "약", "그냥", "아직", "이", "그", "저", "이거", "그거", "요즘", "만"}
_NO_START = re.compile(r"^(이상|이하|미만|초과|만큼|정도|때|수|것|거야|거든|뿐|중|동안|전에|후에|이후|이전|돼|줘|해줘|있어|없어|했어|되고|되면|돈|법|사람)")
_NUMISH = re.compile(r"^\d[\d,.]*(?:천만|백만|만|억|천)?$")


def _glued(cur: str, nxt: str) -> bool:
    """cur 다음에서 자막을 끊으면 문장이 어색해지면 True."""
    if cur[-1:] in ".,?!":
        return False
    core = cur.strip()
    if core in _GLUE_NEXT:
        return True
    if _NUMISH.match(core) and nxt[:1].isdigit():  # 2억 + 4천만 원
        return True
    return bool(_NO_START.match(nxt))


def caption_steps(words: list[tuple[float, float, str]], clip_end: float, max_chars: int = 9):
    """단어 → 노래방식 자막 단계 [(start, end, text, marked, phrase_start)].
    한 화면에 1~2어절만 띄우고, 지금 읽는 어절만 노랑으로 강조한다. '100만 원'처럼 숫자+단위는 붙여 둔다."""
    sentences, cur = [], []
    for w in words:
        cur.append(w)
        if w[2][-1:] in ".,?!":
            sentences.append(cur)
            cur = []
    if cur:
        sentences.append(cur)
    groups = []
    for sent in sentences:
        units = []  # (start, end, text)
        for w in sent:
            if units and _NUM_WORD.match(units[-1][2]) and re.match(r"^(원|명|개|배|살|세)", w[2]):
                units[-1] = (units[-1][0], w[1], units[-1][2] + " " + w[2])
            else:
                units.append(w)
        g = []
        for k, u in enumerate(units):
            g.append(u)
            nxt = units[k + 1] if k + 1 < len(units) else None
            if nxt is None:
                break
            n = sum(len(x[2].replace(" ", "")) for x in g)
            nn = len(nxt[2].replace(" ", ""))
            tail = k + 2 == len(units) and len(re.sub(r"[.,?!]", "", nxt[2])) <= 4 and n + nn <= 14
            if n >= 14 or (not tail and not _glued(u[2], nxt[2]) and (n + nn > max_chars or len(g) >= 3)):
                groups.append(g)
                g = []
        if g:
            groups.append(g)
    steps = []
    for gi, g in enumerate(groups):
        clean = [u[2].rstrip(".,") for u in g]
        text = " ".join(clean)
        nxt = groups[gi + 1][0][0] if gi + 1 < len(groups) else clip_end
        for k, u in enumerate(g):
            end = g[k + 1][0] if k + 1 < len(g) else nxt
            marked = " ".join(f"**{c}**" if j == k else c for j, c in enumerate(clean))
            steps.append((u[0], end, text, marked, g[0][0]))
    return steps


def card_time(card: str, words: list[tuple[float, float, str]], clip_dur: float) -> float:
    """카드가 튀어나올 시점(클립 기준 초): 카드의 강조어가 실제로 읽히는 순간. 못 찾으면 0."""
    m = re.search(r"\*\*(.+?)\*\*", card)
    hi = (m.group(1) if m else _plain(card)).replace(" ", "")
    num = re.search(r"\d[\d,.]*", hi)
    key = num.group(0) if num else hi[:2]
    for s, _, w in words:
        if key and key in w.replace(" ", "") and s < clip_dur - 1.0:
            return max(0.0, s - 0.08)
    return 0.0


def _ease_out_back(p: float) -> float:
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (p - 1) ** 3 + c1 * (p - 1) ** 2


def _scaled(img: Image.Image, s: float) -> Image.Image:
    if abs(s - 1) < 0.01:
        return img
    return img.resize((max(1, int(img.width * s)), max(1, int(img.height * s))), Image.BILINEAR)


def _paste_center(canvas: Image.Image, img: Image.Image, cx: float, cy: float) -> None:
    x, y = int(cx - img.width / 2), int(cy - img.height / 2)
    if x < 0 or y < 0:  # alpha_composite는 음수 좌표를 못 받으므로 잘라서 붙인다
        img = img.crop((max(0, -x), max(0, -y), img.width, img.height))
        x, y = max(0, x), max(0, y)
    canvas.alpha_composite(img, (x, y))


# ================================================================ 아이콘 (컬러 이모지)
_EMOJI_FONTS = [r"C:\Windows\Fonts\seguiemj.ttf", "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf",
                "/System/Library/Fonts/Apple Color Emoji.ttc"]
_ICON_RULES = [  # 아이콘이 대본에 없을 때 카드·나레이션 단어로 고른다
    ("결혼|혼인|신혼|부부|웨딩", "💍"), ("교통|버스|지하철|K-패스|출퇴근", "🚌"), ("적금|저축|예금|목돈", "🐷"),
    ("월세|전세|집|주택|청약|아파트|부동산", "🏠"), ("세금|공제|연말정산|환급|국세청", "🧾"), ("카드|결제", "💳"),
    ("시간|기간|년|버틸", "⏳"), ("AI|인공지능|챗GPT|자동", "🤖"), ("커피|카페", "☕"), ("오픈런|줄|핫플", "🔥"),
    ("\?", "🤔"), ("원|%|돈|만|억", "💰"),
]


def _emoji_font(size: int):
    for path in _EMOJI_FONTS:
        if Path(path).exists():
            try:
                # 비트맵 이모지 폰트(Noto/Apple)는 고정 크기만 지원 → 109로 그린 뒤 확대
                return ImageFont.truetype(path, size), size
            except OSError:
                return ImageFont.truetype(path, 109), 109
    return None, 0


_icon_cache: dict = {}


def render_icon(emoji: str, size: int) -> Image.Image | None:
    key = (emoji, size)
    if key in _icon_cache:
        return _icon_cache[key]
    f, drawn = _emoji_font(min(size, 400))
    if f is None:
        return None
    pad = int(drawn * 0.3)
    img = Image.new("RGBA", (drawn + 2 * pad, int(drawn * 1.3) + 2 * pad), (0, 0, 0, 0))
    try:
        ImageDraw.Draw(img).text((pad, pad), emoji, font=f, embedded_color=True)
    except Exception:
        return None
    bbox = img.getbbox()
    if not bbox:
        return None
    img = img.crop(bbox)
    scale = size / max(img.size)
    img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))), Image.LANCZOS)
    # 은은한 그림자
    sh = Image.new("RGBA", (img.width + 40, img.height + 40), (0, 0, 0, 0))
    sh.alpha_composite(Image.merge("RGBA", (*[Image.new("L", img.size, 0)] * 3, img.getchannel("A").point(lambda a: a * 0.45))), (26, 30))
    sh = sh.filter(ImageFilter.GaussianBlur(10))
    sh.alpha_composite(img, (20, 20))
    _icon_cache[key] = sh
    return sh


def clip_icons(clip: dict) -> list[str]:
    icons = [ch for ch in re.findall(r"[^\w\s.,!?~%*()\[\]'\"-]", clip.get("icons", "") or "") if ord(ch) > 0x2000]
    if icons:
        return icons[:3]
    text = _plain(clip.get("card", "")) + " " + clip.get("narration", "")
    out = [e for pat, e in _ICON_RULES if re.search(pat, text)]
    return (out or ["💰"])[:3]


# 떠다니는 아이콘 자리: 카드·자막을 피한 가장자리 (x, y, 크기, 위상)
_FLOAT_SLOTS = [(105, 720, 150, 0.0), (975, 790, 170, 1.3), (90, 1215, 140, 2.1),
                (990, 1180, 150, 3.4), (150, 1690, 190, 4.2), (935, 1730, 170, 5.0)]


# ================================================================ ffmpeg
def _run(args: list[str], log: Path) -> None:
    cmd = [config.FFMPEG, "-hide_banner", "-y", *args]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    with open(log, "a", encoding="utf-8") as fh:
        fh.write(" ".join(cmd) + "\n" + proc.stderr[-3000:] + "\n\n")
    if proc.returncode:
        raise RuntimeError(f"ffmpeg 실패 (로그: {log}): {proc.stderr.strip()[-600:]}")


def render_sunburst(dest: Path, size: int = 1500, rays: int = 22) -> Path:
    """카드 뒤에서 도는 방사형 빛줄기 (가장자리로 갈수록 투명)."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c, r = size / 2, size * 0.75
    for k in range(rays):
        a0 = 2 * math.pi * k / rays
        a1 = a0 + math.pi / rays
        d.polygon([(c, c), (c + r * math.cos(a0), c + r * math.sin(a0)), (c + r * math.cos(a1), c + r * math.sin(a1))],
                  fill=(255, 255, 255, 34))
    mask = Image.radial_gradient("L").resize((size, size))  # 중앙 0 → 가장자리 255
    alpha = Image.eval(mask, lambda v: max(0, 255 - int(v * 1.25)))
    img.putalpha(Image.composite(img.getchannel("A"), Image.new("L", img.size, 0), alpha))
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse([c - 330, c - 330, c + 330, c + 330], fill=(255, 210, 90, 70))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(90)))
    img.save(dest)
    return dest


def build_background(backgrounds: list[dict], durations: list[float], work: Path, style: str = "burst") -> Path:
    """클립별 배경(1080x1308)을 이어붙인 bg.mp4.
    이미지: 천천히 이동 + 카드 뒤 회전 빛줄기 / 영상: 크롭 + 살짝 어둡게."""
    segs = []
    burst = render_sunburst(work / "sunburst.png")
    bs = 1500
    for i, (bg, dur) in enumerate(zip(backgrounds, durations)):
        seg = work / f"bg_seg_{i}.mp4"
        if bg["type"] == "video":
            args = ["-stream_loop", "-1", "-i", str(bg["path"]), "-t", f"{dur:.3f}", "-vf",
                    f"scale={W}:{MEDIA_H}:force_original_aspect_ratio=increase,crop={W}:{MEDIA_H},"
                    f"eq=brightness=-0.08:saturation=1.1,setsar=1,fps={FPS},format=yuv420p"]
        elif style != "burst":  # 스타일 배경: 빛줄기 없이 천천히 이동
            src = styles.background_image(style, work / f"style_bg_{i}.png", seed=i) or bg["path"]
            args = ["-loop", "1", "-framerate", str(FPS), "-i", str(src), "-t", f"{dur:.3f}", "-vf",
                    f"scale=1240:-2,crop={W}:{MEDIA_H}:x='80+40*sin(t*0.7)':y='min(ih-{MEDIA_H},40+t*30)',"
                    f"setsar=1,fps={FPS},format=yuv420p"]
        else:
            direction = 1 if i % 2 == 0 else -1
            args = ["-loop", "1", "-framerate", str(FPS), "-i", str(bg["path"]),
                    "-loop", "1", "-framerate", str(FPS), "-i", str(burst), "-t", f"{dur:.3f}",
                    "-filter_complex",
                    f"[0:v]scale=1240:-2,crop={W}:{MEDIA_H}:x='80+60*sin(t*0.9)':y='min(ih-{MEDIA_H},60+t*45)',"
                    f"setsar=1[b];"
                    f"[1:v]format=rgba,rotate=a='{direction}*t*0.35':ow={bs}:oh={bs}:c=none[r];"
                    f"[b][r]overlay=x=(W-w)/2:y={CARD_CY - MEDIA_Y}-h/2:format=auto,fps={FPS},format=yuv420p"]
        _run([*args, "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-an", str(seg)], work / "ffmpeg.log")
        segs.append(seg)
    lst = work / "bg_list.txt"
    lst.write_text("".join(f"file '{s.as_posix()}'\n" for s in segs), encoding="utf-8")
    out = work / "bg.mp4"
    _run(["-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out)], work / "ffmpeg.log")
    return out


# ================================================================ 메인
def assemble(script: dict, voices: list[dict], backgrounds: list[dict], out_path: Path, work: Path,
             use_bgm: bool = True) -> dict:
    # --- 타임라인
    starts, t = [], 0.0
    for v in voices:
        starts.append(t)
        t += v["duration"] + config.CLIP_PAD
    total = t
    durations = [v["duration"] + config.CLIP_PAD for v in voices]
    clip_phr = []
    for i, v in enumerate(voices):
        ph = caption_steps(align_punctuation(v["words"], v.get("text", "")), durations[i])
        clip_phr.append([(starts[i] + s, starts[i] + e, txt, mk, starts[i] + ps) for s, e, txt, mk, ps in ph])
    card_t = [starts[i] + card_time(c["card"], v["words"], v["duration"])
              for i, (c, v) in enumerate(zip(script["clips"], voices))]
    # 첫 프레임에 돈 숫자가 보여야 스와이프를 막는다: 훅 카드는 0초부터 띄운다
    card_t[0] = starts[0]

    # --- 스타일 (영상마다 돌려 쓴다)
    style = styles.pick_style(script)
    styles.configure(script)
    theme = styles.THEME[style]
    # 채널 캐릭터 '동전이': chat은 카드 말풍선 아래, 나머지는 왼쪽 아래
    m_size, m_x, m_y = (300, 180, 1230) if style == "chat" else (380, 230, 1640)
    cta_cx = W / 2 if style == "chat" else 660
    cap_right = style == "chat"
    words_abs = sorted((starts[i] + s, starts[i] + e) for i, v in enumerate(voices) for s, e, _ in v["words"])

    # --- 정적 레이어
    panel = render_panel(script["banner"], theme["panel_hi"])
    cards = [render_card(c["card"], style, k) for k, c in enumerate(script["clips"])]
    captions = [[render_caption(mk, style, k) for _, _, _, mk, _ in ph] for k, ph in enumerate(clip_phr)]
    cta = render_cta()
    cta_sub = render_cta("구독하면 바뀔 때 알려드려요 ▼")  # 구독 이유를 같이 보여준다
    icons = [clip_icons(c) for c in script["clips"]]
    heroes = [render_icon(ic[0], 380) for ic in icons]
    slots = [sl for sl in _FLOAT_SLOTS if not (sl[0] < 320 and sl[1] > 1350)][:theme["floaters"]]
    floaters = [[(render_icon(ic[k % len(ic)], sz), x, y, ph) for k, (x, y, sz, ph) in enumerate(slots)]
                for ic in icons]
    last_q = clip_phr[-1][-1][4] if clip_phr[-1] else starts[-1]

    # --- 사운드: 음성 + BGM(덕킹) + 효과음
    events = [("impact", 0.0, 1.0)]
    for i, c in enumerate(script["clips"]):
        if i:
            events.append(("whoosh", max(0, starts[i] - 0.22), 0.8))
        events.append(("pop", card_t[i] + 0.06, 0.9))
        if re.search(r"\d.*(원|%)", _plain(c["card"])):
            events.append(("cash", card_t[i] + 0.14, 0.55))
        for k, (s, _, _, _, ps) in enumerate(clip_phr[i]):
            if k and abs(s - ps) < 1e-6:  # 새 구절이 뜰 때만
                events.append(("tick", s, 0.22))
    events.append(("ding", last_q, 0.75))
    audio = work / "final_audio.wav"
    snd = sound_design.mix(voices, starts, total, events, audio,
                           seed=sum(map(ord, script["title"])), use_bgm=use_bgm)

    # --- 배경
    bg = build_background(backgrounds, durations, work, style)

    # --- 오버레이 프레임을 파이프로
    out_path.parent.mkdir(parents=True, exist_ok=True)
    n_frames = int(math.ceil(total * FPS))
    cmd = [config.FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
           "-i", str(bg),
           "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}", "-framerate", str(FPS), "-i", "-",
           "-i", str(audio),
           "-filter_complex",
           f"[0:v]pad={W}:{H}:0:{MEDIA_Y}:black,"
           f"drawbox=x=0:y={PANEL_H}:w={W}:h={BAR_H}:color=0x2a2a2a:t=fill[b];"
           f"color=c=0xE52421:s={W}x{BAR_H}:r={FPS}:d={total:.3f}[pb];"
           f"[b][pb]overlay=x='-w+w*t/{total:.3f}':y={PANEL_H}:shortest=1[b2];"
           f"[b2][1:v]overlay=0:0:format=auto,format=yuv420p[v]",
           "-map", "[v]", "-map", "2:a", "-t", f"{total:.3f}",
           "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-r", str(FPS),
           "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out_path)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    last_key, top = None, None
    try:
        for f in range(n_frames):
            tt = f / FPS
            i = max(k for k in range(len(starts)) if starts[k] <= tt + 1e-6)
            local = tt - card_t[i]
            # 카드 팝: 강조어가 읽히는 순간부터 0.32초 동안 easeOutBack
            pc = 1.0 if i == 0 else min(1.0, max(0.0, (local - 0.06) / 0.32))
            card_step = round(pc * 10)
            # 훅 클립은 처음 0.45초 흔들림
            shake = (f % 4) if (i == 0 and 0 <= local < 0.45) else -1
            # 현재 구절과 팝 단계
            j = max([k for k, st in enumerate(clip_phr[i]) if st[0] <= tt + 1e-6], default=-1)
            pop = min(4, int((tt - clip_phr[i][j][4]) * FPS)) if j >= 0 else 0
            # 마지막 컷 내내: 구독 버튼 → 질문이 나오면 댓글 버튼과 번갈아
            cta_on = i == len(starts) - 1 and tt >= starts[i] + 0.6
            which = 1 if (cta_on and (tt < last_q or int((tt - last_q) / 1.2) % 2)) else 0
            pulse = round((math.sin((tt - starts[i]) * 7) + 1) * 2) if cta_on else -1
            # 강조어가 나오기 전 빈 가운데: 주제 아이콘이 튀어나와 통통 튄다
            hero_t = tt - starts[i]
            hero_step = -1 if (card_step > 0 or heroes[i] is None) else min(10, int(hero_t / 0.03))
            key = (i, card_step, shake, j, pop, pulse, which)
            if key != last_key:
                fr = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                if card_step > 0:
                    s = _ease_out_back(card_step / 10)
                    dx, dy = [(0, 0), (-14, 6), (12, -8), (-8, -4)][shake] if shake >= 0 else (0, 0)
                    _paste_center(fr, _scaled(cards[i], max(0.05, s)), W / 2 + dx, CARD_CY + dy)
                if j >= 0:
                    cap = _scaled(captions[i][j], 0.82 + 0.045 * pop)
                    _paste_center(fr, cap, W - 50 - cap.width / 2 if cap_right else W / 2, CAPTION_CY)
                if cta_on:
                    _paste_center(fr, _scaled(cta_sub if which else cta, 1 + 0.02 * pulse), cta_cx, CTA_CY)
                last_key, top = key, fr
            frame = panel.copy()
            for spr, x, y, ph in floaters[i]:
                if spr is not None:
                    _paste_center(frame, spr, x + 8 * math.sin(tt * 1.1 + ph), y + 16 * math.sin(tt * 1.7 + ph))
            if hero_step >= 0:
                hs = _ease_out_back(hero_step / 10) * (1 + 0.04 * math.sin(hero_t * 5))
                _paste_center(frame, _scaled(heroes[i], max(0.05, hs)), W / 2, CARD_CY - 10 * math.sin(hero_t * 4))
            # 동전이: 말할 때 입을 움직이고 가끔 눈을 깜빡인다 (카드·자막 아래 레이어)
            _paste_center(frame, styles.mascot(m_size, styles.mouth_open_at(tt, words_abs, FPS), styles.blink_at(tt)),
                          m_x, m_y + 8 * math.sin(tt * 3.2))
            frame.alpha_composite(top)
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
    except BrokenPipeError:
        pass
    err = proc.stderr.read().decode("utf-8", "replace")
    if proc.wait():
        raise RuntimeError(f"ffmpeg 합성 실패: {err.strip()[-800:]}")

    _run(["-ss", "0.6", "-i", str(out_path), "-frames:v", "1", str(out_path.with_name("preview.png"))],
         work / "ffmpeg.log")
    render_thumbnail(script, out_path.with_name("thumbnail.jpg"))
    print(f"[edit] 완성 {out_path} ({total:.2f}s, BGM: {snd['bgm'] or '없음'}, 효과음 {snd['sfx']}개)")
    return {"path": str(out_path), "duration": round(total, 2), "bgm": snd["bgm"], "sfx": snd["sfx"]}


# ================================================================ 썸네일 (Studio에 직접 올리는 1080x1920)
def render_thumbnail(script: dict, dest: Path) -> Path:
    """노란 빛줄기 배경 + 타깃 문구 + 아주 큰 금액 + 놀란 동전이.
    피드에서 작게 보여도 읽히게 글자는 3덩어리만 둔다."""
    banner = _lines(script["banner"])
    hook_card = _plain(script["clips"][0]["card"]).replace("\n", "\n")
    m = re.search(r"\*\*(.+?)\*\*", script["clips"][0]["card"]) or re.search(r"\*\*(.+?)\*\*", script["banner"])
    big = (m.group(1) if m else hook_card.split("\n")[-1]).strip()
    top = _plain(banner[0]) if banner else ""
    rest = _plain(banner[1]).replace(big, "").strip() if len(banner) > 1 else ""
    if not rest or rest == top or len(rest) <= 2:  # '최대' 같은 남은 꾸밈말만 있으면 행동 문구로
        said = " ".join(c["narration"] for c in script["clips"])
        rest = "받는 법" if re.search(r"공제|환급|돌려받|지원금|장려금|혜택|답례품", said) else "꼭 확인"
    ser = re.search(r"돈꿀팁 \d+편", script.get("title", ""))
    ov = script.get("thumb") or {}  # 대본이 썸네일 문구를 직접 정할 때(예: 광고 '최대' 금액 대신 실제 금액을 크게)
    top, big, rest = ov.get("top", top), ov.get("big", big), ov.get("rest", rest)

    styles.configure(script)
    g, ink, acc = styles.field(0)
    ray = tuple(min(255, int(v * 1.08 + 12)) for v in g) if styles._lum(g) < 200 else tuple(int(v * 0.93) for v in g)
    big_col = acc if abs(styles._lum(acc) - styles._lum(g)) > 60 else ink
    edge = BLACK if styles._lum(big_col) > 150 else WHITE
    img = Image.new("RGBA", (W, H), tuple(g) + (255,))
    burst = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(burst)
    cx, cy, r = W / 2, H * 0.46, 2000
    for k in range(24):
        a0 = 2 * math.pi * k / 24
        a1 = a0 + math.pi / 24
        d.polygon([(cx, cy), (cx + r * math.cos(a0), cy + r * math.sin(a0)), (cx + r * math.cos(a1), cy + r * math.sin(a1))],
                  fill=tuple(ray) + (255,))
    img.alpha_composite(burst)
    vign = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(vign).rectangle([0, 0, W, H], outline=tuple(int(v * 0.6) for v in g) + (150,), width=90)
    img.alpha_composite(vign.filter(ImageFilter.GaussianBlur(70)))
    d = ImageDraw.Draw(img)

    y = 250
    if config.SCRIPT_TONE == "hyung":
        tag = f"직장인 {ser.group(0)}" if ser else "직장인 필수"
    else:  # 시청자 다수 45~64세: '직장인' 대신 출생연도·5060 호명
        yr = re.search(r"\d{2,4}(?:~\d{2,4})?년대?생", script.get("title", ""))
        tag = yr.group(0) + " 필수" if yr else (ser.group(0).replace("직장인 ", "") if ser else "5060 필수")
    tag = ov.get("tag", tag)
    f = _font(64)
    tw = d.textlength(tag, font=f)
    d.rounded_rectangle([(W - tw) / 2 - 40, y - 46, (W + tw) / 2 + 40, y + 46], 46, fill=RED)
    d.text(((W - tw) / 2, y - 40), tag, font=f, fill=WHITE)

    size = _fit([top], 150, W - 120, 80)
    _draw_rich(d, [top], size, 470, WHITE, WHITE, max(10, size // 9), BLACK)
    size = _fit([big], 330, W - 80, 140)
    _draw_rich(d, [big], size, 760, big_col, big_col, max(18, size // 11), edge)
    _draw_rich(d, [big], size, 760, big_col, big_col, 0, None)
    f = _font(_fit([rest], 130, W - 260, 70))
    tw = d.textlength(rest, font=f)
    d.rounded_rectangle([(W - tw) / 2 - 50, 990, (W + tw) / 2 + 50, 990 + f.size * 1.45], 30, fill=(17, 17, 17))
    d.text(((W - tw) / 2, 990 + f.size * 0.16), rest, font=f, fill=YELLOW)

    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))  # 노란 배경에서 동전이가 묻히지 않게 흰 후광
    ImageDraw.Draw(glow).ellipse([W / 2 - 330, 1500 - 330, W / 2 + 410, 1500 + 330], fill=(255, 255, 255, 230))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(40)))
    mas = styles.mascot(620, True, False)
    _paste_center(img, mas, W / 2 + 40, 1500)
    img.convert("RGB").save(dest, quality=92)
    return dest
