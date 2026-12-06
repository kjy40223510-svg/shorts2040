"""사운드 디자인: BGM(합성 또는 사용자 음원) + 효과음 + 음성 덕킹 믹스.

저작권 걱정이 없도록 BGM·효과음은 numpy로 직접 합성한다.
assets/bgm/ 에 직접 고른(라이선스 확인된) 음원을 넣으면 그게 우선이다.
"""
from __future__ import annotations

import subprocess
import wave
from pathlib import Path

import numpy as np

import config

SR = 44100


# ---------------------------------------------------------------- utils
def _t(n): return np.arange(n) / SR


def _env(n, attack, decay):
    t = _t(n)
    return np.clip(t / max(attack, 1e-4), 0, 1) * np.exp(-np.maximum(t - attack, 0) / max(decay, 1e-4))


def _lp(x, k):
    return np.convolve(x, np.ones(k) / k, mode="same") if k > 1 else x


def _norm(x, peak=0.9):
    m = np.abs(x).max() or 1.0
    return x / m * peak


def _hz(midi): return 440.0 * 2 ** ((midi - 69) / 12)


def read_wav_stereo(path: Path) -> np.ndarray:
    """아무 오디오 → float32 (n, 2) 44.1kHz."""
    proc = subprocess.run([config.FFMPEG, "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "2",
                           "-ar", str(SR), "-"], capture_output=True, check=True)
    return np.frombuffer(proc.stdout, dtype=np.float32).reshape(-1, 2).copy()


def write_wav_stereo(path: Path, x: np.ndarray) -> None:
    data = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(data.tobytes())


# ---------------------------------------------------------------- SFX
def sfx_impact(dur=0.9):
    """훅용 '쿵' : 낮은 사인 스윕 + 노이즈 어택 + 서브 테일."""
    n = int(SR * dur)
    t = _t(n)
    f = 38 + 90 * np.exp(-t * 18)
    body = np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(n, 0.003, 0.35)
    rng = np.random.default_rng(1)
    crack = _lp(rng.standard_normal(n), 2) * _env(n, 0.001, 0.025) * 0.7
    return _norm(np.tanh((body + crack) * 2.2), 0.95)


def sfx_whoosh(dur=0.38):
    n = int(SR * dur)
    rng = np.random.default_rng(7)
    noise = rng.standard_normal(n)
    sweep = np.linspace(0, 1, n) ** 1.6
    x = _lp(noise, 30) * (1 - sweep) + (noise - _lp(noise, 5)) * sweep
    return _norm(x * np.sin(np.linspace(0, np.pi, n)) ** 2, 0.75)


def sfx_pop(dur=0.12):
    n = int(SR * dur)
    f = np.linspace(1300, 420, n)
    return _norm(np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(n, 0.001, 0.035), 0.85)


def sfx_tick(dur=0.05):
    n = int(SR * dur)
    rng = np.random.default_rng(3)
    x = (rng.standard_normal(n) - _lp(rng.standard_normal(n), 3)) * _env(n, 0.0005, 0.008)
    x += np.sin(2 * np.pi * 2400 * _t(n)) * _env(n, 0.0005, 0.01) * 0.6
    return _norm(x, 0.6)


def sfx_ding(dur=1.0):
    n = int(SR * dur)
    t = _t(n)
    x = sum(a * np.sin(2 * np.pi * f * t) for f, a in ((1318.5, 1), (1975.5, 0.45), (2637, 0.3), (3951, 0.1)))
    return _norm(x * _env(n, 0.002, 0.28), 0.75)


def sfx_cash(dur=0.55):
    """돈 강조용 '챙' : 금속성 두 번 울림."""
    n = int(SR * dur)
    t = _t(n)
    x = np.zeros(n)
    for off, base in ((0, 2093), (0.07, 2637)):
        s = int(off * SR)
        m = n - s
        tt = t[:m]
        tone = sum(a * np.sin(2 * np.pi * base * r * tt) for r, a in ((1, 1), (2.76, 0.5), (5.4, 0.25)))
        x[s:] += tone * _env(m, 0.001, 0.12)
    return _norm(x, 0.7)


SFX = {"impact": sfx_impact, "whoosh": sfx_whoosh, "pop": sfx_pop, "tick": sfx_tick,
       "ding": sfx_ding, "cash": sfx_cash}


