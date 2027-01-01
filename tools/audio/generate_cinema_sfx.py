"""Cinema-Grade Physical-Modeling & Multi-Layered SFX Synthesizer for Order 66 (v1.22.0).

Tuned for warm, heavy, low-centered Star Wars cinema acoustics:
  - Force Powers: Purely deep sub-bass & infrasonic gravitic pressure (< 340 Hz, zero bright hiss/whistle)
  - 501st Clone & Jedi Footsteps: Heavy grounded rubber-boot-on-stone weight (zero bright plasticky clacks)
  - Active Cooling & Overheat: 100% pure mechanical steel/pneumatic weapon hardware (zero musical chimes or beeps)
  - Movement, Ragdoll Slams, Weapon Swap & Switch Click: Warm, weighty low-mid foley & dark tactical thock
  - Ambience & Orchestral Stingers: Warm deep Temple blaze, dark Coruscant night wind, low-register horns & brass
  - Battlefront II (2017) Trooper Combat & Tactical SFX Pack (v1.22.0):
    Hitmarkers, Kill Confirm, Thermal Detonator Suite, Recon Scan Dart & 501st Helmet-Radio Comms

Runs in Blender 5.3's bundled Python (numpy 2.x, zero extra dependencies):
  "C:\\Program Files\\Blender Foundation\\Blender 5.3\\5.3\\python\\bin\\python.exe" tools/audio/generate_cinema_sfx.py --only-v1220
"""

from __future__ import annotations

import argparse
import math
import wave
from pathlib import Path

import numpy as np

SR = 44100
REPO_ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = Path(__import__("os").environ.get("ORDER66_AUDIO_OUT") or REPO_ROOT / "assets" / "audio")  # build_audio.py stages generator output via ORDER66_AUDIO_OUT


# ==============================================================================
# CORE VECTORIZED DSP PRIMITIVES (NumPy FFT / Modal / SVF / Warm Hall Reverb)
# ==============================================================================

def write_wav(name: str, samples: np.ndarray, peak_db: float = -1.2) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    x = np.asarray(samples, dtype=np.float64)
    if x.size == 0:
        return
    x = x - np.mean(x)
    peak = float(np.max(np.abs(x)))
    if peak > 1e-7:
        target = 10.0 ** (peak_db / 20.0)
        x = x * (target / peak)
    x = np.clip(x, -1.0, 1.0)
    pcm = (x * 32767.0).astype("<i2")
    path = OUT_DIR / f"{name}.wav"
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())
    rms_db = 20.0 * math.log10(max(1e-7, float(np.sqrt(np.mean(x * x)))))
    print(f"[CINEMA SFX] {path.name:30s} | {x.size / SR:5.2f}s | peak={peak_db:5.1f} dB | rms={rms_db:5.1f} dB")


def soft_clip(x: np.ndarray, drive: float = 1.0, asym: float = 0.0) -> np.ndarray:
    y = np.tanh((x + asym) * drive) - math.tanh(asym * drive)
    return y / max(1e-6, math.tanh(drive))


def fft_bandpass(x: np.ndarray, f_lo: float, f_hi: float, order: float = 2.0) -> np.ndarray:
    """Zero-ringing smooth Butterworth-like spectral bandpass/lowpass/highpass."""
    n = x.size
    n_fft = 1 << (n - 1).bit_length()
    X = np.fft.rfft(x, n=n_fft)
    freqs = np.fft.rfftfreq(n_fft, 1.0 / SR)
    gain = np.ones_like(freqs)
    if f_lo > 0.0:
        f_safe = np.maximum(freqs, 1e-3)
        gain *= 1.0 / np.sqrt(1.0 + (f_lo / f_safe) ** (2.0 * order))
    if f_hi > 0.0 and f_hi < SR * 0.49:
        gain *= 1.0 / np.sqrt(1.0 + (freqs / f_hi) ** (2.0 * order))
    return np.fft.irfft(X * gain, n=n_fft)[:n]


def pink_noise(n: int, rng: np.random.Generator) -> np.ndarray:
    white = rng.standard_normal(n)
    n_fft = 1 << (n - 1).bit_length()
    X = np.fft.rfft(white, n=n_fft)
    freqs = np.fft.rfftfreq(n_fft, 1.0 / SR)
    scale = np.where(freqs > 15.0, 1.0 / np.sqrt(np.maximum(freqs, 15.0)), 1.0 / math.sqrt(15.0))
    scale[0] = 0.0
    y = np.fft.irfft(X * scale, n=n_fft)[:n]
    return y / max(1e-6, float(np.std(y)))


def brown_noise(n: int, rng: np.random.Generator) -> np.ndarray:
    white = rng.standard_normal(n)
    n_fft = 1 << (n - 1).bit_length()
    X = np.fft.rfft(white, n=n_fft)
    freqs = np.fft.rfftfreq(n_fft, 1.0 / SR)
    scale = np.where(freqs > 18.0, 1.0 / np.maximum(freqs, 18.0), 1.0 / 18.0)
    scale[0] = 0.0
    y = np.fft.irfft(X * scale, n=n_fft)[:n]
    return y / max(1e-6, float(np.std(y)))


