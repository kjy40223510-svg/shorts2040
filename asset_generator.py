"""3단계: 클립별 음성(TTS)과 배경 시각자료 생성.

TTS 엔진은 TTSEngine을 상속해 synthesize()만 구현하면 교체된다 (TTS_ENGINE=edge|elevenlabs).
배경은 Pexels 세로 스톡 영상(PEXELS_API_KEY) → 실패/키 없음이면 다크 그라데이션 모션 배경.
"""
from __future__ import annotations

import asyncio
import random
import subprocess
import wave
from pathlib import Path

import numpy as np
import requests
from PIL import Image, ImageFilter

import config


# ================================================================ TTS
class TTSEngine:
    """synthesize()는 mp3를 저장하고, 가능하면 단어 타이밍 [(start, end, word)]을 돌려준다.
    타이밍을 못 주는 엔진은 None을 돌려주면 글자 수 비례로 자막 싱크를 추정한다."""
    name = "base"

    def synthesize(self, text: str, out_mp3: Path) -> list[tuple[float, float, str]] | None:
        raise NotImplementedError  # pragma: no cover - interface


class EdgeTTS(TTSEngine):
    """무료 Microsoft Edge 신경망 음성 (단어 경계 타이밍 제공)."""
    name = "edge"

    def __init__(self, voice: str = config.TTS_VOICE, rate: str = config.TTS_RATE, pitch: str = config.TTS_PITCH):
        self.voice, self.rate, self.pitch = voice, rate, pitch

    def synthesize(self, text: str, out_mp3: Path):
        import edge_tts

        words: list[tuple[float, float, str]] = []

        async def run():
            comm = edge_tts.Communicate(text, self.voice, rate=self.rate, pitch=self.pitch, boundary="WordBoundary")
            with open(out_mp3, "wb") as fh:
                async for chunk in comm.stream():
                    if chunk["type"] == "audio":
                        fh.write(chunk["data"])
                    elif chunk["type"] == "WordBoundary":
                        s = chunk["offset"] / 1e7
                        words.append((s, s + chunk["duration"] / 1e7, chunk["text"]))

        asyncio.run(run())
        return words or None


class ElevenLabsTTS(TTSEngine):
    """ELEVENLABS_API_KEY / ELEVENLABS_VOICE_ID 필요."""
    name = "elevenlabs"

    def __init__(self):
        self.key, self.voice = config.env("ELEVENLABS_API_KEY"), config.env("ELEVENLABS_VOICE_ID")
        if not (self.key and self.voice):
            raise RuntimeError("ELEVENLABS_API_KEY / ELEVENLABS_VOICE_ID 를 .env에 넣으세요.")

    def synthesize(self, text: str, out_mp3: Path) -> None:
        r = requests.post(f"https://api.elevenlabs.io/v1/text-to-speech/{self.voice}",
                          headers={"xi-api-key": self.key, "accept": "audio/mpeg"},
                          json={"text": text, "model_id": config.env("ELEVENLABS_MODEL", "eleven_multilingual_v2")},
                          timeout=60)
        r.raise_for_status()
        out_mp3.write_bytes(r.content)
        return None


# Typecast 등 다른 엔진은 여기에 TTSEngine 하위 클래스를 추가하고 ENGINES에 등록
ENGINES = {"edge": EdgeTTS, "elevenlabs": ElevenLabsTTS}


def get_tts(name: str = config.TTS_ENGINE) -> TTSEngine:
    if name not in ENGINES:
        raise RuntimeError(f"알 수 없는 TTS_ENGINE={name} (가능: {', '.join(ENGINES)})")
    return ENGINES[name]()