# ---------------------------------------------------------------- BGM
def synth_bgm(seconds: float, bpm: int = 124, seed: int = 0) -> np.ndarray:
    """업비트 팝 루프: 4-on-the-floor 킥, 클랩, 오프비트 햇, 플럭 아르페지오, 사이드체인 패드."""
    rng = np.random.default_rng(seed)
    progs = [[(57, (0, 3, 7)), (53, (0, 4, 7)), (60, (0, 4, 7)), (55, (0, 4, 7))],   # Am F C G
             [(62, (0, 3, 7)), (58, (0, 4, 7)), (53, (0, 4, 7)), (60, (0, 4, 7))],   # Dm Bb F C
             [(60, (0, 4, 7)), (55, (0, 4, 7)), (57, (0, 3, 7)), (53, (0, 4, 7))]]   # C G Am F
    prog = progs[seed % len(progs)]
    beat = 60 / bpm
    n_total = int(SR * seconds)
    bar_n = int(beat * 4 * SR)
    bars = n_total // bar_n + 1
    out = np.zeros((bars + 1) * bar_n + SR)  # 마지막 마디·꼬리 음까지 들어가게 여유
    for bar in range(bars):
        root, ivs = prog[bar % len(prog)]
        s0 = bar * bar_n
        t = _t(bar_n)
        # 패드 (킥마다 펌핑)
        pad = sum(np.sin(2 * np.pi * _hz(root + iv) * t) + 0.4 * np.sin(2 * np.pi * _hz(root + iv) * 1.004 * t)
                  for iv in ivs)
        pump = np.ones(bar_n)
        for b in range(4):
            bs = int(b * beat * SR)
            m = min(int(beat * SR), bar_n - bs)
            pump[bs:bs + m] = 0.35 + 0.65 * np.clip(_t(m) / (beat * 0.6), 0, 1)
        out[s0:s0 + bar_n] += pad * pump * 0.05
        for b in range(4):
            bs = s0 + int(b * beat * SR)
            # 킥
            kn = int(0.22 * SR)
            f = 50 + 120 * np.exp(-_t(kn) * 35)
            out[bs:bs + kn] += np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(kn, 0.001, 0.09) * 0.9
            # 클랩 (2, 4박)
            if b in (1, 3):
                cn = int(0.18 * SR)
                c = rng.standard_normal(cn)
                out[bs:bs + cn] += (c - _lp(c, 4)) * _env(cn, 0.001, 0.06) * 0.35
            # 베이스 (8분 오프비트)
            on = int(beat * SR * 0.45)
            obs = bs + int(beat * SR * 0.5)
            out[obs:obs + on] += np.tanh(np.sin(2 * np.pi * _hz(root - 24) * _t(on)) * 2) * _env(on, 0.005, 0.12) * 0.35
            # 오프비트 햇
            hn = int(0.05 * SR)
            h = rng.standard_normal(hn)
            out[obs:obs + hn] += (h - _lp(h, 3)) * _env(hn, 0.001, 0.015) * 0.16
            # 플럭 아르페지오 (16분)
            for k in range(4):
                ps = bs + int(k * beat / 4 * SR)
                pn = int(beat / 4 * SR * 1.6)
                note = root + 12 + ivs[(b * 4 + k) % len(ivs)] + (12 if k == 3 else 0)
                tt = _t(pn)
                pl = (np.sin(2 * np.pi * _hz(note) * tt) + 0.3 * np.sin(2 * np.pi * _hz(note) * 2 * tt))
                out[ps:ps + pn] += pl * _env(pn, 0.002, 0.07) * 0.09
    out = out[:n_total]
    fade = int(0.6 * SR)
    out[-fade:] *= np.linspace(1, 0, fade)
    return _norm(out, 0.85)


def user_bgm() -> Path | None:
    if config.BGM_PATH and Path(config.BGM_PATH).exists():
        return Path(config.BGM_PATH)
    folder = config.ASSET_DIR / "bgm"
    files = sorted(p for p in folder.glob("*") if p.suffix.lower() in {".mp3", ".wav", ".m4a", ".ogg"}) \
        if folder.exists() else []
    return files[0] if files else None


# ---------------------------------------------------------------- mix
def _place(track: np.ndarray, clip: np.ndarray, at: float, gain: float) -> None:
    s = max(0, int(at * SR))
    if s >= len(track):
        return
    clip = clip if clip.ndim == 2 else np.stack([clip, clip], axis=1)
    e = min(len(track), s + len(clip))
    track[s:e] += clip[: e - s] * gain


def mix(voice_clips: list[dict], starts: list[float], total: float, events: list[tuple[str, float, float]],
        out_path: Path, seed: int = 0, use_bgm: bool = True) -> dict:
    """voice_clips[i]['wav']를 starts[i]에 놓고, 효과음 events=[(name, time, gain)], BGM 덕킹 믹스."""
    n = int(total * SR) + 1
    voice = np.zeros((n, 2), np.float32)
    for vc, st in zip(voice_clips, starts):
        _place(voice, read_wav_stereo(vc["wav"]), st, 1.0)

    sfx = np.zeros((n, 2), np.float32)
    for name, at, gain in events:
        _place(sfx, SFX[name]().astype(np.float32), at, gain * config.SFX_VOLUME)

    bgm_info = None
    out = voice + sfx
    if use_bgm and config.BGM_VOLUME > 0:
        src = user_bgm()
        if src:
            b = read_wav_stereo(src)
            reps = int(np.ceil(n / len(b)))
            b = np.tile(b, (reps, 1))[:n]
            bgm_info = src.name
        else:
            b = synth_bgm(total + 0.1, seed=seed)[:n]
            b = np.stack([b, b], axis=1).astype(np.float32)
            bgm_info = "synth"
        # 덕킹: 음성 RMS 엔벨로프(30ms)로 BGM을 낮춘다
        mono = np.abs(voice.mean(axis=1))
        k = int(0.03 * SR)
        env = np.sqrt(np.convolve(mono ** 2, np.ones(k) / k, mode="same"))
        env = np.convolve(env, np.ones(int(0.15 * SR)) / int(0.15 * SR), mode="same")  # 부드럽게
        env = np.clip(env / (env.max() or 1) * 3, 0, 1)
        duck = 1 - 0.55 * env
        fin = np.clip(_t(n) / 0.05, 0, 1)
        out = out + b * (config.BGM_VOLUME * duck * fin)[:, None]
    peak = np.abs(out).max()
    if peak > 0.98:
        out *= 0.98 / peak
    write_wav_stereo(out_path, out)
    return {"bgm": bgm_info, "sfx": len(events)}
