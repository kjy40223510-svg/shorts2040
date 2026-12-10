"""공통 설정: 경로, .env 로딩, ffmpeg/폰트 자동 감지."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

try:  # .env 자동 로딩 (python-dotenv 없으면 환경변수만 사용)
    from dotenv import load_dotenv

    load_dotenv(BASE_DIR / ".env")
except ImportError:
    pass


def env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


# ---- 경로 ----
OUTPUT_DIR = BASE_DIR / "output"
WORK_DIR = OUTPUT_DIR / "_work"
LOG_DIR = BASE_DIR / "logs"
ASSET_DIR = BASE_DIR / "assets"
TOPICS_FILE = BASE_DIR / "topics.json"
HISTORY_FILE = BASE_DIR / "history.json"

# ---- 영상 ----
WIDTH, HEIGHT, FPS = 1080, 1920, 30
TARGET_SECONDS = float(env("TARGET_SECONDS", "20"))
TARGET_TOLERANCE = 0.4  # 합성 후 길이가 20±0.8초를 벗어나면 말 속도를 미세 조정
CLIP_PAD = 0.06  # 클립 사이 추가 쉼(초). 각 클립 앞에 TTS 무음 ~0.1초가 이미 있다

# ---- 대본 ----
# 공백 포함 전체 나레이션 글자 수. 남성 InJoon +25% 실측: 숫자가 많으면 20초 ≈ 140~160자
NARRATION_MIN = int(env("NARRATION_MIN", "160"))
NARRATION_MAX = int(env("NARRATION_MAX", "190"))
# 심사관: 이 점수 미만이면 재작성(API) 또는 자동 보정(오프라인). STRICT면 미달 시 중단
JUDGE_MIN_SCORE = int(env("JUDGE_MIN_SCORE", "85"))
JUDGE_STRICT = env("JUDGE_STRICT", "false").lower() == "true"

# ---- 외부 서비스 ----
ANTHROPIC_MODEL = env("ANTHROPIC_MODEL", "claude-opus-5-5")
TTS_ENGINE = env("TTS_ENGINE", "edge")  # edge | elevenlabs
TTS_VOICE = env("TTS_VOICE", "ko-KR-InJoonNeural")  # 남성. 여성은 ko-KR-SunHiNeural
TTS_RATE = env("TTS_RATE", "+60%")  # 5060 시청자용 (약 10.5자/초 → 20초 ≈ 160~190자, 실측 186자=20.75초, 2026-12-10)
TTS_PITCH = env("TTS_PITCH", "+0Hz")  # 예: -5Hz 낮고 묵직하게, +5Hz 밝게
# 대본 말투: hyung = 친한 형이 알려주는 반말, polite = 해요체
SCRIPT_TONE = env("SCRIPT_TONE", "senior")  # 시청자 다수가 45~64세 (Studio, 2026-12-09)
PEXELS_API_KEY = env("PEXELS_API_KEY")
BGM_PATH = env("BGM_PATH")  # 비우면 assets/bgm/ 안의 첫 파일, 없으면 BGM 없음
BGM_VOLUME = float(env("BGM_VOLUME", "0.22") or 0)
SFX_VOLUME = float(env("SFX_VOLUME", "0.55") or 0)
CHANNEL_TAG = env("CHANNEL_TAG", "")  # 상단 패널 작은 태그 (예: @채널명). 비우면 표시 안 함
YT_PRIVACY = env("YT_PRIVACY", "private")  # private | unlisted | public
YT_AI_DISCLOSURE = env("YT_AI_DISCLOSURE", "false").lower() == "true"
NOTIFY_WEBHOOK_URL = env("NOTIFY_WEBHOOK_URL")


def find_ffmpeg() -> str:
    """FFMPEG_PATH → 시스템 PATH → imageio-ffmpeg 번들 순으로 찾는다."""
    if p := env("FFMPEG_PATH"):
        return p
    if p := shutil.which("ffmpeg"):
        return p
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return ""


FONT_WEIGHT = int(env("FONT_WEIGHT", "900"))  # 가변 폰트(VF)일 때 굵기 (100~900)

_FONT_CANDIDATES = [
    # 가장 굵은 것 우선: Noto Sans KR 가변(Windows 11 기본) → Black 900
    r"C:\Windows\Fonts\NotoSansKR-VF.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc",  # apt: fonts-noto-cjk-extra
    # Windows
    r"C:\Windows\Fonts\malgunbd.ttf",
    r"C:\Windows\Fonts\NanumGothicExtraBold.ttf",
    r"C:\Windows\Fonts\NanumGothicBold.ttf",
    # Linux (apt: fonts-nanum / fonts-noto-cjk)
    "/usr/share/fonts/truetype/nanum/NanumGothicExtraBold.ttf",
    "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
    # macOS
    "/System/Library/Fonts/AppleSDGothicNeo.ttc",
]


def find_font() -> str:
    """FONT_PATH → assets/fonts/ → OS 기본 굵은 한글 고딕 순."""
    if p := env("FONT_PATH"):
        return p
    local = sorted((ASSET_DIR / "fonts").glob("*.[ot]t[fc]")) if (ASSET_DIR / "fonts").exists() else []
    if local:
        return str(local[0])
    for c in _FONT_CANDIDATES:
        if Path(c).exists():
            return c
    return ""


FFMPEG = find_ffmpeg()
FONT_PATH = find_font()


def setup_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass
