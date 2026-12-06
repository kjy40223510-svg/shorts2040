"""채널 배너(2560x1440) 생성. 모든 기기에서 보이는 안전 영역은 가운데 1235x338."""
import math
from PIL import Image, ImageDraw, ImageFilter
import video_editor as ve

BW, BH = 2560, 1440
SAFE_W, SAFE_H = 1235, 338
out = Image.new("RGBA", (BW, BH))
# 빨강 그라디언트 + 선버스트 (영상과 같은 톤)
top, bot = (196, 22, 20), (120, 8, 10)
grad = Image.new("RGB", (1, BH))
for y in range(BH):
    t = y / BH
    grad.putpixel((0, y), tuple(int(a + (b - a) * t) for a, b in zip(top, bot)))
out.paste(grad.resize((BW, BH)), (0, 0))
rays = Image.new("L", (BW, BH), 0)
d = ImageDraw.Draw(rays)
cx, cy = BW / 2, BH / 2
for k in range(24):
    a0, a1 = 2 * math.pi * k / 24, 2 * math.pi * (k + 0.5) / 24
    R = 3000
    d.polygon([(cx, cy), (cx + R * math.cos(a0), cy + R * math.sin(a0)), (cx + R * math.cos(a1), cy + R * math.sin(a1))], fill=38)
out.paste((255, 200, 120), (0, 0), rays.filter(ImageFilter.GaussianBlur(6)))

# 가장자리 아이콘 (데스크톱·TV에서만 보이는 영역)
for emo, x, y, s in [("💰", 520, 560, 210), ("🧾", 2040, 560, 200), ("🏠", 330, 820, 170),
                     ("💳", 2230, 830, 180), ("📈", 560, 1080, 150), ("🏦", 2000, 1080, 150)]:
    ic = ve.render_icon(emo, s)
    if ic is not None:
        ve._paste_center(out, ic, x, y)

# 안전 영역 안: 문구
dr = ImageDraw.Draw(out)
x0, y0 = (BW - SAFE_W) / 2, (BH - SAFE_H) / 2
dr.rounded_rectangle([x0 - 10, y0 - 6, x0 + SAFE_W + 10, y0 + SAFE_H + 6], 40, fill=(12, 12, 14, 235))
ve._draw_rich(dr, ["모르면 손해 보는 **돈 꿀팁**"], 104, y0 + 125, ve.WHITE, ve.YELLOW, 0, None, 1.0, canvas_w=BW)
ve._draw_rich(dr, ["연말정산 · 세금 · 월급 · 청약, **20초** 만에 정리"], 56, y0 + 255, (230, 230, 230), ve.YELLOW, 0, None, 1.0, canvas_w=BW)
out.convert("RGB").save("assets/branding/banner.png", optimize=True)
print("saved")


# ---- 프로필 사진 (800x800, 원형으로 잘려 보임: 98px에서도 읽히게 글자 2줄만)
P = 800
pf = Image.new("RGB", (P, P), (200, 24, 22))
pr = Image.new("L", (P, P), 0)
d2 = ImageDraw.Draw(pr)
for k in range(16):
    a0, a1 = 2 * math.pi * k / 16, 2 * math.pi * (k + 0.5) / 16
    d2.polygon([(P / 2, P / 2), (P / 2 + 900 * math.cos(a0), P / 2 + 900 * math.sin(a0)),
                (P / 2 + 900 * math.cos(a1), P / 2 + 900 * math.sin(a1))], fill=45)
pf.paste((255, 200, 120), (0, 0), pr)
dp = ImageDraw.Draw(pf)
ve._draw_rich(dp, ["30초", "**돈꿀팁**"], 230, P / 2 + 10, ve.WHITE, ve.YELLOW, 10, ve.BLACK, 1.08, canvas_w=P)
pf.save("assets/branding/profile.png", optimize=True)
print("profile saved")