def _ffmpeg(*args: str) -> None:
    proc = subprocess.run([config.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode:
        raise RuntimeError(f"ffmpeg 실패: {proc.stderr.strip()[-800:]}")


def wav_duration(path: Path) -> float:
    with wave.open(str(path)) as w:
        return w.getnframes() / w.getframerate()


def _estimate_words(text: str, dur: float) -> list[tuple[float, float, str]]:
    """타이밍 없는 엔진용: 어절을 글자 수 비례로 배분."""
    toks = text.split()
    total = sum(len(t) for t in toks) or 1
    out, t = [], 0.05
    for tok in toks:
        d = (dur - 0.1) * len(tok) / total
        out.append((t, t + d, tok))
        t += d
    return out


def _render_wav(mp3: Path, wav: Path, tempo: float) -> None:
    # 앞쪽은 단어 타이밍 기준점이라 자르지 않고, 끝 무음만 제거
    chain = "areverse,silenceremove=start_periods=1:start_threshold=-45dB,areverse"
    if abs(tempo - 1) > 0.005:
        chain += f",atempo={tempo:.4f}"
    _ffmpeg("-i", str(mp3), "-af", chain + ",loudnorm=I=-14:TP=-1.5:LRA=7", "-ar", "44100", "-ac", "2", str(wav))


MAX_PAUSE = 0.16  # 문장 사이 쉼 상한(초). edge-tts는 마침표마다 ~0.5초 쉬어서 빠른 말투에선 '오디오가 빈' 느낌이 난다


def _compact_pauses(wav: Path, words: list | None, max_gap: float = MAX_PAUSE) -> tuple[list | None, float]:
    """단어 사이 쉼이 max_gap보다 길면 가운데를 잘라 줄이고, 뒤 단어 타이밍을 그만큼 당긴다."""
    import wave
    if not words or len(words) < 2:
        return words, wav_duration(wav)
    with wave.open(str(wav), "rb") as r:
        params, sr = r.getparams(), r.getframerate()
        data = np.frombuffer(r.readframes(r.getnframes()), dtype=np.int16).reshape(-1, r.getnchannels())
    n = len(data)
    keep, cuts, shift, out = [], [], 0.0, []
    cursor = 0
    for k, (s, e, w) in enumerate(words):
        out.append((s - shift, e - shift, w))
        if k + 1 < len(words):
            gs, ge = e, words[k + 1][0]
            if ge - gs > max_gap:
                a = int(min(n, (gs + max_gap / 2) * sr))
                b = int(min(n, (ge - max_gap / 2) * sr))
                if b > a > cursor:
                    keep.append(data[cursor:a])
                    cursor = b
                    shift += (b - a) / sr
    keep.append(data[cursor:])
    new = np.concatenate(keep)
    with wave.open(str(wav), "wb") as wr:
        wr.setparams(params)
        wr.writeframes(new.astype(np.int16).tobytes())
    return out, len(new) / sr


def make_voice(texts: list[str], work: Path, engine: TTSEngine | None = None) -> list[dict]:
    """클립별 음성 + 단어 타이밍. 전체 길이가 목표(20초)에서 벗어나면 atempo로 미세 조정.
    반환: [{wav, duration, words:[(s,e,word)]}]"""
    engine = engine or get_tts()
    work.mkdir(parents=True, exist_ok=True)
    raw = []
    for i, text in enumerate(texts):
        mp3 = work / f"voice_{i}.mp3"
        for attempt in range(3):
            try:
                words = engine.synthesize(text, mp3)
                break
            except Exception as exc:
                if attempt == 2:
                    raise RuntimeError(f"TTS 실패({engine.name}): {exc}") from exc
        _render_wav(mp3, work / f"voice_{i}.wav", 1.0)
        _, dur0 = _compact_pauses(work / f"voice_{i}.wav", words)
        raw.append((mp3, words, dur0))

    total = sum(d for *_, d in raw) + config.CLIP_PAD * len(raw)
    target, tol = config.TARGET_SECONDS, config.TARGET_TOLERANCE
    tempo = 1.0
    if abs(total - target) > tol:
        # 늘이는 건 5%까지만(늘어진 말은 어색하다, 조금 짧은 건 괜찮다), 빠르게는 12%까지
        tempo = float(np.clip((total - config.CLIP_PAD * len(raw)) / (target - config.CLIP_PAD * len(raw)), 0.95, 1.12))
        print(f"[tts] 원본 {total:.2f}s → 목표 {target:.0f}s 맞추려 속도 x{tempo:.3f}")

    out = []
    for i, ((mp3, words, _), text) in enumerate(zip(raw, texts)):
        wav = work / f"voice_{i}.wav"
        _render_wav(mp3, wav, tempo)
        if words:
            words = [(s / tempo, e / tempo, w) for s, e, w in words]
            words, dur = _compact_pauses(wav, words)
        else:
            dur = wav_duration(wav)
            words = _estimate_words(text, dur)
        out.append({"wav": wav, "duration": dur, "words": words, "text": text})
        print(f"[tts] clip{i}: {dur:.2f}s 단어 {len(words)}개  {text}")
    final = sum(v["duration"] for v in out) + config.CLIP_PAD * len(out)
    if abs(final - target) > tol:
        print(f"[tts] 경고: 최종 {final:.2f}s - 대본 길이를 조정해야 목표 {target:.0f}초에 맞습니다.")
    return out


# ================================================================ 배경
def pexels_video(keyword: str, dest: Path) -> Path | None:
    if not config.PEXELS_API_KEY:
        return None
    try:
        r = requests.get("https://api.pexels.com/videos/search",
                         headers={"Authorization": config.PEXELS_API_KEY},
                         params={"query": keyword, "orientation": "portrait", "per_page": 8, "size": "medium"},
                         timeout=20)
        r.raise_for_status()
        files = []
        for v in r.json().get("videos", []):
            for f in v.get("video_files", []):
                w, h = f.get("width") or 0, f.get("height") or 0
                if f.get("file_type") == "video/mp4" and h > w and h >= 1280:
                    files.append((abs(h - 1920), f["link"]))
        if not files:
            print(f"[bg] Pexels 결과 없음: {keyword}")
            return None
        link = sorted(files)[0][1] if len(files) < 3 else random.choice(sorted(files)[:3])[1]
        with requests.get(link, stream=True, timeout=60) as dl:
            dl.raise_for_status()
            with open(dest, "wb") as fh:
                for chunk in dl.iter_content(1 << 16):
                    fh.write(chunk)
        print(f"[bg] Pexels '{keyword}' → {dest.name}")
        return dest
    except Exception as exc:
        print(f"[bg] Pexels 실패({keyword}): {exc} → 그라데이션 배경 사용")
        return None


_PALETTES = [((36, 6, 54), (170, 28, 92)), ((4, 24, 64), (18, 104, 210)),
             ((52, 8, 8), (214, 58, 26)), ((6, 44, 40), (16, 150, 112))]


def gradient_image(dest: Path, seed: int) -> Path:
    """세로로 긴(1080x2600) 다크 그라데이션 + 흐린 빛 번짐. 편집기에서 위로 천천히 스크롤한다."""
    rng = np.random.default_rng(seed)
    top, bottom = _PALETTES[seed % len(_PALETTES)]
    h, w = 2600, config.WIDTH
    t = np.linspace(0, 1, h)[:, None, None]
    img = (np.array(top) * (1 - t) + np.array(bottom) * t) * np.ones((h, w, 3))
    yy, xx = np.mgrid[0:h, 0:w]
    for _ in range(5):
        cy, cx, r = rng.uniform(0, h), rng.uniform(0, w), rng.uniform(250, 520)
        glow = np.exp(-((yy - cy) ** 2 + (xx - cx) ** 2) / (2 * r * r))[..., None]
        img += glow * rng.uniform(25, 55) * np.array(bottom) / max(bottom)
    im = Image.fromarray(np.clip(img, 0, 255).astype("uint8")).filter(ImageFilter.GaussianBlur(6))
    im.save(dest)
    return dest


def make_backgrounds(keywords: list[str], work: Path) -> list[dict]:
    """클립별 {"type": "video"|"image", "path"}."""
    out = []
    for i, kw in enumerate(keywords):
        if p := pexels_video(kw, work / f"bg_{i}.mp4"):
            out.append({"type": "video", "path": p})
        else:
            out.append({"type": "image", "path": gradient_image(work / f"bg_{i}.png", seed=i + len(kw))})
    return out