def time_varying_bandpass(x: np.ndarray, freq_curve: np.ndarray, q: float = 2.2) -> np.ndarray:
    """Fast chunked overlap-add time-varying resonant bandpass."""
    n = x.size
    hop = 256
    win_len = 1024
    win = np.hanning(win_len)
    pad = win_len
    xp = np.pad(x, (pad, pad))
    out = np.zeros(xp.size, dtype=np.float64)
    wsum = np.zeros(xp.size, dtype=np.float64)
    freqs = np.fft.rfftfreq(win_len, 1.0 / SR)
    pos = 0
    while pos + win_len <= xp.size:
        center = max(0, min(n - 1, pos + win_len // 2 - pad))
        fc = float(max(25.0, min(SR * 0.44, freq_curve[center])))
        bw = max(18.0, fc / max(0.35, q))
        seg = xp[pos:pos + win_len] * win
        S = np.fft.rfft(seg)
        dist = (freqs - fc) / (bw * 0.65)
        H = 1.0 / np.sqrt(1.0 + dist * dist * dist * dist)
        y_seg = np.fft.irfft(S * H, n=win_len) * win
        out[pos:pos + win_len] += y_seg
        wsum[pos:pos + win_len] += win * win
        pos += hop
    out = out / np.maximum(wsum, 1e-6)
    return out[pad:pad + n]


def temple_reverb(x: np.ndarray, rt60: float = 0.85, wet: float = 0.22, predelay_ms: float = 16.0, bright: float = 1800.0, seed: int = 77) -> np.ndarray:
    """Warm dark Jedi Temple stone-hall convolution reverb."""
    rng = np.random.default_rng(seed)
    ir_len = int(SR * min(2.4, rt60 * 1.15))
    ir = np.zeros(ir_len, dtype=np.float64)
    taps = [(0.011, 0.52), (0.019, -0.42), (0.031, 0.34), (0.047, -0.26), (0.068, 0.19), (0.092, -0.14)]
    pre = int(SR * predelay_ms / 1000.0)
    for dt, amp in taps:
        idx = pre + int(dt * SR)
        if idx < ir_len:
            ir[idx] += amp
    t = np.arange(ir_len) / SR
    tail_env = np.exp(-6.9078 * np.maximum(0.0, t - predelay_ms / 1000.0) / max(0.08, rt60))
    tail_env[:pre] = 0.0
    diffuse = rng.standard_normal(ir_len) * tail_env * 0.14
    diffuse = fft_bandpass(diffuse, 45.0, bright, order=1.8)
    ir += diffuse
    ir /= max(1e-6, float(np.sqrt(np.sum(ir * ir))))
    n_out = x.size + ir_len - 1
    n_fft = 1 << (n_out - 1).bit_length()
    conv = np.fft.irfft(np.fft.rfft(x, n=n_fft) * np.fft.rfft(ir, n=n_fft), n=n_fft)[:x.size]
    return x * (1.0 - wet * 0.45) + conv * wet


def make_seamless_loop(x: np.ndarray, xfade_sec: float = 0.45) -> np.ndarray:
    xf = int(SR * xfade_sec)
    if x.size <= xf * 2:
        return x
    body = x[:-xf].copy()
    tail = x[-xf:]
    theta = np.linspace(0.0, math.pi * 0.5, xf)
    body[:xf] = body[:xf] * np.sin(theta) + tail * np.cos(theta)
    return body


def add_modal_burst(buf: np.ndarray, start_s: float, freqs: list[tuple[float, float, float]], jitter_rng: np.random.Generator | None = None) -> None:
    """Add decaying damped physical-mode resonances (damped steel, stone, mechanical latch)."""
    i0 = int(start_s * SR)
    if i0 >= buf.size:
        return
    rem = buf.size - i0
    t = np.arange(rem) / SR
    acc = np.zeros(rem, dtype=np.float64)
    for f, amp, decay in freqs:
        ph = float(jitter_rng.uniform(0.0, 2.0 * math.pi)) if jitter_rng is not None else 0.0
        f_inst = f * (1.0 + 0.03 * np.exp(-t * 140.0))
        phase = ph + 2.0 * math.pi * np.cumsum(f_inst) / SR
        atk = np.minimum(1.0, t / 0.0014)
        acc += amp * np.sin(phase) * np.exp(-t * decay) * atk
    buf[i0:] += acc


def fade_edges(x: np.ndarray, fi_ms: float = 3.0, fo_ms: float = 20.0) -> np.ndarray:
    out = x.copy()
    fi = min(int(SR * fi_ms / 1000.0), out.size // 4)
    fo = min(int(SR * fo_ms / 1000.0), out.size // 3)
    if fi > 1:
        out[:fi] *= np.linspace(0.0, 1.0, fi)
    if fo > 1:
        out[-fo:] *= np.linspace(1.0, 0.0, fo)
    return out


# ==============================================================================
# 1. FORCE POWERS — DEEP SUB-BASS & INFRASONIC GRAVITIC PRESSURE ONLY (< 360 Hz!)
# ==============================================================================

def gen_force_push_charge() -> None:
    """Deep ominous sub-bass Force pressure build (28 -> 62 Hz + dark muffled sub-rumble, ZERO high hiss!)."""
    dur = 1.35
    n = int(SR * dur)
    t = np.arange(n) / SR
    u = t / dur
    rng = np.random.default_rng(1901)
    bn = brown_noise(n, rng)

    # Layer 1: Pure chest-vibrating sub-bass pressure build (28 -> 60 Hz + warm 2nd harmonic)
    f_sub = 28.0 + 32.0 * (u ** 1.65)
    ph1 = 2.0 * np.pi * np.cumsum(f_sub) / SR
    ph2 = 2.0 * np.pi * np.cumsum(f_sub * 1.50) / SR
    ph3 = 2.0 * np.pi * np.cumsum(f_sub * 2.005) / SR
    sub = (0.72 * np.sin(ph1) + 0.24 * np.sin(ph2) + 0.14 * np.sin(ph3)) * (0.20 + 0.80 * (u ** 1.15))
    sub = soft_clip(sub, 1.55)

    # Layer 2: Deep muffled sub-pressure air suction (strictly 35..220 Hz, slow breathing pulse!)
    vortex_sub = time_varying_bandpass(bn, 58.0 + 135.0 * (u ** 1.45), q=1.9) * (0.25 + 0.75 * (u ** 1.05))
    throb = 0.78 + 0.22 * np.sin(2.0 * np.pi * (2.6 + 4.2 * u) * t)

    mix = sub * 0.82 + vortex_sub * throb * 0.62
    # Hard cinema low-end ceiling: almost purely deep bass frequencies!
    mix = fft_bandpass(mix, 24.0, 290.0, order=3.0)
    mix = temple_reverb(mix, rt60=0.80, wet=0.18, predelay_ms=14.0, bright=320.0, seed=1901)
    write_wav("force_push_charge", fade_edges(mix, 10.0, 25.0), peak_db=-1.5)


def gen_force_push_release(variant: int = 1) -> None:
    """Earth-shaking seismic Force Push sub-bass wave (96 -> 26 Hz dive + deep air pressure boom, ZERO high hiss!)."""
    dur = 1.25
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(1910 + variant * 37)
    p_shift = 1.0 if variant == 1 else 0.92
    bn = brown_noise(n, rng)
    pn = pink_noise(n, rng)

    # Tiny deep sub-vacuum inhale at 0..14 ms
    pre_suck = fft_bandpass(bn, 40.0, 240.0, order=2.5) * np.exp(-((t - 0.013) / 0.009) ** 2) * (t < 0.022) * 0.45

    # Massive chest-thumping sub-bass shockwave dive (96 -> 26 Hz!) at t=0.014s
    ct = np.maximum(0.0, t - 0.014)
    cg = (t >= 0.012).astype(np.float64)
    f_boom = (72.0 * np.exp(-ct * 9.5) + 26.0) * p_shift
    ph_boom = 2.0 * np.pi * np.cumsum(f_boom) / SR
    sub_env = np.minimum(1.0, ct / 0.005) * np.exp(-ct * 3.1) * cg
    sub = (0.82 * np.sin(ph_boom) + 0.34 * np.sin(ph_boom * 1.98) + 0.14 * np.sin(ph_boom * 2.97)) * sub_env
    sub = soft_clip(sub, 2.2, asym=0.06)

    # Deep dark concussive air-displacement wave (sweeping 340 -> 58 Hz ONLY!)
    sweep_f = (280.0 * np.exp(-ct * 5.8) + 58.0) * p_shift
    wave_air = time_varying_bandpass(pn, sweep_f, q=1.4) * np.exp(-ct * 3.4) * np.minimum(1.0, ct / 0.012) * cg

    # Heavy rolling granite sub-rumble tail (26..165 Hz)
    rumble = fft_bandpass(bn, 26.0, 165.0, order=2.5) * np.exp(-ct * 2.3) * np.minimum(1.0, ct / 0.018) * cg

    # Tight damped low-mid punch transient (120..420 Hz, NO bright crack!)
    punch = fft_bandpass(pn, 100.0, 420.0, order=2.5) * np.exp(-ct * 38.0) * np.minimum(1.0, ct / 0.002) * cg * 0.55

    mix = pre_suck + sub * 1.25 + wave_air * 0.72 + rumble * 0.68 + punch
    mix = soft_clip(mix, 1.35)
    # Keep Force Push deep, cavernous and bass-dominated!
    mix = fft_bandpass(mix, 24.0, 380.0, order=2.8)
    mix = temple_reverb(mix, rt60=1.10, wet=0.26, predelay_ms=18.0, bright=420.0, seed=1910 + variant)
    name = "force_push_release" if variant == 1 else f"force_push_release_{variant}"
    write_wav(name, fade_edges(mix, 2.5, 50.0), peak_db=-0.6)


def gen_force_pull() -> None:
    """Deep bass gravitic Force Pull: low inward pressure surge (70 -> 240 Hz) into deep sub-bass catch (88 -> 30 Hz)."""
    dur = 0.84
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(1920)
    bn = brown_noise(n, rng)
    pn = pink_noise(n, rng)

    # Stage 1 (0..0.24s): Deep dark bass inward tug (65 -> 245 Hz, ZERO high whistle!)
    u1 = np.clip(t / 0.25, 0.0, 1.0)
    inrush_f = 65.0 + 185.0 * (u1 ** 1.5)
    inrush_env = (u1 ** 1.25) * np.exp(-np.maximum(0.0, t - 0.22) * 12.0)
    inrush = time_varying_bandpass(pn, inrush_f, q=1.9) * inrush_env * 0.92
    # Rising low sub-swell into the catch
    f_tug = 34.0 + 38.0 * (u1 ** 1.4)
    tug_sub = np.sin(2.0 * np.pi * np.cumsum(f_tug) / SR) * inrush_env * 0.65

    # Stage 2 (t=0.20s): Heavy sub-bass magnetic catch-thump (88 -> 30 Hz)
    tc = np.maximum(0.0, t - 0.20)
    cg = (t >= 0.20).astype(np.float64)
    f_catch = 60.0 * np.exp(-tc * 15.0) + 30.0
    ph_catch = 2.0 * np.pi * np.cumsum(f_catch) / SR
    catch_env = np.minimum(1.0, tc / 0.006) * np.exp(-tc * 5.6) * cg
    catch = soft_clip((0.82 * np.sin(ph_catch) + 0.30 * np.sin(ph_catch * 2.0)) * catch_env, 1.7)

    # Deep low settling gravity rumble
    wobble = fft_bandpass(bn, 28.0, 170.0, order=2.5) * np.exp(-tc * 4.2) * cg * 0.62

    mix = inrush * 0.82 + tug_sub + catch * 1.15 + wobble
    mix = fft_bandpass(mix, 24.0, 340.0, order=2.8)
    mix = temple_reverb(mix, rt60=0.85, wet=0.22, predelay_ms=14.0, bright=360.0, seed=1920)
    write_wav("force_pull", fade_edges(mix, 5.0, 40.0), peak_db=-0.9)


def gen_force_grab_loop() -> None:
    """Seamless deep subterranean telekinetic bass throb (34/35.8 Hz + dark muffled < 210 Hz gravity field)."""
    loop_dur = 2.40
    xfade = 0.45
    dur = loop_dur + xfade
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(1930)
    bn = brown_noise(n, rng)

    # Deep trembling sub-bass field (34 Hz + 35.8 Hz slow organic beating + soft 68 Hz warmth)
    sub = (
        0.64 * np.sin(2.0 * np.pi * 34.0 * t)
        + 0.36 * np.sin(2.0 * np.pi * 35.8 * t + 0.6)
        + 0.16 * np.sin(2.0 * np.pi * 68.0 * t + 1.2)
    )
    sub = soft_clip(sub, 1.45) * (0.84 + 0.16 * np.sin(2.0 * np.pi * 0.83 * t))

    # Dark slow low-frequency pressure eddy (85..175 Hz ONLY!)
    eddy = time_varying_bandpass(bn, 125.0 + 48.0 * np.sin(2.0 * np.pi * 0.52 * t), q=2.4) * 0.62
    rumble = fft_bandpass(bn, 26.0, 125.0, order=2.5) * 0.55

    mix = fft_bandpass(sub * 0.72 + eddy + rumble, 24.0, 230.0, order=3.0)
    looped = make_seamless_loop(mix, xfade_sec=xfade)
    write_wav("force_grab_loop", looped, peak_db=-3.2)


# ==============================================================================
# 2. HEAVY GROUNDED FOOTSTEPS, MOVEMENT & DEEP RAGDOLL IMPACTS (LOW-CENTERED!)
# ==============================================================================

def gen_footstep_trooper(variant: int = 1) -> None:
    """Heavy grounded 501st Clone boot on solid Temple stone (deep rubber-sole weight, ZERO high plasticky clacks!)."""
    dur = 0.22
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(3100 + variant * 71)
    p = (1.0, 0.92, 1.05)[variant - 1]
    bn = brown_noise(n, rng)
    pn = pink_noise(n, rng)

    # 1. Heavy weighted rubber-boot heel plant on dense marble (52 -> 38 Hz deep floor thud!)
    f_heel = (58.0 * np.exp(-t * 52.0) + 42.0) * p
    ph_heel = 2.0 * np.pi * np.cumsum(f_heel) / SR
    heel = np.sin(ph_heel) * np.exp(-t * 32.0) * np.minimum(1.0, t / 0.003) * 1.15
    heel = soft_clip(heel, 1.4)

    # 2. Damped dense stone heel-impact texture (strictly 110..620 Hz — solid, zero tinny click!)
    heel_grit = fft_bandpass(pn, 110.0, 620.0, order=2.2) * np.exp(-t * 54.0) * np.minimum(1.0, t / 0.002) * 0.72

    # 3. Solid forefoot rubber sole roll (+38..48 ms)
    t_toe = 0.038 + (variant - 1) * 0.005
    dt_toe = np.maximum(0.0, t - t_toe)
    toe_g = (t >= t_toe).astype(np.float64)
    toe_low = np.sin(2.0 * np.pi * (62.0 * p) * dt_toe) * np.exp(-dt_toe * 42.0) * toe_g * 0.58
    toe_scuff = fft_bandpass(bn, 140.0, 720.0, order=2.0) * np.exp(-dt_toe * 46.0) * toe_g * 0.45

    # 4. Very subtle muted heavy-armor / leather-undersuit weight shift (< 820 Hz, NO bright tap!)
    gear_shift = fft_bandpass(pn, 220.0, 780.0, order=2.4) * np.exp(-((t - 0.048) / 0.022) ** 2) * 0.22

    mix = heel + heel_grit + toe_low + toe_scuff + gear_shift
    # Strict warm low-end rolloff so marching 501st boots sound heavy, grounded & military!
    mix = fft_bandpass(mix, 32.0, 920.0, order=2.6)
    mix = temple_reverb(mix, rt60=0.32, wet=0.12, predelay_ms=8.0, bright=950.0, seed=3100 + variant)
    name = "footstep_trooper" if variant == 1 else f"footstep_trooper_{variant}"
    write_wav(name, fade_edges(mix, 1.5, 16.0), peak_db=-2.8)


def gen_footstep_jedi(variant: int = 1) -> None:
    """Warm grounded Jedi leather boot + muted heavy wool cloak on Temple marble (3 low-centered variants)."""
    dur = 0.21
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(3200 + variant * 67)
    p = (1.0, 1.05, 0.93)[variant - 1]
    pn = pink_noise(n, rng)
    bn = brown_noise(n, rng)

    # Soft damped leather heel pad on marble (46..72 Hz)
    f_pad = (38.0 * np.exp(-t * 58.0) + 42.0) * p
    ph = 2.0 * np.pi * np.cumsum(f_pad) / SR
    thud = np.sin(ph) * np.exp(-t * 38.0) * np.minimum(1.0, t / 0.003) * 0.90
    sole = fft_bandpass(pn, 140.0, 740.0, order=2.2) * np.exp(-t * 64.0) * np.minimum(1.0, t / 0.002) * 0.45

    # Soft leather forefoot scuff (+34ms)
    t_sc = 0.034 + (variant - 1) * 0.004
    dt = np.maximum(0.0, t - t_sc)
    scuff = fft_bandpass(bn, 180.0, 880.0, order=2.0) * np.exp(-dt * 52.0) * (t >= t_sc) * 0.34

    # Warm low-mid wool cloak brush (320..1150 Hz)
    robe = fft_bandpass(pn, 280.0, 1100.0, order=2.0) * np.exp(-((t - 0.064) / 0.038) ** 2) * 0.24

    mix = fft_bandpass(thud + sole + scuff + robe, 32.0, 1150.0, order=2.4)
    mix = temple_reverb(mix, rt60=0.30, wet=0.11, predelay_ms=8.0, bright=1050.0, seed=3200 + variant)
    name = "footstep_jedi" if variant == 1 else f"footstep_jedi_{variant}"
    write_wav(name, fade_edges(mix, 1.5, 16.0), peak_db=-3.6)


def gen_dodge_roll() -> None:
    """Deep weighted combat evade: low boot push + dark air rush (< 950 Hz) + heavy cloth sweep + grounded plant."""
    dur = 0.50
    n = int(SR * dur)
    t = np.arange(n) / SR
    u = t / dur
    rng = np.random.default_rng(2301)
    pn = pink_noise(n, rng)
    bn = brown_noise(n, rng)

    push = fft_bandpass(pn, 140.0, 850.0) * np.exp(-t * 38.0) * np.minimum(1.0, t / 0.005) * 0.45
    arc = np.sin(np.pi * np.clip((u - 0.04) / 0.78, 0.0, 1.0)) ** 1.3
    whoosh = time_varying_bandpass(pn, 110.0 + 480.0 * arc, q=1.7) * arc * 0.92
    low_air = fft_bandpass(bn, 42.0, 180.0) * arc * 0.72
    cloth = fft_bandpass(pn, 380.0, 1350.0) * np.exp(-((t - 0.19) / 0.058) ** 2) * 0.42

    tl = np.maximum(0.0, t - 0.35)
    lg = (t >= 0.35).astype(np.float64)
    land = (
        np.sin(2.0 * np.pi * 54.0 * tl) * np.exp(-tl * 34.0) * 0.68
        + fft_bandpass(pn, 120.0, 680.0) * np.exp(-tl * 48.0) * 0.35
    ) * lg

    mix = fft_bandpass(push + whoosh + low_air + cloth + land, 30.0, 1350.0, order=2.4)
    mix = temple_reverb(mix, rt60=0.45, wet=0.15, predelay_ms=10.0, bright=1350.0, seed=2301)
    write_wav("dodge_roll", fade_edges(mix, 3.0, 24.0), peak_db=-1.8)


def gen_vault_climb() -> None:
    """Deep 3-beat parkour mantle: heavy gloved palm thud -> cloth/gear heave -> solid boot push-off."""
    dur = 0.52
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(2310)
    pn = pink_noise(n, rng)
    bn = brown_noise(n, rng)

    t1 = np.maximum(0.0, t - 0.012)
    g1 = (t >= 0.012).astype(np.float64)
    slap = (
        np.sin(2.0 * np.pi * 78.0 * t1) * np.exp(-t1 * 42.0) * 0.80
        + fft_bandpass(pn, 140.0, 950.0) * np.exp(-t1 * 56.0) * 0.58
    ) * g1

    u2 = np.clip((t - 0.09) / 0.24, 0.0, 1.0)
    heave_env = np.sin(np.pi * u2) ** 1.1 * ((t >= 0.09) & (t <= 0.33))
    heave = time_varying_bandpass(pn, 160.0 + 380.0 * u2, q=1.8) * heave_env * 0.72 + fft_bandpass(bn, 50.0, 190.0) * heave_env * 0.45

    t3 = np.maximum(0.0, t - 0.31)
    g3 = (t >= 0.31).astype(np.float64)
    push = (
        np.sin(2.0 * np.pi * 64.0 * t3) * np.exp(-t3 * 34.0) * 0.75
        + fft_bandpass(pn, 180.0, 1050.0) * np.exp(-t3 * 46.0) * 0.48
    ) * g3

    mix = fft_bandpass(slap + heave + push, 30.0, 1250.0, order=2.4)
    mix = temple_reverb(mix, rt60=0.45, wet=0.15, predelay_ms=10.0, bright=1250.0, seed=2310)
    write_wav("vault_climb", fade_edges(mix, 2.0, 24.0), peak_db=-1.8)


def gen_melee_bash(variant: int = 1) -> None:
    """Heavy dark armor & stone body-slam thud (deep sub impact + muffled composite crunch, zero tinny high ring!)."""
    dur = 0.40
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(2320 + variant * 41)
    p = 1.0 if variant == 1 else 0.91
    pn = pink_noise(n, rng)
    bn = brown_noise(n, rng)

    # Low air swing-in
    air_zip = fft_bandpass(pn, 140.0, 720.0) * np.exp(-((t - 0.014) / 0.011) ** 2) * (t < 0.028) * 0.35

    # Massive chest-rattling low impact drop (96 -> 34 Hz!)
    ti = np.maximum(0.0, t - 0.016)
    ig = (t >= 0.016).astype(np.float64)
    f_thud = (64.0 * np.exp(-ti * 24.0) + 34.0) * p
    ph = 2.0 * np.pi * np.cumsum(f_thud) / SR
    punch = soft_clip(np.sin(ph) * np.exp(-ti * 13.0) * np.minimum(1.0, ti / 0.0025) * ig * 1.30, 1.9, asym=0.08)

    # Dark heavy composite/armor body crunch (< 1300 Hz!)
    crunch = fft_bandpass(pn, 220.0, 1280.0, order=2.0) * np.exp(-ti * 34.0) * np.minimum(1.0, ti / 0.0015) * ig * 0.88
    armor = np.zeros(n)
    add_modal_burst(armor, 0.017, [
        (260.0 * p, 0.42, 32.0),
        (540.0 * p, 0.28, 46.0),
        (980.0 * p, 0.16, 68.0),
    ], rng)
    # Muffled armor rattle settle (+56ms)
    add_modal_burst(armor, 0.072, [
        (380.0 * p, 0.18, 56.0),
        (760.0 * p, 0.10, 78.0),
    ], rng)
    stone = fft_bandpass(bn, 55.0, 320.0) * np.exp(-ti * 14.0) * ig * 0.55

    mix = soft_clip(air_zip + punch * 1.15 + crunch * 0.78 + armor * 0.75 + stone, 1.35)
    mix = fft_bandpass(mix, 28.0, 1450.0, order=2.5)
    mix = temple_reverb(mix, rt60=0.58, wet=0.20, predelay_ms=12.0, bright=1400.0, seed=2320 + variant)
    name = "melee_bash" if variant == 1 else f"melee_bash_{variant}"
    write_wav(name, fade_edges(mix, 1.5, 24.0), peak_db=-0.9)


# ==============================================================================
# 3. 100% PURE MECHANICAL WEAPON COOLING, OVERHEAT, SWAP & TACTICAL THOCK
# ==============================================================================

def gen_blaster_overheat() -> None:
    """100% mechanical & pneumatic DC-15S overheat: heavy steel vent-latch pop + deep roaring steam blowout (ZERO tones!)."""
    dur = 0.96
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(2401)
    pn = pink_noise(n, rng)
    bn = brown_noise(n, rng)

    # 1. Heavy steel heat-sink breech unlatch clack (low-centered machined metal, 0.004s)
    breech = np.zeros(n)
    add_modal_burst(breech, 0.004, [
        (145.0, 0.68, 34.0),
        (420.0, 0.42, 52.0),
        (890.0, 0.28, 72.0),
        (1640.0, 0.14, 105.0),
    ], rng)
    # Second mechanical latch kick (+38ms) as vent flap pops open
    add_modal_burst(breech, 0.042, [
        (190.0, 0.46, 44.0),
        (640.0, 0.24, 68.0),
        (1280.0, 0.12, 95.0),
    ], rng)

    # 2. Deep weighty pressurized coolant/steam dump sweeping 1950 -> 480 Hz (NO piercing high hiss!)
    ts = np.maximum(0.0, t - 0.016)
    sg = (t >= 0.016).astype(np.float64)
    steam_f = 1480.0 * np.exp(-ts * 2.6) + 460.0
    flutter = 0.80 + 0.20 * np.sin(2.0 * np.pi * (24.0 - 12.0 * np.minimum(1.0, ts)) * ts)
    steam = time_varying_bandpass(pn, steam_f, q=1.05) * np.minimum(1.0, ts / 0.018) * np.exp(-ts * 2.8) * sg * flutter * 1.15
    exhaust = fft_bandpass(bn, 85.0, 480.0, order=2.0) * np.minimum(1.0, ts / 0.022) * np.exp(-ts * 3.1) * sg * 0.72

    mix = soft_clip(breech * 0.98 + steam * 0.85 + exhaust, 1.30)
    mix = fft_bandpass(mix, 42.0, 2400.0, order=2.4)
    write_wav("blaster_overheat", fade_edges(mix, 1.5, 38.0), peak_db=-1.2)


def _steel_click(n: int, t: np.ndarray, t0: float, rng: np.random.Generator, body_hz: float = 420.0, weight: float = 1.0, dry_decay: float = 135.0) -> np.ndarray:
    """Dry, authentic machined firearm steel click/clack (tight damped noise impact + ultra-short metallic transient, ZERO drum/pipe ring!)."""
    dt = np.maximum(0.0, t - t0)
    g = (t >= t0).astype(np.float64)
    wn = rng.standard_normal(n)
    pn = pink_noise(n, rng)
    # 1. Ultra-short crisp steel contact transient (4..10 ms)
    crisp = fft_bandpass(wn, 750.0, 2600.0, order=1.8) * np.exp(-dt * dry_decay) * np.minimum(1.0, dt / 0.0005) * g
    # 2. Dense machined receiver body impact (180..900 Hz, heavily damped so it NEVER sounds like a drum!)
    body = fft_bandpass(pn, 140.0, 880.0, order=2.0) * np.exp(-dt * (dry_decay * 0.72)) * np.minimum(1.0, dt / 0.0008) * g
    # 3. Micro-damped metallic inharmonic stiffness snap (decays in < 14 ms!)
    snap = (
        0.55 * np.sin(2.0 * np.pi * body_hz * dt) * np.exp(-dt * (dry_decay * 1.15))
        + 0.35 * np.sin(2.0 * np.pi * (body_hz * 2.37) * dt + 0.7) * np.exp(-dt * (dry_decay * 1.45))
        + 0.22 * np.sin(2.0 * np.pi * (body_hz * 3.81) * dt + 1.9) * np.exp(-dt * (dry_decay * 1.85))
    ) * np.minimum(1.0, dt / 0.0005) * g
    return soft_clip((crisp * 0.85 + body * 0.95 + snap * 0.42) * weight, 1.35)


def gen_blaster_cool_success() -> None:
    """100% PURE MECHANICAL Blue-Zone active cool: short air purge -> dry steel slide -> crisp rifle bolt CHIK-CLACK!"""
    dur = 0.38
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(2410)
    pn = pink_noise(n, rng)

    # 1. Short pressurized vent release puff (0..75 ms, warm 420..1800 Hz)
    purge = time_varying_bandpass(pn, 1600.0 - 900.0 * np.minimum(1.0, t / 0.08), q=1.2) * np.exp(-t * 32.0) * np.minimum(1.0, t / 0.003) * 0.72
    # 2. Dry machined steel bolt carrier slide friction (0.045..0.125s)
    slide = fft_bandpass(pn, 520.0, 2100.0, order=1.8) * np.exp(-((t - 0.082) / 0.022) ** 2) * 0.55
    # 3. Crisp two-part rifle breech lock (CHIK at 0.088s -> solid CLACK at 0.145s + micro sear-pin tick at 0.172s)
    c1 = _steel_click(n, t, 0.088, rng, body_hz=560.0, weight=0.72, dry_decay=155.0)
    c2 = _steel_click(n, t, 0.145, rng, body_hz=380.0, weight=1.18, dry_decay=110.0)
    c3 = _steel_click(n, t, 0.174, rng, body_hz=680.0, weight=0.45, dry_decay=195.0)
    # Tight damped gun-stock low mass bump (not a drum — decays in 22ms!)
    dt2 = np.maximum(0.0, t - 0.145)
    mass = fft_bandpass(brown_noise(n, rng), 55.0, 220.0) * np.exp(-dt2 * 78.0) * (t >= 0.145) * 0.72

    mix = fft_bandpass(purge + slide + c1 + c2 + c3 + mass, 42.0, 2800.0, order=2.2)
    write_wav("blaster_cool_success", fade_edges(mix, 1.2, 18.0), peak_db=-1.2)


def gen_blaster_super_cool() -> None:
    """100% PURE MECHANICAL Gold-Zone super-cool: heavy pneumatic vent -> dual-stage steel bolt rack -> heavy breech slam & valve lock!"""
    dur = 0.56
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(2420)
    pn = pink_noise(n, rng)
    bn = brown_noise(n, rng)

    # 1. Pressurized thermal vent dump (0..105 ms)
    dump = time_varying_bandpass(pn, 1800.0 - 1050.0 * np.minimum(1.0, t / 0.11), q=1.15) * np.exp(-t * 22.0) * np.minimum(1.0, t / 0.003) * 0.78
    # 2. Stage A (0.075..0.175s): Dry steel carrier pull-back (CHIK + metal rail scrape)
    c1 = _steel_click(n, t, 0.078, rng, body_hz=540.0, weight=0.78, dry_decay=150.0)
    slide = fft_bandpass(pn, 460.0, 1950.0, order=1.8) * np.exp(-((t - 0.135) / 0.028) ** 2) * 0.65
    # 3. Stage B (0.185s -> 0.248s): Heavy rifle bolt release SLAM & positive dual-lug lock-home (CHAK-KCHUNK!)
    c2 = _steel_click(n, t, 0.184, rng, body_hz=440.0, weight=0.95, dry_decay=130.0)
    c3 = _steel_click(n, t, 0.246, rng, body_hz=310.0, weight=1.35, dry_decay=88.0)
    c4 = _steel_click(n, t, 0.278, rng, body_hz=620.0, weight=0.52, dry_decay=185.0)
    # Heavy damped rifle-receiver solid seating weight at 0.246s + crisp secondary pressure seal puff
    dt3 = np.maximum(0.0, t - 0.246)
    mass = fft_bandpass(bn, 48.0, 210.0) * np.exp(-dt3 * 52.0) * (t >= 0.246) * 0.95
    seal = fft_bandpass(pn, 380.0, 1450.0) * np.exp(-np.maximum(0.0, t - 0.268) * 34.0) * (t >= 0.268) * 0.42

    mix = fft_bandpass(dump + c1 + slide + c2 + c3 + c4 + mass + seal, 40.0, 2800.0, order=2.2)
    write_wav("blaster_super_cool", fade_edges(mix, 1.2, 22.0), peak_db=-1.0)


def gen_blaster_cool_fail() -> None:
    """100% PURE MECHANICAL jammed breech: tight dry iron dead-stop double-click + choked valve puff!"""
    dur = 0.30
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(2430)
    pn = pink_noise(n, rng)
    bn = brown_noise(n, rng)

    # Tight dull jammed-bolt double hit (0.004s & 0.058s — dry iron binding, ZERO tom-drum boing!)
    j1 = _steel_click(n, t, 0.004, rng, body_hz=340.0, weight=0.95, dry_decay=145.0)
    j2 = _steel_click(n, t, 0.058, rng, body_hz=260.0, weight=1.12, dry_decay=120.0)
    dull = fft_bandpass(bn, 55.0, 220.0) * (np.exp(-t * 68.0) * 0.65 + np.exp(-np.maximum(0.0, t - 0.058) * 58.0) * (t >= 0.058) * 0.85)
    spit = fft_bandpass(pn, 360.0, 1450.0) * np.exp(-t * 42.0) * np.minimum(1.0, t / 0.003) * 0.35

    mix = fft_bandpass(j1 + j2 + dull + spit, 40.0, 2100.0, order=2.4)
    write_wav("blaster_cool_fail", fade_edges(mix, 1.0, 18.0), peak_db=-1.4)


def gen_weapon_swap() -> None:
    """Dry weighty Clone rifle/sidearm draw: holster unclip -> cloth/sling slide -> crisp dry steel latch!"""
    dur = 0.30
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(2440)
    pn = pink_noise(n, rng)

    s1 = _steel_click(n, t, 0.012, rng, body_hz=480.0, weight=0.72, dry_decay=165.0)
    slide = fft_bandpass(pn, 260.0, 1250.0) * np.exp(-((t - 0.092) / 0.038) ** 2) * 0.45
    s3 = _steel_click(n, t, 0.152, rng, body_hz=390.0, weight=1.15, dry_decay=115.0)
    s4 = _steel_click(n, t, 0.180, rng, body_hz=640.0, weight=0.42, dry_decay=190.0)

    mix = fft_bandpass(s1 + slide + s3 + s4, 42.0, 2500.0, order=2.2)
    write_wav("weapon_swap", fade_edges(mix, 1.0, 18.0), peak_db=-1.8)


def gen_flashlight_click() -> None:
    """Warm, weighted low-centered mechanical toggle thock-click (helmet lamp & UI buttons, zero high shrillness!)."""
    dur = 0.075
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(2450)
    pn = pink_noise(n, rng)

    body = np.zeros(n)
    add_modal_burst(body, 0.001, [
        (290.0, 0.56, 145.0),
        (860.0, 0.34, 185.0),
        (1580.0, 0.16, 225.0),
    ], rng)
    add_modal_burst(body, 0.008, [
        (215.0, 0.64, 125.0),
        (1080.0, 0.32, 175.0),
        (1840.0, 0.12, 220.0),
    ], rng)
    snap = fft_bandpass(pn, 450.0, 1950.0, order=2.0) * np.exp(-t * 210.0) * np.minimum(1.0, t / 0.0008) * 0.48

    mix = fft_bandpass(body * 0.92 + snap * 0.55, 60.0, 2200.0, order=2.4)
    write_wav("flashlight_click", fade_edges(mix, 0.5, 10.0), peak_db=-3.0)


# ==============================================================================
# 4. WARM DEEP WORLD ATMOSPHERE & HIGH-VOLTAGE SPARKS (100% Seamless Loops!)
# ==============================================================================

def gen_fire_crackle() -> None:
    """Seamless 4.5s warm deep roaring Temple blaze + low-centered realistic wood/ember snaps."""
    loop_dur = 4.50
    xfade = 0.55
    dur = loop_dur + xfade
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(2501)
    bn = brown_noise(n, rng)
    pn = pink_noise(n, rng)

    billow = 0.68 + 0.20 * np.sin(2.0 * np.pi * 0.44 * t + 0.5) + 0.12 * np.sin(2.0 * np.pi * 1.18 * t + 1.9)
    roar = fft_bandpass(bn, 32.0, 145.0, order=2.2) * billow * 1.05

    lfo = fft_bandpass(rng.standard_normal(n), 0.5, 5.5, order=2.0)
    lfo = 0.55 + 0.45 * np.tanh(lfo * 1.7)
    flutter = fft_bandpass(pn, 140.0, 680.0, order=2.0) * lfo * 0.52

    # Warm lower-pitched organic wood/debris ember crackles (750..2600 Hz instead of bright 6 kHz clicks!)
    embers = np.zeros(n, dtype=np.float64)
    pop_times = rng.uniform(0.05, dur - 0.06, size=48)
    for pt in pop_times:
        i0 = int(pt * SR)
        plen = int(SR * rng.uniform(0.006, 0.022))
        if i0 + plen >= n:
            continue
        tp = np.arange(plen) / SR
        fc = float(rng.uniform(720.0, 2400.0))
        decay = float(rng.uniform(140.0, 380.0))
        amp = float(rng.uniform(0.16, 0.58)) ** 1.4
        burst = np.sin(2.0 * np.pi * fc * tp + rng.uniform(0, 6.28)) * 0.42 + pn[i0:i0 + plen] * 0.58
        burst *= np.exp(-tp * decay) * np.minimum(1.0, tp / 0.0008)
        embers[i0:i0 + plen] += burst * amp
    embers = fft_bandpass(embers, 520.0, 2700.0, order=2.0)

    mix = fft_bandpass(roar * 0.94 + flutter * 0.50 + embers * 0.46, 28.0, 2600.0, order=2.2)
    looped = make_seamless_loop(mix, xfade_sec=xfade)
    write_wav("fire_crackle", looped, peak_db=-3.5)


def gen_night_wind() -> None:
    """Seamless 6.0s deep dark nocturnal Coruscant temple spire wind (warm & brooding, zero high whistle!)."""
    loop_dur = 6.00
    xfade = 0.85
    dur = loop_dur + xfade
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(2510)
    pn = pink_noise(n, rng)
    bn = brown_noise(n, rng)

    bed = fft_bandpass(bn, 34.0, 115.0, order=2.2) * (0.78 + 0.22 * np.sin(2.0 * np.pi * 0.22 * t)) * 0.88
    f_g1 = 155.0 + 72.0 * np.sin(2.0 * np.pi * 0.166 * t + 0.4) + 30.0 * np.cos(2.0 * np.pi * 0.37 * t)
    g1 = time_varying_bandpass(pn, f_g1, q=2.5) * (0.65 + 0.35 * np.sin(2.0 * np.pi * 0.25 * t + 1.2)) * 0.58
    f_g2 = 380.0 + 130.0 * np.sin(2.0 * np.pi * 0.21 * t + 2.3)
    g2 = time_varying_bandpass(pn, f_g2, q=3.2) * (0.45 + 0.40 * np.sin(2.0 * np.pi * 0.31 * t + 0.7)) * 0.20

    mix = fft_bandpass(bed + g1 + g2, 28.0, 680.0, order=2.4)
    looped = make_seamless_loop(mix, xfade_sec=xfade)
    write_wav("night_wind", looped, peak_db=-5.5)


def gen_cable_spark() -> None:
    """Weightier dark high-voltage Black Vault transformer arc + warm shower sparks (less shrill fizz)."""
    dur = 0.50
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(2520)
    pn = pink_noise(n, rng)

    stutter = np.zeros(n)
    for t0, w in ((0.004, 0.055), (0.075, 0.090), (0.195, 0.045), (0.270, 0.065)):
        stutter += np.exp(-((t - (t0 + w * 0.4)) / (w * 0.45)) ** 2)
    stutter = np.clip(stutter, 0.0, 1.0) * np.exp(-t * 2.8)

    arc_buzz = sum((1.0 / k) * np.sin(2.0 * np.pi * 100.0 * k * t + k * 0.7) for k in range(1, 12))
    arc_buzz = fft_bandpass(arc_buzz, 140.0, 2200.0, order=2.0) * stutter * 0.72
    snap = fft_bandpass(pn, 850.0, 3200.0, order=1.8) * stutter * 0.82
    initial_pop = fft_bandpass(pn, 350.0, 2600.0) * np.exp(-t * 62.0) * np.minimum(1.0, t / 0.001) * 0.85

    mix = soft_clip(arc_buzz + snap * 0.78 + initial_pop, 1.4)
    mix = fft_bandpass(mix, 48.0, 3200.0, order=2.2)
    mix = temple_reverb(mix, rt60=0.52, wet=0.20, predelay_ms=10.0, bright=2400.0, seed=2520)
    write_wav("cable_spark", fade_edges(mix, 1.0, 26.0), peak_db=-1.6)


# ==============================================================================
# 5. DEEP WARM ORCHESTRAL VICTORY STINGERS & AMBIENT TEMPLE THEME
# ==============================================================================

def _brass_voice(t: np.ndarray, freq: float, env: np.ndarray, brightness: float = 0.65, vibrato_hz: float = 4.6, detune_cents: float = 0.0) -> np.ndarray:
    f = freq * (2.0 ** (detune_cents / 1200.0))
    vib = 1.0 + 0.0030 * np.sin(2.0 * np.pi * vibrato_hz * t) * np.minimum(1.0, t / 0.45)
    ph = 2.0 * np.pi * np.cumsum(f * vib) / SR
    sig = np.zeros_like(t)
    for k in range(1, 9):
        if f * k > SR * 0.35:
            break
        k_weight = (1.0 / (k ** (1.32 - 0.32 * brightness))) * (env ** (0.45 + 0.15 * k))
        sig += k_weight * np.sin(k * ph + k * 0.25)
    return sig


def _string_voice(t: np.ndarray, freq: float, env: np.ndarray, detune_cents: float = 0.0, seed: int = 1) -> np.ndarray:
    rng = np.random.default_rng(seed)
    out = np.zeros_like(t)
    for c_off in (-7.0, 0.0, 6.5):
        f = freq * (2.0 ** ((detune_cents + c_off) / 1200.0))
        vib_f = float(rng.uniform(4.7, 5.4))
        vib = 1.0 + 0.0038 * np.sin(2.0 * np.pi * vib_f * t + rng.uniform(0, 6.28)) * np.minimum(1.0, t / 0.35)
        ph = 2.0 * np.pi * np.cumsum(f * vib) / SR
        v = np.zeros_like(t)
        for k in range(1, 7):
            if f * k > SR * 0.35:
                break
            v += (1.0 / (k ** 1.48)) * np.sin(k * ph + k * 0.4)
        out += v / 3.0
    return out * env


def _timpani_hit(buf: np.ndarray, start_s: float, freq: float, amp: float = 0.9, decay: float = 2.4, rng: np.random.Generator | None = None) -> None:
    i0 = int(start_s * SR)
    if i0 >= buf.size:
        return
    rem = buf.size - i0
    t = np.arange(rem) / SR
    f_t = freq * (1.0 + 0.15 * np.exp(-t * 26.0))
    ph = 2.0 * np.pi * np.cumsum(f_t) / SR
    atk = np.minimum(1.0, t / 0.006)
    drum = (
        0.78 * np.sin(ph) * np.exp(-t * decay)
        + 0.28 * np.sin(ph * 1.504) * np.exp(-t * (decay * 1.6))
        + 0.12 * np.sin(ph * 1.985) * np.exp(-t * (decay * 2.4))
    ) * atk
    if rng is not None:
        mallet = fft_bandpass(rng.standard_normal(rem), 65.0, 340.0) * np.exp(-t * 44.0) * 0.28
        drum += mallet
    buf[i0:] += soft_clip(drum, 1.35) * amp


def gen_victory_jedi() -> None:
    """Warm, deep, noble Jedi Orchestral Resolution (Low Cellos, Rich French Horns & Concert Timpani in D — NO high tinkling!)."""
    dur = 4.30
    n = int(SR * dur)
    rng = np.random.default_rng(2601)
    mix = np.zeros(n, dtype=np.float64)
    pn = pink_noise(n, rng)

    # Shifted down into warm cello/French horn heroic register (Bb1 -> C2 -> D2!)
    chords = [
        (0.00, 1.35, [58.27, 116.54, 174.61, 233.08], 0.56),
        (0.92, 1.25, [65.41, 130.81, 196.00, 261.63], 0.70),
        (1.80, 2.45, [36.71, 73.42, 110.00, 146.83, 185.00, 220.00, 293.66], 0.96),
    ]
    for c_idx, (t0, clen, freqs, gain) in enumerate(chords):
        i0 = int(t0 * SR)
        seg_n = min(n - i0, int(clen * SR))
        ts = np.arange(seg_n) / SR
        atk = np.minimum(1.0, ts / (0.34 if c_idx < 2 else 0.18)) ** 1.3
        rel = np.exp(-np.maximum(0.0, ts - clen * 0.36) * (2.5 if c_idx < 2 else 1.42))
        env = atk * rel * gain
        seg = np.zeros(seg_n)
        for fi, f in enumerate(freqs):
            seg += _string_voice(ts, f, env, detune_cents=(fi - 2) * 3.5, seed=2601 + c_idx * 10 + fi) * 0.30
            if fi < 4:
                seg += _brass_voice(ts, f, env, brightness=0.58 if c_idx < 2 else 0.74, detune_cents=(fi - 1) * 4.0) * 0.28
        seg += fft_bandpass(pn[i0:i0 + seg_n], 320.0, 1200.0) * env * 0.03
        mix[i0:i0 + seg_n] += seg

    # Warm low French horn Force motif (D3 -> E3 -> F#3 / A3)
    melody = [
        (0.06, 0.95, 146.83, 0.62),
        (0.95, 0.92, 164.81, 0.74),
        (1.82, 2.35, 185.00, 0.88),
        (1.86, 2.25, 220.00, 0.68),
    ]
    for _, (t0, mlen, mf, mg) in enumerate(melody):
        i0 = int(t0 * SR)
        seg_n = min(n - i0, int(mlen * SR))
        ts = np.arange(seg_n) / SR
        env = (np.minimum(1.0, ts / 0.16) ** 1.2) * np.exp(-np.maximum(0.0, ts - mlen * 0.32) * 1.50) * mg
        mix[i0:i0 + seg_n] += _brass_voice(ts, mf, env, brightness=0.76, vibrato_hz=4.9, detune_cents=2.5) * 0.44

    # Deep cathedral timpani crescendo roll into rich D2 arrival
    for ri in range(8):
        _timpani_hit(mix, 0.88 + ri * 0.11, 73.42, amp=0.11 + ri * 0.04, decay=5.2, rng=rng)
    _timpani_hit(mix, 1.80, 55.00, amp=0.90, decay=1.75, rng=rng)

    mix = fft_bandpass(mix, 28.0, 2400.0, order=2.0)
    mix = temple_reverb(mix, rt60=1.80, wet=0.38, predelay_ms=26.0, bright=2100.0, seed=2601)
    write_wav("victory_jedi", fade_edges(mix, 14.0, 200.0), peak_db=-1.2)


def gen_victory_trooper() -> None:
    """Deep ominous 501st / Operation Knightfall Contrabass Brass & War-Drums Fanfare (warmer, heavier sub-brass)."""
    dur = 4.20
    n = int(SR * dur)
    rng = np.random.default_rng(2620)
    mix = np.zeros(n, dtype=np.float64)

    chords = [
        (0.00, 0.98, [36.71, 73.42, 110.00, 146.83, 174.61], 0.82),
        (0.86, 0.96, [38.89, 77.78, 116.54, 155.56, 196.00], 0.88),
        (1.72, 2.40, [36.71, 73.42, 110.00, 146.83, 174.61, 220.00], 1.00),
    ]
    for c_idx, (t0, clen, freqs, gain) in enumerate(chords):
        i0 = int(t0 * SR)
        seg_n = min(n - i0, int(clen * SR))
        ts = np.arange(seg_n) / SR
        atk = np.minimum(1.0, ts / 0.085)
        rel = np.exp(-np.maximum(0.0, ts - clen * 0.35) * (2.4 if c_idx < 2 else 1.45))
        env = atk * rel * gain
        seg = np.zeros(seg_n)
        for fi, f in enumerate(freqs):
            seg += _brass_voice(ts, f, env, brightness=0.84, vibrato_hz=4.0, detune_cents=(fi - 2) * 4.5) * 0.38
            if fi >= 2:
                seg += _string_voice(ts, f, env, detune_cents=(fi - 2) * 3.0, seed=2620 + c_idx * 10 + fi) * 0.16
        mix[i0:i0 + seg_n] += soft_clip(seg, 1.35)

    _timpani_hit(mix, 0.00, 65.41, amp=0.86, decay=2.7, rng=rng)
    _timpani_hit(mix, 0.86, 69.30, amp=0.92, decay=2.5, rng=rng)
    _timpani_hit(mix, 1.52, 65.41, amp=0.68, decay=4.0, rng=rng)
    _timpani_hit(mix, 1.72, 49.00, amp=1.10, decay=1.6, rng=rng)

    mix = fft_bandpass(mix, 26.0, 2200.0, order=2.0)
    mix = temple_reverb(mix, rt60=1.75, wet=0.38, predelay_ms=28.0, bright=1900.0, seed=2620)
    write_wav("victory_trooper", fade_edges(mix, 6.0, 180.0), peak_db=-1.0)


def gen_temple_ambient_theme() -> None:
    """Deep, warm 24s seamless dark nocturnal orchestral fallback ambient bed (Low Cello choir + dark Horn)."""
    loop_dur = 24.0
    xfade = 2.0
    dur = loop_dur + xfade
    n = int(SR * dur)
    rng = np.random.default_rng(2700)
    mix = np.zeros(n, dtype=np.float64)

    bars = [
        (55.00, 73.42, 110.00, 146.83, 174.61),
        (58.27, 87.31, 116.54, 146.83, 174.61),
        (49.00, 98.00, 116.54, 146.83, 196.00),
        (55.00, 82.41, 110.00, 146.83, 164.81),
    ]
    bar_len = 6.0
    for b_idx in range(5):
        freqs = bars[b_idx % 4]
        t0 = b_idx * bar_len
        if t0 >= dur:
            break
        seg_len = min(dur - t0, bar_len + 1.4)
        i0 = int(t0 * SR)
        seg_n = min(n - i0, int(seg_len * SR))
        ts = np.arange(seg_n) / SR
        u = ts / seg_len
        env = np.sin(np.pi * u) ** 1.15
        seg = np.zeros(seg_n)
        for fi, f in enumerate(freqs):
            seg += _string_voice(ts, f, env, detune_cents=(fi - 2) * 3.0, seed=2700 + b_idx * 10 + fi) * 0.24
        seg += _brass_voice(ts, freqs[1], env * 0.55, brightness=0.40, vibrato_hz=4.2) * 0.18
        mix[i0:i0 + seg_n] += seg

    air = fft_bandpass(pink_noise(n, rng), 55.0, 260.0) * 0.045
    mix = fft_bandpass(mix + air, 28.0, 1800.0, order=2.0)
    mix = temple_reverb(mix, rt60=1.8, wet=0.34, predelay_ms=24.0, bright=1600.0, seed=2700)
    looped = make_seamless_loop(mix, xfade_sec=xfade)
    write_wav("temple_ambient_theme", looped, peak_db=-3.0)


# ==============================================================================
# 6. BATTLEFRONT II (2017) TROOPER COMBAT & TACTICAL SFX PACK (v1.22.0)
# ==============================================================================

def _clean_v1220_edges(x: np.ndarray, fi_ms: float = 1.0, fo_ms: float = 18.0) -> np.ndarray:
    """Zero-mean before and after fade_edges so short transient WAVs have click-free 0.0 endpoints."""
    y = fade_edges(x - np.mean(x), fi_ms=fi_ms, fo_ms=fo_ms)
    return y


def gen_hitmarker_body() -> None:
    """Ultra-crisp, tactile BF2 low-mid mechanical tick/thud (180 Hz damped thud + 1150 Hz ceramic click, zero shrill beep)."""
    dur = 0.056
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(4201)
    pn = pink_noise(n, rng)
    wn = rng.standard_normal(n)

    # 1. Tactile low-mid damped transient centered around 180 Hz (210 -> 168 Hz tight drop)
    f_thud = 168.0 + 44.0 * np.exp(-t * 155.0)
    ph_thud = 2.0 * np.pi * np.cumsum(f_thud) / SR
    thud = np.sin(ph_thud) * np.minimum(1.0, t / 0.0006) * np.exp(-t * 92.0) * 0.82
    thud_body = fft_bandpass(pn, 130.0, 460.0, order=2.2) * np.minimum(1.0, t / 0.0006) * np.exp(-t * 120.0) * 0.58

    # 2. Crisp muted ceramic click at 1150 Hz (distinct tactile tick under rapid DC-15S gunfire, zero shrill beep)
    ceramic = np.zeros(n, dtype=np.float64)
    add_modal_burst(ceramic, 0.0004, [
        (1150.0, 1.15, 138.0),
        (1580.0, 0.34, 195.0),
        (690.0, 0.38, 130.0),
    ], rng)
    click_snap = fft_bandpass(wn, 820.0, 2200.0, order=2.2) * np.minimum(1.0, t / 0.0004) * np.exp(-t * 205.0) * 0.85

    mix = soft_clip(thud + thud_body + ceramic + click_snap, 1.32)
    mix = fft_bandpass(mix, 75.0, 2550.0, order=2.8)
    write_wav("hitmarker_body", _clean_v1220_edges(mix, 0.4, 9.0), peak_db=-1.6)


def gen_hitmarker_headshot() -> None:
    """Iconic BF2 metallic-ceramic crit dink: double resonant damped chime (920 + 1780 Hz detuned) + crisp snap."""
    dur = 0.112
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(4202)
    pn = pink_noise(n, rng)
    wn = rng.standard_normal(n)

    # 1. Crisp front-edge transient snap + compact low-mid tactile punch
    snap = fft_bandpass(wn, 820.0, 2750.0, order=2.0) * np.minimum(1.0, t / 0.0004) * np.exp(-t * 215.0) * 0.65
    f_punch = 135.0 + 62.0 * np.exp(-t * 120.0)
    punch = np.sin(2.0 * np.pi * np.cumsum(f_punch) / SR) * np.minimum(1.0, t / 0.0008) * np.exp(-t * 72.0) * 0.52
    grit = fft_bandpass(pn, 220.0, 900.0, order=2.0) * np.exp(-t * 130.0) * 0.32

    # 2. Double resonant damped metallic-ceramic chime (920 Hz + 1780 Hz slightly detuned)
    chime = np.zeros(n, dtype=np.float64)
    add_modal_burst(chime, 0.0006, [
        (920.0, 0.68, 31.0),
        (931.0, 0.28, 35.0),
        (1780.0, 0.54, 40.0),
        (1796.0, 0.22, 44.0),
        (2410.0, 0.14, 72.0),
    ], rng)
    # Articulated micro double-dink accent at +16 ms for rewarding headshot definition
    add_modal_burst(chime, 0.0165, [
        (926.0, 0.44, 28.0),
        (1788.0, 0.38, 36.0),
        (1380.0, 0.14, 48.0),
    ], rng)

    mix = soft_clip(snap + punch + grit + chime * 0.92, 1.25)
    mix = fft_bandpass(mix, 85.0, 3100.0, order=2.6)
    write_wav("hitmarker_headshot", _clean_v1220_edges(mix, 0.4, 16.0), peak_db=-1.4)


def gen_kill_confirm() -> None:
    """Iconic BF2 elimination ching-thud: tight deep sub-thump (95->52 Hz) + two-tone lock-click & brass-titanium ping (680->1020 Hz)."""
    dur = 0.212
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(4203)

    # 1. Tight deep sub-thump (95 -> 52 Hz) with warm 2nd harmonic
    f_sub = 52.0 + 43.0 * np.exp(-t * 36.0)
    ph_sub = 2.0 * np.pi * np.cumsum(f_sub) / SR
    sub_env = np.minimum(1.0, t / 0.0018) * np.exp(-t * 19.5)
    sub = soft_clip((0.86 * np.sin(ph_sub) + 0.24 * np.sin(ph_sub * 2.0)) * sub_env, 1.55, asym=0.04)

    # 2. Restrained mechanical two-stage lock-click
    lock1 = _steel_click(n, t, 0.001, rng, body_hz=520.0, weight=0.46, dry_decay=185.0)
    lock2 = _steel_click(n, t, 0.045, rng, body_hz=680.0, weight=0.40, dry_decay=175.0)

    # 3. Clean damped brass-titanium harmonic ping (680 Hz -> 1020 Hz perfect fifth)
    ping = np.zeros(n, dtype=np.float64)
    add_modal_burst(ping, 0.0015, [
        (680.0, 0.56, 27.0),
        (684.5, 0.18, 32.0),
        (1364.0, 0.22, 44.0),
        (340.0, 0.20, 30.0),
    ], rng)
    add_modal_burst(ping, 0.046, [
        (1020.0, 0.66, 17.5),
        (1026.0, 0.22, 20.5),
        (2045.0, 0.19, 36.0),
        (510.0, 0.22, 22.0),
    ], rng)

    mix = soft_clip(sub * 1.15 + lock1 + lock2 + ping * 0.88, 1.25)
    mix = fft_bandpass(mix, 36.0, 3200.0, order=2.5)
    mix = temple_reverb(mix, rt60=0.22, wet=0.07, predelay_ms=6.0, bright=1900.0, seed=4203)
    write_wav("kill_confirm", _clean_v1220_edges(mix, 0.6, 26.0), peak_db=-1.2)


def gen_thermal_detonator_throw() -> None:
    """Thumb-slider mechanical arming snap-click followed by a clean pressurized low-mid air whoosh."""
    dur = 0.285
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(4204)
    pn = pink_noise(n, rng)
    bn = brown_noise(n, rng)

    # 1. Thumb-slider mechanical arming rail slide + crisp detent snap-click (0..65 ms)
    rail = fft_bandpass(pn, 620.0, 2350.0, order=2.0) * np.exp(-((t - 0.019) / 0.011) ** 2) * 0.44
    snap1 = _steel_click(n, t, 0.032, rng, body_hz=610.0, weight=0.95, dry_decay=155.0)
    snap2 = _steel_click(n, t, 0.050, rng, body_hz=900.0, weight=0.52, dry_decay=195.0)
    shell_ring = np.zeros(n, dtype=np.float64)
    add_modal_burst(shell_ring, 0.033, [
        (1460.0, 0.20, 82.0),
        (2640.0, 0.10, 115.0),
    ], rng)

    # 2. Clean pressurized low-mid air whoosh (0.065..0.275 s)
    u_w = np.clip((t - 0.062) / 0.210, 0.0, 1.0)
    w_mask = ((t >= 0.062) & (t <= 0.275)).astype(np.float64)
    arc = (np.sin(np.pi * u_w) ** 1.35) * w_mask
    whoosh_f = 185.0 + 760.0 * arc
    whoosh_mid = time_varying_bandpass(pn, whoosh_f, q=1.55) * arc * 1.08
    whoosh_low = fft_bandpass(bn, 52.0, 250.0, order=2.2) * arc * 0.85
    whoosh_air = fft_bandpass(pn, 880.0, 2200.0, order=2.0) * (arc ** 1.75) * 0.30

    mix = soft_clip(rail + snap1 + snap2 + shell_ring + whoosh_mid + whoosh_low + whoosh_air, 1.28)
    mix = fft_bandpass(mix, 42.0, 3000.0, order=2.4)
    write_wav("thermal_detonator_throw", fade_edges(mix, 1.0, 26.0), peak_db=-1.5)


def gen_thermal_detonator_bounce() -> None:
    """Solid machined titanium sphere clink/ring on stone marble (1420/2680/3890 Hz inharmonic modes + 35 ms stone thud)."""
    dur = 0.174
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(4205)
    pn = pink_noise(n, rng)
    wn = rng.standard_normal(n)

    # 1. Short ~35 ms dense marble stone impact thud + contact impulse
    f_stone = 96.0 + 98.0 * np.exp(-t * 88.0)
    stone_thud = np.sin(2.0 * np.pi * np.cumsum(f_stone) / SR) * np.minimum(1.0, t / 0.0008) * np.exp(-t * 76.0) * 1.15
    stone_grit = fft_bandpass(pn, 180.0, 1380.0, order=2.0) * np.minimum(1.0, t / 0.0006) * np.exp(-t * 90.0) * 0.95
    contact_tick = fft_bandpass(wn, 1200.0, 4200.0, order=2.0) * np.minimum(1.0, t / 0.0003) * np.exp(-t * 280.0) * 0.68

    # 2. Machined titanium sphere inharmonic modal partials (1420, 2680, 3890 Hz + seam doublets)
    titanium = np.zeros(n, dtype=np.float64)
    add_modal_burst(titanium, 0.0005, [
        (785.0, 0.24, 62.0),
        (1420.0, 0.64, 25.0),
        (1433.0, 0.22, 29.0),
        (2680.0, 0.54, 31.0),
        (2697.0, 0.20, 35.0),
        (3890.0, 0.40, 42.0),
    ], rng)
    # Subtle micro-chatter second contact as heavy sphere settles on marble (+31 ms)
    add_modal_burst(titanium, 0.031, [
        (1424.0, 0.16, 48.0),
        (2686.0, 0.12, 58.0),
        (3896.0, 0.09, 72.0),
    ], rng)

    mix = soft_clip(stone_thud + stone_grit + contact_tick + titanium * 0.92, 1.30)
    mix = fft_bandpass(mix, 55.0, 4800.0, order=2.4)
    mix = temple_reverb(mix, rt60=0.28, wet=0.10, predelay_ms=6.0, bright=2800.0, seed=4205)
    write_wav("thermal_detonator_bounce", _clean_v1220_edges(mix, 0.4, 22.0), peak_db=-1.6)


def gen_thermal_detonator_beep() -> None:
    """Iconic Star Wars Thermal Detonator ominous dual-harmonic pulse (540 + 810 Hz FM growl + crisp envelope; pitch-shifted in code)."""
    dur = 0.140
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(4206)
    pn = pink_noise(n, rng)

    # Taut sci-fi emitter pulse envelope (crisp 2.2 ms attack, solid hold to ~88 ms, controlled decay)
    atk = np.minimum(1.0, t / 0.0022)
    rel = np.where(t < 0.088, 1.0, np.exp(-(t - 0.088) * 52.0))
    # Subtle pulsing mechanical modulation inside the hold
    shimmer = 0.90 + 0.10 * np.sin(2.0 * np.pi * 45.0 * t)
    env = atk * rel * shimmer

    # Sub-harmonic FM growl modulator at 135 Hz (540/4 = 810/6 = 135 Hz) + slight pitch warble
    warble = 1.0 + 0.0045 * np.sin(2.0 * np.pi * 28.0 * t)
    fm_idx = 0.26 + 0.24 * np.exp(-t * 28.0)
    fm_mod = np.sin(2.0 * np.pi * 135.0 * t)
    ph_540 = 2.0 * np.pi * np.cumsum(540.0 * warble) / SR + fm_idx * fm_mod
    ph_810 = 2.0 * np.pi * np.cumsum(810.0 * warble) / SR + (fm_idx * 1.15) * fm_mod
    ph_270 = 2.0 * np.pi * np.cumsum(270.0 * warble) / SR + (fm_idx * 0.45) * fm_mod

    tone = (
        0.68 * np.sin(ph_540)
        + 0.48 * np.sin(ph_810 + 0.35)
        + 0.24 * np.sin(ph_270)
        + 0.14 * np.sin(ph_540 * 2.0 + 0.7)
    ) * env

    # Micro electronic relay switch tick at onset & off-edge (hardware emitter feel)
    tick_on = fft_bandpass(pn, 620.0, 2250.0, order=2.0) * np.exp(-t * 260.0) * np.minimum(1.0, t / 0.0004) * 0.30
    t_off = np.maximum(0.0, t - 0.088)
    tick_off = fft_bandpass(pn, 550.0, 1900.0, order=2.0) * np.exp(-t_off * 240.0) * (t >= 0.088) * 0.16

    mix = soft_clip(tone + tick_on + tick_off, 1.55, asym=0.05)
    # Keep upper spectrum restrained so upward pitch-shifting near fuse=0 stays ominous, never shrill
    mix = fft_bandpass(mix, 135.0, 2550.0, order=2.6)
    write_wav("thermal_detonator_beep", fade_edges(mix, 1.2, 16.0), peak_db=-1.8)


def gen_thermal_detonator_explode() -> None:
    """Authentic Star Wars Thermal Detonator blast: 55 ms vacuum-suck implosion (180->45 Hz) into seismic concussive boom & shrapnel."""
    dur = 1.65
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(4207)
    pn = pink_noise(n, rng)
    bn = brown_noise(n, rng)
    wn = rng.standard_normal(n)

    # 1. 55 ms vacuum-suck bass implosion sweep (180 -> 45 Hz) + inward suction rush
    t_imp = 0.055
    u_imp = np.clip(t / t_imp, 0.0, 1.0)
    imp_choke = np.clip((t_imp - t) / 0.0026, 0.0, 1.0) * (t < t_imp)
    f_imp = 45.0 + 135.0 * ((1.0 - u_imp) ** 1.40)
    ph_imp = 2.0 * np.pi * np.cumsum(f_imp) / SR
    imp_sub = (0.76 * np.sin(ph_imp) + 0.32 * np.sin(ph_imp * 2.0)) * (u_imp ** 1.35) * imp_choke * 1.15
    imp_suck = time_varying_bandpass(pn, 1550.0 * (1.0 - 0.80 * u_imp) + 220.0, q=1.7) * (u_imp ** 1.65) * imp_choke * 0.95

    # 2. MASSIVE seismic sub-bass concussive blast at t = 0.056 s (38..110 Hz punch)
    t_det = 0.056
    ct = np.maximum(0.0, t - t_det)
    dg = (t >= t_det).astype(np.float64)
    f_boom = 38.0 + 72.0 * np.exp(-ct * 13.5)
    ph_boom = 2.0 * np.pi * np.cumsum(f_boom) / SR
    # Immediate sledgehammer detonation peak at t=0.058..0.090s, decaying smoothly into seismic roll
    sub_env = np.minimum(1.0, ct / 0.0022) * (0.78 * np.exp(-ct * 6.8) + 0.32 * np.exp(-ct * 2.15)) * dg
    sub_blast = soft_clip(
        (0.86 * np.sin(ph_boom) + 0.38 * np.sin(ph_boom * 1.99) + 0.16 * np.sin(ph_boom * 2.97)),
        1.85, asym=0.05,
    ) * sub_env

    # 3. Visceral detonation crack transient + rich broadband shaped shockwave roar (amplitude-controlled before envelope)
    flash_raw = fft_bandpass(wn, 200.0, 3800.0, order=1.8)
    flash_raw /= max(1e-6, float(np.std(flash_raw)))
    flash = soft_clip(flash_raw * 0.55, 1.35) * np.minimum(1.0, ct / 0.0008) * np.exp(-ct * 36.0) * dg * 1.35

    roar_f = 1400.0 * np.exp(-ct * 4.2) + 160.0
    roar_raw = time_varying_bandpass(pn, roar_f, q=0.88)
    roar_raw /= max(1e-6, float(np.std(roar_raw)))
    shock_roar = soft_clip(roar_raw * 0.52, 1.45) * np.minimum(1.0, ct / 0.0035) * np.exp(-ct * 2.75) * dg * 1.05

    mid_raw = fft_bandpass(pn, 180.0, 1450.0, order=1.8)
    mid_raw /= max(1e-6, float(np.std(mid_raw)))
    mid_blast = soft_clip(mid_raw * 0.50, 1.35) * np.minimum(1.0, ct / 0.0025) * np.exp(-ct * 5.2) * dg * 0.95

    seis_raw = fft_bandpass(bn, 32.0, 150.0, order=2.4)
    seis_raw /= max(1e-6, float(np.std(seis_raw)))
    seismic_tail = soft_clip(seis_raw * 0.55, 1.6) * np.minimum(1.0, ct / 0.006) * np.exp(-ct * 2.35) * dg * 0.68

    # 4. Warm filtered plasma crackle (0.06..0.92 s)
    crackle_lfo = fft_bandpass(rng.standard_normal(n), 3.0, 28.0, order=2.0)
    crackle_mod = np.clip(0.55 + 0.75 * np.tanh(crackle_lfo * 1.8), 0.0, 1.4)
    plasma_raw = fft_bandpass(pn, 540.0, 2850.0, order=2.0)
    plasma_raw /= max(1e-6, float(np.std(plasma_raw)))
    plasma_bed = plasma_raw * crackle_mod * np.minimum(1.0, ct / 0.008) * np.exp(-ct * 3.1) * dg * 0.24
    plasma_pops = np.zeros(n, dtype=np.float64)
    for pt in rng.uniform(0.065, 0.88, size=42):
        i0 = int(pt * SR)
        plen = int(SR * rng.uniform(0.005, 0.018))
        if i0 + plen >= n:
            continue
        tp = np.arange(plen) / SR
        fc = float(rng.uniform(620.0, 2600.0))
        decay = float(rng.uniform(140.0, 360.0))
        amp = float(rng.uniform(0.14, 0.36)) * math.exp(-(pt - t_det) * 2.5)
        burst = (0.45 * np.sin(2.0 * np.pi * fc * tp) + 0.55 * pn[i0:i0 + plen]) * np.exp(-tp * decay) * np.minimum(1.0, tp / 0.0006)
        plasma_pops[i0:i0 + plen] += burst * amp
    plasma_pops = fft_bandpass(plasma_pops, 480.0, 2950.0, order=2.0)

    # 5. Falling marble rubble & metallic shrapnel tail (0.22..1.54 s)
    debris = np.zeros(n, dtype=np.float64)
    for dt_hit in rng.uniform(0.24, 1.44, size=18):
        i0 = int(dt_hit * SR)
        dlen = int(SR * rng.uniform(0.018, 0.055))
        if i0 + dlen >= n:
            continue
        td = np.arange(dlen) / SR
        amp = float(rng.uniform(0.10, 0.26)) * math.exp(-(dt_hit - 0.22) * 1.55)
        f_ch = float(rng.uniform(110.0, 280.0))
        chunk = (
            0.55 * np.sin(2.0 * np.pi * f_ch * td) * np.exp(-td * 58.0)
            + 0.45 * pn[i0:i0 + dlen] * np.exp(-td * 76.0)
        ) * np.minimum(1.0, td / 0.001)
        debris[i0:i0 + dlen] += chunk * amp
    debris = fft_bandpass(debris, 85.0, 1050.0, order=2.0)
    shrapnel = np.zeros(n, dtype=np.float64)
    for st_hit in rng.uniform(0.26, 1.38, size=10):
        base_f = float(rng.uniform(1350.0, 2450.0))
        amp = float(rng.uniform(0.04, 0.10)) * math.exp(-(st_hit - 0.24) * 1.65)
        add_modal_burst(shrapnel, st_hit, [
            (base_f, amp, 58.0),
            (base_f * 1.78, amp * 0.55, 84.0),
        ], rng)

    mix = (
        imp_sub * 0.65 + imp_suck * 0.48
        + sub_blast * 1.65
        + flash * 1.25
        + shock_roar * 0.95
        + mid_blast * 0.85
        + seismic_tail * 0.72
        + plasma_bed + plasma_pops * 0.55
        + debris * 0.48 + shrapnel * 0.42
    )
    # Keep headroom into soft_clip so the detonation impact hits peak immediately after the 55 ms implosion
    mix = soft_clip(mix * 0.36, 1.35)
    mix = fft_bandpass(mix, 28.0, 4200.0, order=2.4)
    mix = temple_reverb(mix, rt60=1.18, wet=0.22, predelay_ms=16.0, bright=1850.0, seed=4207)
    # Strictly <= -0.8 dBFS (-1.0 dBFS ceiling, zero digital clipping)
    write_wav("thermal_detonator_explode", _clean_v1220_edges(mix, 2.0, 85.0), peak_db=-1.0)


def gen_scan_dart_ping() -> None:
    """Tactile launcher thwip followed by deep atmospheric Star Wars holographic recon sonar sweep (260->780->340 Hz + shimmer)."""
    dur = 0.90
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(4208)
    pn = pink_noise(n, rng)
    bn = brown_noise(n, rng)

    # 1. Tactile dart-launcher pneumatic thwip (0..82 ms)
    latch = _steel_click(n, t, 0.002, rng, body_hz=470.0, weight=0.62, dry_decay=165.0)
    f_kick = 62.0 + 82.0 * np.exp(-t * 68.0)
    kick = np.sin(2.0 * np.pi * np.cumsum(f_kick) / SR) * np.minimum(1.0, t / 0.001) * np.exp(-t * 54.0) * 0.58
    thwip_f = 310.0 + 1280.0 * np.exp(-t * 46.0)
    thwip = time_varying_bandpass(pn, thwip_f, q=1.75) * np.minimum(1.0, t / 0.002) * np.exp(-t * 34.0) * 0.92

    # 2. Holographic recon sonar sweep (0.074..0.88 s): smooth 260 -> 780 -> 340 Hz curve
    t0 = 0.074
    ts = np.maximum(0.0, t - t0)
    sg = (t >= t0).astype(np.float64)
    us = np.clip(ts / 0.78, 0.0, 1.0)
    peak_u = 0.34
    sweep_f = np.where(
        us < peak_u,
        260.0 + 520.0 * (0.5 - 0.5 * np.cos(np.pi * us / peak_u)),
        340.0 + 440.0 * (0.5 + 0.5 * np.cos(np.pi * (us - peak_u) / (1.0 - peak_u))),
    )

    sonar_env = np.minimum(1.0, ts / 0.028) * np.exp(-ts * 2.55) * sg
    holo_pulse = 0.88 + 0.12 * np.sin(2.0 * np.pi * 11.5 * ts)

    # Sweeping resonant filter over textured air + subtle low holo-pulse train
    pulse_src = pn * 0.78 + 0.22 * np.tanh(np.sin(2.0 * np.pi * 65.0 * ts) * 2.4)
    res_sweep = time_varying_bandpass(pulse_src, sweep_f, q=3.8) * sonar_env * holo_pulse * 1.15

    # Deep tracking tonal sonar core + warm sub-octave
    ph_main = 2.0 * np.pi * np.cumsum(sweep_f) / SR
    ph_sub = 2.0 * np.pi * np.cumsum(sweep_f * 0.5) / SR
    sonar_core = (0.58 * np.sin(ph_main) + 0.34 * np.sin(ph_sub + 0.4)) * sonar_env * holo_pulse * 0.78

    # Clean holographic harmonic shimmer tail (blooms slightly after sweep apex, zero harsh whine)
    shimmer_env = np.minimum(1.0, np.maximum(0.0, ts - 0.08) / 0.12) * np.exp(-ts * 2.1) * sg
    ph_5th_a = 2.0 * np.pi * np.cumsum(sweep_f * 1.5 - 2.5) / SR
    ph_5th_b = 2.0 * np.pi * np.cumsum(sweep_f * 1.5 + 2.5) / SR
    ph_oct = 2.0 * np.pi * np.cumsum(sweep_f * 2.0) / SR
    shimmer = (
        0.34 * np.sin(ph_5th_a)
        + 0.34 * np.sin(ph_5th_b + 1.1)
        + 0.18 * np.sin(ph_oct + 0.5)
    ) * shimmer_env * 0.46

    # Deep atmospheric sub-bed under the scan pulse
    sub_bed = fft_bandpass(bn, 42.0, 185.0, order=2.2) * sonar_env * 0.48

    mix = soft_clip(latch + kick + thwip + res_sweep + sonar_core + shimmer + sub_bed, 1.25)
    mix = fft_bandpass(mix, 44.0, 2900.0, order=2.4)
    mix = temple_reverb(mix, rt60=0.72, wet=0.22, predelay_ms=14.0, bright=2050.0, seed=4208)
    write_wav("scan_dart_ping", fade_edges(mix, 1.5, 55.0), peak_db=-1.4)


def _ptt_squelch(n: int, t: np.ndarray, t0: float, rng: np.random.Generator, dur_s: float = 0.022, gain: float = 0.65, bright_hi: float = 2350.0) -> np.ndarray:
    """Authentic military Push-To-Talk helmet-comm squelch burst + micro transceiver detent click."""
    dt = np.maximum(0.0, t - t0)
    mask = ((t >= t0) & (t <= t0 + dur_s)).astype(np.float64)
    wn = rng.standard_normal(n)
    pn = pink_noise(n, rng)
    # Sharp PTT carrier open/close static burst strictly inside comm bandwidth
    burst_env = np.minimum(1.0, dt / 0.0012) * np.clip((dur_s - dt) / 0.0045, 0.0, 1.0) * mask
    static_burst = fft_bandpass(wn, 540.0, bright_hi, order=2.6) * burst_env * 0.85
    # Crisp micro PTT switch click
    click = fft_bandpass(pn, 620.0, 2200.0, order=2.2) * np.exp(-dt * 280.0) * (t >= t0) * 0.72
    return (static_burst + click) * gain


def _clone_voice_cadence(
    n: int,
    t: np.ndarray,
    rng: np.random.Generator,
    syllables: list[tuple[float, float, float, float, float, float, float, float]],
) -> np.ndarray:
    """Formant-shaped synthetic Clone helmet-comm speech cadence (zero cheesy TTS — gravelly 501st radio harmonics).

    Each syllable tuple: (t_start, t_end, f0_start, f0_end, f1_start, f1_end, f2_start, f2_end).
    """
    pn = pink_noise(n, rng)
    wn = rng.standard_normal(n)
    # Continuous pitch & formant trajectories across the utterance
    f0 = np.full(n, 122.0, dtype=np.float64)
    f1 = np.full(n, 520.0, dtype=np.float64)
    f2 = np.full(n, 1250.0, dtype=np.float64)
    amp_env = np.zeros(n, dtype=np.float64)
    consonants = np.zeros(n, dtype=np.float64)

    for t_a, t_b, p_a, p_b, f1_a, f1_b, f2_a, f2_b in syllables:
        i_a = max(0, min(n, int(t_a * SR)))
        i_b = max(0, min(n, int(t_b * SR)))
        if i_b <= i_a + 4:
            continue
        seg_n = i_b - i_a
        u = np.linspace(0.0, 1.0, seg_n)
        f0[i_a:i_b] = p_a + (p_b - p_a) * u
        f1[i_a:i_b] = f1_a + (f1_b - f1_a) * u
        f2[i_a:i_b] = f2_a + (f2_b - f2_a) * u
        # Asymmetric natural speech syllable envelope (quick consonant attack, warm vowel body, crisp release)
        s_env = (np.minimum(1.0, u / 0.14) ** 0.85) * (np.minimum(1.0, (1.0 - u) / 0.24) ** 1.1)
        amp_env[i_a:i_b] = np.maximum(amp_env[i_a:i_b], s_env)
        # Brief consonant plosive/fricative onset burst (14 ms)
        dt_c = np.maximum(0.0, t - t_a)
        c_mask = (t >= t_a).astype(np.float64)
        consonants += fft_bandpass(wn, 950.0, 2320.0, order=2.0) * np.exp(-dt_c * 175.0) * c_mask * 0.28

    # Natural organic glottal jitter so vocal cord harmonics never sound robotic/flat
    jitter = 1.0 + 0.012 * fft_bandpass(rng.standard_normal(n), 4.0, 26.0, order=2.0)
    ph = 2.0 * np.pi * np.cumsum(f0 * jitter) / SR
    glottal = np.zeros(n, dtype=np.float64)
    for k in range(1, 17):
        glottal += (1.0 / (k ** 1.32)) * np.sin(k * ph + k * 0.35)
    glottal = soft_clip(glottal, 1.45, asym=0.08)

    # Mix subtle husky breath aspiration into the glottal source
    src = (glottal * 0.82 + pn * 0.22) * amp_env

    # Three-formant male vocal tract filter bank
    v_f1 = time_varying_bandpass(src, f1, q=3.4) * 0.88
    v_f2 = time_varying_bandpass(src, f2, q=4.2) * 0.72
    v_f3 = fft_bandpass(src, 2050.0, 2400.0, order=2.6) * 0.26
    return v_f1 + v_f2 + v_f3 + consonants


def _clone_radio_channel(x: np.ndarray, rng: np.random.Generator, drive: float = 2.1, noise_floor: float = 0.045) -> np.ndarray:
    """Republic 501st Phase II helmet comm-link channel: 380-2450 Hz bandpass + mild radio saturation + static bed."""
    # Pre-bandpass strictly to military comm-link spectrum (removes 110-150 Hz fundamental for true gravelly radio sound!)
    band = fft_bandpass(x, 390.0, 2420.0, order=3.4)
    # Subtle continuous helmet transceiver carrier hiss strictly inside radio bandwidth
    carrier_hiss = fft_bandpass(pink_noise(x.size, rng), 460.0, 2380.0, order=2.4) * noise_floor
    # Mild asymmetric radio preamp saturation
    sat = soft_clip(band + carrier_hiss, drive=drive, asym=0.07)
    # Post-saturation bandpass keeps all intermodulation distortion cleanly inside 380-2450 Hz
    return fft_bandpass(sat, 390.0, 2420.0, order=3.2)


def gen_clone_comm_spotted() -> None:
    """501st Helmet-Comm: crisp double-pip radio alert + urgent low-mid 2-syllable cadence + closing squelch static."""
    dur = 0.36
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(4209)

    # 1. Opening PTT squelch
    ptt_open = _ptt_squelch(n, t, 0.002, rng, dur_s=0.020, gain=0.72)

    # 2. Crisp tactical double-pip radio alert (1120 Hz -> 1360 Hz, 18 ms each, spaced 28 ms)
    pips = np.zeros(n, dtype=np.float64)
    for t_p, fp in ((0.018, 1120.0), (0.046, 1360.0)):
        dt = np.maximum(0.0, t - t_p)
        env = np.minimum(1.0, dt / 0.0015) * np.clip((0.019 - dt) / 0.0035, 0.0, 1.0) * (t >= t_p) * (t <= t_p + 0.019)
        pips += (0.82 * np.sin(2.0 * np.pi * fp * dt) + 0.18 * np.sin(2.0 * np.pi * (fp * 1.5) * dt)) * env * 0.42

    # 3. Urgent low-mid 2-syllable helmet-comm burst ("Con-tact!" cadence)
    voice = _clone_voice_cadence(n, t, rng, [
        (0.086, 0.174, 132.0, 146.0, 560.0, 490.0, 1220.0, 1480.0),
        (0.184, 0.284, 142.0, 118.0, 620.0, 470.0, 1140.0, 1360.0),
    ])

    # 4. Closing PTT squelch static
    ptt_close = _ptt_squelch(n, t, 0.296, rng, dur_s=0.046, gain=0.78)

    mix = _clone_radio_channel(ptt_open + pips + voice * 1.15 + ptt_close, rng, drive=2.15, noise_floor=0.048)
    write_wav("clone_comm_spotted", fade_edges(mix, 1.5, 18.0), peak_db=-1.8)


def gen_clone_comm_grenade() -> None:
    """501st Helmet-Comm: sharp warning comm-chirp + rapid 3-pulse tactical burst + PTT click."""
    dur = 0.40
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(4210)

    # 1. Opening PTT squelch
    ptt_open = _ptt_squelch(n, t, 0.002, rng, dur_s=0.018, gain=0.70)

    # 2. Sharp warning comm-chirp (880 -> 1480 Hz over 40 ms)
    t_ch = 0.015
    dt_ch = np.maximum(0.0, t - t_ch)
    u_ch = np.clip(dt_ch / 0.042, 0.0, 1.0)
    ch_mask = ((t >= t_ch) & (t <= t_ch + 0.042)).astype(np.float64)
    f_ch = 880.0 + 600.0 * (u_ch ** 1.3)
    ch_env = np.minimum(1.0, dt_ch / 0.002) * np.clip((0.042 - dt_ch) / 0.006, 0.0, 1.0) * ch_mask
    chirp = np.sin(2.0 * np.pi * np.cumsum(f_ch) / SR) * ch_env * 0.48

    # 3. Rapid 3-pulse urgent tactical burst ("Frag out! Clear!" cadence)
    voice = _clone_voice_cadence(n, t, rng, [
        (0.076, 0.148, 138.0, 150.0, 600.0, 520.0, 1280.0, 1540.0),
        (0.158, 0.232, 148.0, 154.0, 540.0, 620.0, 1460.0, 1220.0),
        (0.244, 0.326, 144.0, 120.0, 580.0, 460.0, 1180.0, 1380.0),
    ])

    # 4. Closing PTT squelch + crisp mechanical click
    ptt_close = _ptt_squelch(n, t, 0.338, rng, dur_s=0.044, gain=0.82)

    mix = _clone_radio_channel(ptt_open + chirp + voice * 1.18 + ptt_close, rng, drive=2.25, noise_floor=0.052)
    write_wav("clone_comm_grenade", fade_edges(mix, 1.5, 18.0), peak_db=-1.6)


def gen_clone_comm_overheat() -> None:
    """501st Helmet-Comm: short muted helmet-comm static hiss + crisp mechanical comm-beep."""
    dur = 0.32
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(4211)
    pn = pink_noise(n, rng)

    # 1. Opening muted PTT squelch
    ptt_open = _ptt_squelch(n, t, 0.002, rng, dur_s=0.022, gain=0.65, bright_hi=2150.0)

    # 2. Short muted helmet-comm static hiss with slight pressurized carrier flutter (0.018..0.195 s)
    hiss_env = np.minimum(1.0, np.maximum(0.0, t - 0.015) / 0.012) * np.exp(-np.maximum(0.0, t - 0.055) * 10.5) * (t >= 0.015)
    hiss_mod = 0.80 + 0.20 * np.sin(2.0 * np.pi * 32.0 * t)
    hiss = fft_bandpass(pn, 520.0, 2180.0, order=2.4) * hiss_env * hiss_mod * 0.78

    # Subtle terse 1-syllable helmet breath/grunt behind the hiss
    grunt = _clone_voice_cadence(n, t, rng, [
        (0.042, 0.145, 116.0, 102.0, 480.0, 430.0, 1080.0, 980.0),
    ]) * 0.45

    # 3. Crisp mechanical comm status beep (two-step hardware tone 960 -> 720 Hz + relay tick)
    t_b1 = 0.168
    dt1 = np.maximum(0.0, t - t_b1)
    b1_env = np.minimum(1.0, dt1 / 0.0015) * np.clip((0.036 - dt1) / 0.005, 0.0, 1.0) * (t >= t_b1) * (t <= t_b1 + 0.036)
    t_b2 = 0.208
    dt2 = np.maximum(0.0, t - t_b2)
    b2_env = np.minimum(1.0, dt2 / 0.0015) * np.clip((0.044 - dt2) / 0.007, 0.0, 1.0) * (t >= t_b2) * (t <= t_b2 + 0.044)
    comm_beep = (
        (0.78 * np.sin(2.0 * np.pi * 960.0 * dt1) + 0.22 * np.sin(2.0 * np.pi * 1440.0 * dt1)) * b1_env
        + (0.78 * np.sin(2.0 * np.pi * 720.0 * dt2) + 0.22 * np.sin(2.0 * np.pi * 1080.0 * dt2)) * b2_env
    ) * 0.56
    relay = _steel_click(n, t, t_b1, rng, body_hz=640.0, weight=0.45, dry_decay=190.0)

    # 4. Closing PTT squelch click
    ptt_close = _ptt_squelch(n, t, 0.264, rng, dur_s=0.038, gain=0.68, bright_hi=2150.0)

    mix = _clone_radio_channel(ptt_open + hiss + grunt + comm_beep + relay + ptt_close, rng, drive=1.95, noise_floor=0.055)
    write_wav("clone_comm_overheat", fade_edges(mix, 1.5, 16.0), peak_db=-2.0)


def gen_clone_comm_kill() -> None:
    """501st Helmet-Comm: calm low-mid confirmation squelch click + brief descending affirmative comm cadence."""
    dur = 0.34
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(4212)

    # 1. Calm low-mid confirmation squelch click + subtle single steady confirmation pip (860 Hz)
    ptt_open = _ptt_squelch(n, t, 0.002, rng, dur_s=0.020, gain=0.62, bright_hi=2100.0)
    t_pip = 0.018
    dt_p = np.maximum(0.0, t - t_pip)
    pip_env = np.minimum(1.0, dt_p / 0.0018) * np.clip((0.022 - dt_p) / 0.005, 0.0, 1.0) * (t >= t_pip) * (t <= t_pip + 0.022)
    pip = (0.84 * np.sin(2.0 * np.pi * 860.0 * dt_p) + 0.16 * np.sin(2.0 * np.pi * 1290.0 * dt_p)) * pip_env * 0.34

    # 2. Brief descending affirmative comm cadence ("Got one" / "Target down" calm register 126 -> 102 Hz)
    voice = _clone_voice_cadence(n, t, rng, [
        (0.056, 0.148, 126.0, 116.0, 520.0, 480.0, 1200.0, 1120.0),
        (0.160, 0.266, 114.0, 100.0, 490.0, 440.0, 1100.0, 1020.0),
    ])

    # 3. Clean closing PTT squelch tail
    ptt_close = _ptt_squelch(n, t, 0.278, rng, dur_s=0.044, gain=0.68, bright_hi=2150.0)

    mix = _clone_radio_channel(ptt_open + pip + voice * 1.12 + ptt_close, rng, drive=1.95, noise_floor=0.042)
    write_wav("clone_comm_kill", fade_edges(mix, 1.5, 18.0), peak_db=-1.9)


def generate_v1220_pack() -> None:
    """Synthesize ONLY the 12 Battlefront II (2017) Trooper Combat & Tactical SFX WAVs (v1.22.0)."""
    print("=== Order 66: Battlefront II (2017) Trooper Combat & Tactical SFX Pack (v1.22.0) ===")
    gen_hitmarker_body()
    gen_hitmarker_headshot()
    gen_kill_confirm()
    gen_thermal_detonator_throw()
    gen_thermal_detonator_bounce()
    gen_thermal_detonator_beep()
    gen_thermal_detonator_explode()
    gen_scan_dart_ping()
    gen_clone_comm_spotted()
    gen_clone_comm_grenade()
    gen_clone_comm_overheat()
    gen_clone_comm_kill()
    print("=== [DONE] All 12 v1.22.0 Trooper Combat & Tactical SFX WAVs synthesized! ===")


def main() -> None:
    parser = argparse.ArgumentParser(description="Order 66 Cinema SFX Synthesizer")
    parser.add_argument(
        "--only-v1220",
        action="store_true",
        help="Generate ONLY the 12 v1.22.0 Battlefront II Trooper Combat & Tactical WAVs (preserves existing v1.19.1 WAVs).",
    )
    args = parser.parse_args()

    if args.only_v1220:
        generate_v1220_pack()
        return

    print("=== Order 66: Deep Bass & Mechanical Cinema Audio Synthesizer (v1.19.1 + v1.22.0) ===")
    gen_force_push_charge()
    gen_force_push_release(1)
    gen_force_push_release(2)
    gen_force_pull()
    gen_force_grab_loop()

    for v in (1, 2, 3):
        gen_footstep_trooper(v)
        gen_footstep_jedi(v)
    gen_dodge_roll()
    gen_vault_climb()
    gen_melee_bash(1)
    gen_melee_bash(2)

    gen_blaster_overheat()
    gen_blaster_cool_success()
    gen_blaster_super_cool()
    gen_blaster_cool_fail()
    gen_weapon_swap()
    gen_flashlight_click()

    gen_fire_crackle()
    gen_night_wind()
    gen_cable_spark()

    gen_victory_jedi()
    gen_victory_trooper()
    gen_temple_ambient_theme()
    print("=== [DONE] All 27 v1.19.1 Cinema SFX WAVs synthesized! ===")
    generate_v1220_pack()


if __name__ == "__main__":
    main()
