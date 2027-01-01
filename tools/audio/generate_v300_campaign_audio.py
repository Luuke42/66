"""Order 66: Fall of the Temple (v3.0.0) - Single-Player Padawan Campaign Audio Generator.

Synthesizes all 18 `assets/audio/camp_*.wav` assets (12 story voice lines + 6 VR forge, space-flight,
and Darth Jar Jar Sith reveal SFX) locally with zero API keys and zero external Python packages:

  * Dialogue TTS: Windows built-in SAPI5 (`System.Speech.Synthesis.SpeechSynthesizer` via PowerShell)
    batched in a single subprocess call at 44.1 kHz 16-bit mono, with exact IPA pronunciation tags for
    Star Wars & Gungan terms (`Padawan`, `Huyang`, `Kyber`, `Venator`, `Naboo`, `Theed`, `Meesa`, etc.).
  * Character DSP vocal chains (pure NumPy + `o66dsp.py` minimum-phase biquad cascades + WSOLA):
      1. Professor Huyang         - refined architect droid, 3.5 ms + 6.2 ms micro-comb resonator (-11 dB),
                                    320-3600 Hz speaker-grille bandpass + 180 Hz warm chest resonance.
      2. Master Mace Windu        - deep commanding baritone (-2.2 st male / formant-matched from female),
                                    110-220 Hz +4 dB gravitas boost, warm Temple / Theed hall presence.
      3. Anakin Skywalker (Holo)  - urgent young Jedi through Star Wars blue-hologram commlink (420-2900 Hz,
                                    60 Hz holo-hum, soft static crackle, opening/closing holo-chirps).
      4. Darth Jar Jar            - iconic quirky-upward to sinister-downward Gungan-Sith pitch warp +
                                    dual-layer dark Sith sub-octave shadow (-11 dB, 110-260 Hz growl) +
                                    cavernous Naboo Hangar reflection + synthesized raspy Sith cackle.
  * Mechanical / VR / Space / Sith SFX (6 WAVs):
      - `camp_part_snap.wav`        : purely mechanical hilt lock-in (160-450 Hz thud + steel detent, zero chime)
      - `camp_crystal_seat.wav`     : warm Kyber chamber hum swell (110-440 Hz) + plasma arc lock + sub pulse
      - `camp_eta2_cockpit_loop.wav`: seamless 3.0 s twin-ion cockpit hum (seam < 0.005, warm 55-240 Hz body)
      - `camp_eta2_laser.wav`       : punchy twin starfighter laser burst (180->90 Hz thump + zap <= 4.5 kHz)
      - `camp_hyperspace_jump.wav`  : hyperdrive spool-up -> vacuum beat -> sub-bass slipstream boom & whoosh
      - `camp_sith_reveal_drop.wav` : Quest-audible deep Sith horn/drop (36-95 Hz sub + 110-240 Hz dark brass
                                      + high-damped whisper trail, strictly < 1.5% energy above 1 kHz)
  * Mastering: exact ITU-R BS.1770-4 K-weighted active RMS (and unweighted 18 Hz DC-blocked sub RMS for
    deep bass drops) targeting -14.5..-13.5 dBFS with `o66dsp.lookahead_limit` at -1.2 dBFS (zero tanh grit).

Run with Blender 5.3's bundled Python (NumPy + stdlib only):
  "C:\\Program Files\\Blender Foundation\\Blender 5.3\\5.3\\python\\bin\\python.exe" tools/audio/generate_v300_campaign_audio.py
  ... --only camp_jarjar_reveal camp_sith_reveal_drop
  ... --list
"""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import o66dsp as d  # noqa: E402
from o66dsp import SR, TAU  # noqa: E402

REPO_ROOT = HERE.parents[1]
OUT_DIR = Path(os.environ.get("ORDER66_AUDIO_OUT") or REPO_ROOT / "assets" / "audio")

LIMITER_CEILING_DB = -1.205  # guarantees 16-bit PCM peak <= -1.20 dBFS
LIMITER_LOOKAHEAD_MS = 1.5
LIMITER_RELEASE_MS = 50.0


# ==============================================================================
# LOW-LEVEL DSP PRIMITIVES (pure NumPy + o66dsp minimum-phase biquads)
# ==============================================================================


def energy(x: np.ndarray) -> float:
    return float(np.sum(np.square(x))) + 1e-30


def level_to(x: np.ndarray, ref: np.ndarray, rel_db: float) -> np.ndarray:
    """Scale `x` so its energy sits `rel_db` relative to `ref`."""
    ex = energy(x)
    er = energy(ref)
    if ex < 1e-24 or er < 1e-24:
        return np.zeros_like(x)
    return x * math.sqrt(er * (10.0 ** (rel_db / 10.0)) / ex)


def place(buf: np.ndarray, sig: np.ndarray, t0: float, gain: float = 1.0,
          circular: bool = False, sr: int = SR) -> None:
    i0 = int(round(t0 * sr))
    n = len(buf)
    if circular:
        idx = (i0 + np.arange(len(sig))) % n
        np.add.at(buf, idx, sig * gain)
        return
    if i0 >= n or i0 + len(sig) <= 0:
        return
    s0 = max(0, -i0)
    d0 = max(0, i0)
    m = min(len(sig) - s0, n - d0)
    if m > 0:
        buf[d0:d0 + m] += sig[s0:s0 + m] * gain


def attack_env(t: np.ndarray, att: float) -> np.ndarray:
    return np.clip(t / max(att, 1e-6), 0.0, 1.0) ** 1.5


def seg_env(t: np.ndarray, t0: float, att: float, hold: float, rel: float) -> np.ndarray:
    u = t - t0
    e = np.zeros_like(t)
    if att > 1e-9:
        a = (u >= 0.0) & (u < att)
        e[a] = 0.5 - 0.5 * np.cos(math.pi * u[a] / att)
    h = (u >= att) & (u < att + hold)
    e[h] = 1.0
    if rel > 1e-9:
        r = (u >= att + hold) & (u < att + hold + rel)
        e[r] = 0.5 + 0.5 * np.cos(math.pi * (u[r] - att - hold) / rel)
    return e


def smooth_noise(n: int, rate_hz: float, rng: np.random.Generator,
                 sr: int = SR, circular: bool = False) -> np.ndarray:
    y = d.sosfilt(d.butter_lp(max(rate_hz, 0.5), 2, sr), rng.standard_normal(n), sr, circular=circular)
    return y / (np.std(y) + 1e-12)


def burst(n_ms: float, rng: np.random.Generator, decay_ms: float | None = None,
          sr: int = SR, color: str = "white") -> np.ndarray:
    n = max(8, int(n_ms * 1e-3 * sr))
    x = rng.standard_normal(n) if color == "white" else d.pink(n, rng)
    tt = np.arange(n) / sr
    a = max(2, int(0.0004 * sr))
    env = np.exp(-tt / ((decay_ms or n_ms / 3.0) * 1e-3))
    env[:a] *= np.sin(np.linspace(0.0, math.pi / 2.0, a)) ** 2
    return x * env


def resonate(exc: np.ndarray, modes: list[tuple[float, float, float]],
             sr: int = SR, tail_s: float = 0.25) -> np.ndarray:
    x = np.concatenate([exc, np.zeros(int(tail_s * sr))])
    out = np.zeros_like(x)
    for f, q, g in modes:
        out += g * d.sosfilt(d.bq_bandpass(f, q, sr), x, sr)
    return out


def klatt_res(f: float, bw: float, sr: int = SR) -> np.ndarray:
    T = 1.0 / sr
    C = -math.exp(-TAU * bw * T)
    B = 2.0 * math.exp(-math.pi * bw * T) * math.cos(TAU * f * T)
    A = 1.0 - B - C
    return np.array([[A, 0.0, 0.0, 1.0, -B, -C]], dtype=np.float64)


def exp_sweep(t: np.ndarray, f_a: float, f_b: float, tau: float) -> np.ndarray:
    return f_b + (f_a - f_b) * np.exp(-t / max(tau, 1e-6))


def trim_silence(x: np.ndarray, thresh_db: float = -48.0, pad_ms: float = 22.0,
                 sr: int = SR) -> np.ndarray:
    a = np.abs(x)
    pk = float(a.max()) + 1e-12
    idx = np.nonzero(a > pk * (10.0 ** (thresh_db / 20.0)))[0]
    if len(idx) == 0:
        return x
    pad = int(pad_ms * 1e-3 * sr)
    s0 = max(0, int(idx[0]) - pad)
    s1 = min(len(x), int(idx[-1]) + 1 + pad)
    return d.fade(x[s0:s1], 4.0, 12.0, sr)


def _catmull_rom(x: np.ndarray, pos: np.ndarray) -> np.ndarray:
    """Vectorized 4-point Catmull-Rom cubic interpolation (clean, alias-reduced speech resampling)."""
    n = len(x)
    if n < 4:
        return np.interp(pos, np.arange(n), x)
    i1 = np.floor(pos).astype(np.int64)
    u = pos - i1
    i0 = np.clip(i1 - 1, 0, n - 1)
    i1c = np.clip(i1, 0, n - 1)
    i2 = np.clip(i1 + 1, 0, n - 1)
    i3 = np.clip(i1 + 2, 0, n - 1)
    p0, p1, p2, p3 = x[i0], x[i1c], x[i2], x[i3]
    u2 = u * u
    u3 = u2 * u
    return 0.5 * (
        (2.0 * p1)
        + (-p0 + p2) * u
        + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * u2
        + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * u3
    )


def resample_cubic(x: np.ndarray, ratio: float, sr: int = SR) -> np.ndarray:
    """Resample by playback speed `ratio` (<1 lowers pitch & lengthens; >1 raises pitch & shortens)."""
    if abs(ratio - 1.0) < 1e-5:
        return x.copy()
    src = x
    if ratio > 1.0:
        fc = min(0.45 * sr, 0.44 * sr / ratio)
        src = d.sosfilt(d.butter_lp(fc, 4, sr), src, sr)
    n_out = max(16, int(round(len(src) / ratio)))
    pos = np.arange(n_out, dtype=np.float64) * ratio
    y = _catmull_rom(src, pos)
    return y


def resample_varispeed(x: np.ndarray, rate_fn: Callable[[np.ndarray], np.ndarray],
                       sr: int = SR) -> np.ndarray:
    """Smooth time-varying resampling driven by `rate_fn(u)` where u in [0, 1] is source progress."""
    n = len(x)
    # Build source-position trajectory by integrating rate(u) until we reach the end of x.
    u_grid = np.linspace(0.0, 1.0, 2048)
    r_grid = np.clip(rate_fn(u_grid), 0.45, 1.65)
    # dt_out / d_src = 1 / r(u) -> total output samples = integral(1/r) * n
    inv_r = 1.0 / r_grid
    cum_out = np.cumsum(inv_r)
    cum_out = (cum_out - cum_out[0]) / max(cum_out[-1] - cum_out[0], 1e-9)
    est_n_out = max(16, int(round(n * float(np.mean(inv_r)))))
    # Invert cumulative map: for each output index, find exact fractional source position!
    out_u = np.linspace(0.0, 1.0, est_n_out)
    src_u = np.interp(out_u, cum_out, u_grid)
    pos = src_u * (n - 1)
    max_r = float(np.max(r_grid))
    src = d.sosfilt(d.butter_lp(min(0.45 * sr, 0.44 * sr / max_r), 4, sr), x, sr) if max_r > 1.02 else x
    return _catmull_rom(src, pos)


def wsola_stretch(x: np.ndarray, alpha: float, sr: int = SR) -> np.ndarray:
    """High-clarity time-domain WSOLA speech time-scaler (`alpha < 1` shorter, `alpha > 1` longer).

    50%-overlap Hann window (constant sum = 1.0) with FFT normalized cross-correlation pitch matching
    keeps human consonants crisp with zero metallic phase-vocoder artifacts.
    """
    if abs(alpha - 1.0) < 1e-3:
        return x.copy()
    n = len(x)
    W = int(round(0.032 * sr))
    W = W + (W % 2)  # even window size -> exact 50% overlap unity
    Hs = W // 2
    delta = int(round(0.011 * sr))  # +-11 ms search covers full adult male/female pitch period
    win = 0.5 - 0.5 * np.cos(TAU * np.arange(W) / W)

    n_out = max(W, int(round(n * alpha)))
    n_frames = max(1, (n_out - W) // Hs + 2)
    out = np.zeros(n_frames * Hs + W, dtype=np.float64)
    norm = np.zeros_like(out)

    # Pad input safely for window + search bounds
    x_pad = np.pad(x, (delta, W + delta + Hs + 16), mode="constant")
    off = delta

    prev_an = 0
    out[:W] += x_pad[off:off + W] * win
    norm[:W] += win

    nfft = 1 << int(math.ceil(math.log2(W + 2 * delta + 1)))

    for k in range(1, n_frames):
        syn = k * Hs
        nom = int(round(syn / alpha))
        if nom >= n - W:
            break
        nat = min(prev_an + Hs, max(0, n - W))
        ref = x_pad[off + nat:off + nat + W]
        ref_e = float(np.dot(ref, ref))

        best_d = 0
        if ref_e > 1e-8:
            # Candidate search region [nom - delta .. nom + delta + W - 1]
            cand_start = nom - delta
            cand = x_pad[off + cand_start:off + cand_start + W + 2 * delta]
            # Fast FFT correlation of `cand` with `ref`
            cc = np.fft.irfft(np.fft.rfft(cand, nfft) * np.conj(np.fft.rfft(ref, nfft)), nfft)[:2 * delta + 1]
            # Local energy of cand window at each lag
            c2 = np.concatenate([[0.0], np.cumsum(cand * cand)])
            win_e = c2[W:W + 2 * delta + 1] - c2[:2 * delta + 1]
            score = cc / np.sqrt(np.maximum(win_e * ref_e, 1e-18))
            best_d = int(np.argmax(score)) - delta

        an = max(0, min(n - W, nom + best_d))
        out[syn:syn + W] += x_pad[off + an:off + an + W] * win
        norm[syn:syn + W] += win
        prev_an = an

    out = out[:n_out] / np.maximum(norm[:n_out], 1e-3)
    return out


def pitch_formant_shift(x: np.ndarray, semitones: float, speed: float = 1.0, sr: int = SR) -> np.ndarray:
    """Shift pitch + vocal-tract formants by `semitones` while preserving speaking speed (`speed`)."""
    ratio = 2.0 ** (semitones / 12.0)
    alpha = ratio / max(speed, 0.25)
    stretched = wsola_stretch(x, alpha, sr)
    return resample_cubic(stretched, ratio, sr)


def room_reverb(x: np.ndarray, rng: np.random.Generator, rt60: float,
                early: list[tuple[float, float]], damp_hz: float, lo_hz: float = 90.0,
                predelay: float = 0.010, wet_db: float = -15.5, sr: int = SR) -> np.ndarray:
    """Warm minimum-phase stone-hall / hangar reflection tail mixed cleanly behind dry speech."""
    tail_s = min(2.4, rt60 * 1.15)
    n_ir = max(256, int(round((predelay + tail_s) * sr)))
    ir = np.zeros(n_ir, dtype=np.float64)
    for ms, g in early:
        idx = int(round((predelay + ms * 1e-3) * sr))
        if idx < n_ir:
            ir[idx] += g * (1.0 if rng.random() > 0.5 else -1.0)
    tt = np.arange(n_ir) / sr
    diff = rng.standard_normal(n_ir) * np.exp(-6.9078 * tt / max(rt60, 0.1))
    diff *= attack_env(np.maximum(tt - predelay, 0.0), 0.028)
    diff = d.sosfilt(d.sos_cat(d.butter_lp(damp_hz, 2, sr), d.butter_hp(lo_hz, 2, sr)), diff, sr)
    ir += diff * 0.24
    ir = d.sosfilt(d.butter_lp(damp_hz * 1.15, 2, sr), ir, sr)
    # Convolve via FFT
    n_out = len(x) + int(round(tail_s * 0.65 * sr))
    nfft = 1 << int(math.ceil(math.log2(len(x) + n_ir)))
    wet = np.fft.irfft(np.fft.rfft(x, nfft) * np.fft.rfft(ir, nfft), nfft)[:n_out]
    dry = np.pad(x, (0, n_out - len(x)))
    return dry + level_to(wet, dry, wet_db)


def soft_compress_speech(x: np.ndarray, thresh_db: float = -18.0, ratio: float = 2.6,
                         attack_ms: float = 8.0, release_ms: float = 95.0, sr: int = SR) -> np.ndarray:
    """Transparent speech dynamics leveller (no waveshaping, purely smooth envelope gain)."""
    a = np.abs(x)
    # Fast smooth envelope via 2nd-order LP on rectified signal
    env = np.maximum(d.sosfilt(d.butter_lp(1000.0 / max(attack_ms * 3.0, 6.0), 2, sr), a, sr), 1e-6)
    # Smooth release hold
    rel_rate = (20.0 * math.log10(math.e)) / (release_ms * 1e-3 * sr)
    edb = 20.0 * np.log10(env)
    over = np.maximum(0.0, edb - thresh_db)
    gr_db = -over * (1.0 - 1.0 / ratio)
    k = np.arange(len(gr_db), dtype=np.float64)
    held = np.minimum.accumulate(gr_db - rel_rate * k) + rel_rate * k
    held = np.minimum(held, 0.0)
    # Smooth gain curve
    g = d.sosfilt(d.butter_lp(45.0, 2, sr), 10.0 ** (held / 20.0), sr)
    return x * np.clip(g, 0.1, 1.0)


# ==============================================================================
# MASTERING & LOUDNESS METERING (identical to normalize_audio_loudness.py)
# ==============================================================================


def _apply_biquad_fft(x: np.ndarray, b0: float, b1: float, b2: float, a1: float, a2: float) -> np.ndarray:
    n = len(x)
    if n == 0:
        return x
    nfft = 1 << int(math.ceil(math.log2(max(256, n))))
    X = np.fft.rfft(x, n=nfft)
    w = np.linspace(0.0, math.pi, len(X), dtype=np.float64)
    z1 = np.exp(-1j * w)
    z2 = z1 * z1
    H = (b0 + b1 * z1 + b2 * z2) / (1.0 + a1 * z1 + a2 * z2)
    return np.fft.irfft(X * H, n=nfft)[:n]


def k_weight_signal(mono: np.ndarray, sr: int = SR) -> np.ndarray:
    fc1, q1, db1 = 1681.974450955533, 0.7071752369554196, 3.999843853973347
    A = 10.0 ** (db1 / 40.0)
    k = math.tan(math.pi * fc1 / sr)
    k2 = k * k
    a0 = 1.0 + k / q1 + k2
    y = _apply_biquad_fft(
        mono,
        (A * A + A * k / q1 + k2) / a0,
        2.0 * (k2 - A * A) / a0,
        (A * A - A * k / q1 + k2) / a0,
        2.0 * (k2 - 1.0) / a0,
        (1.0 - k / q1 + k2) / a0,
    )
    fc2, q2 = 38.13547087602444, 0.5003270373238773
    k = math.tan(math.pi * fc2 / sr)
    k2 = k * k
    a0 = 1.0 + k / q2 + k2
    return _apply_biquad_fft(y, 1.0 / a0, -2.0 / a0, 1.0 / a0, 2.0 * (k2 - 1.0) / a0, (1.0 - k / q2 + k2) / a0)


def dc_block_18hz(mono: np.ndarray, sr: int = SR) -> np.ndarray:
    fc, q = 18.0, 0.7071067811865476
    k = math.tan(math.pi * fc / sr)
    k2 = k * k
    a0 = 1.0 + k / q + k2
    return _apply_biquad_fft(mono, 1.0 / a0, -2.0 / a0, 1.0 / a0, 2.0 * (k2 - 1.0) / a0, (1.0 - k / q + k2) / a0)


def _active_rms_db(sig: np.ndarray, win_s: float, sr: int = SR) -> float:
    win = max(1, int(sr * win_s))
    hop = max(1, win // 2)
    if len(sig) < win:
        return 20.0 * math.log10(float(np.sqrt(np.mean(sig * sig))) + 1e-12)
    n_frames = 1 + (len(sig) - win) // hop
    idx = np.arange(win)[None, :] + np.arange(n_frames)[:, None] * hop
    frms = np.sqrt(np.mean(sig[idx] ** 2, axis=1))
    max_f = float(np.max(frms))
    if max_f <= 1e-12:
        return -90.0
    gate = max_f * (10.0 ** (-16.0 / 20.0))
    active = frms[frms >= gate]
    arms = float(np.sqrt(np.mean(active * active))) if len(active) > 0 else max_f
    return 20.0 * math.log10(arms + 1e-12)


def measure_k_active_db(x: np.ndarray, sr: int = SR) -> tuple[float, float]:
    pk = 20.0 * math.log10(float(np.max(np.abs(x))) + 1e-12)
    mono = d.to_mono(x)
    return _active_rms_db(k_weight_signal(mono, sr), 0.025, sr), pk


def measure_sub_active_db(x: np.ndarray, sr: int = SR) -> tuple[float, float]:
    pk = 20.0 * math.log10(float(np.max(np.abs(x))) + 1e-12)
    mono = d.to_mono(x)
    return _active_rms_db(dc_block_18hz(mono, sr), 0.040, sr), pk


def master_signal(x: np.ndarray, target_db: float, sr: int = SR,
                  sub_meter: bool = False, circular: bool = False) -> np.ndarray:
    """Master signal to exact active RMS with clean lookahead envelope limiting (<= -1.2 dBFS, zero grit)."""
    x = np.nan_to_num(np.asarray(x, dtype=np.float64))
    x = x - float(np.mean(x))
    meter = measure_sub_active_db if sub_meter else measure_k_active_db

    # Fast exact linear solve when no limiting occurs at target gain
    cur_db, cur_pk = meter(x, sr)
    if cur_db <= -80.0:
        return x
    base = x * (10.0 ** ((target_db - cur_db) / 20.0))
    if cur_pk + (target_db - cur_db) <= LIMITER_CEILING_DB:
        return base

    def render_at(gain_db: float) -> tuple[np.ndarray, float]:
        sc = base * (10.0 ** (gain_db / 20.0))
        lim = d.lookahead_limit(
            sc,
            ceiling_db=LIMITER_CEILING_DB,
            sr=sr,
            lookahead_ms=LIMITER_LOOKAHEAD_MS,
            release_ms=LIMITER_RELEASE_MS,
            circular=circular,
        )
        ldb, _ = meter(lim, sr)
        return lim, ldb

    cand0, db0 = render_at(0.0)
    if abs(target_db - db0) < 0.03:
        return cand0

    # Tight bracketed binary search (0..10 dB when limiter reduced loudness, -8..0 dB otherwise)
    lo, hi = (0.0, 12.0) if db0 < target_db else (-10.0, 0.0)
    best, best_err = cand0, abs(target_db - db0)
    for _ in range(11):
        mid = 0.5 * (lo + hi)
        cand, cdb = render_at(mid)
        err = abs(target_db - cdb)
        if err < best_err:
            best, best_err = cand, err
        if err < 0.02:
            break
        if cdb < target_db:
            lo = mid
        else:
            hi = mid
    return best


# ==============================================================================
# WINDOWS SAPI5 BATCH SPEECH SYNTHESIS (100% LOCAL, FREE, ZERO API KEYS)
# ==============================================================================

# IPA pronunciation tags verified with Windows SAPI5 en-US (Zira & David)
PH = {
    "Padawan": '<phoneme alphabet="ipa" ph="ˈpæ.də.wɑn">Padawan</phoneme>',
    "Huyang": '<phoneme alphabet="ipa" ph="ˈhu.jæŋ">Huyang</phoneme>',
    "Windu": '<phoneme alphabet="ipa" ph="ˈwɪn.du">Windu</phoneme>',
    "Palpatine": '<phoneme alphabet="ipa" ph="ˈpæl.pə.tin">Palpatine</phoneme>',
    "Kyber": '<phoneme alphabet="ipa" ph="ˈkaɪ.bɚ">Kyber</phoneme>',
    "Venator": '<phoneme alphabet="ipa" ph="ˈvɛn.ə.tɔɹ">Venator</phoneme>',
    "ARC170": 'Ark one seventy',
    "Naboo": '<phoneme alphabet="ipa" ph="nə.ˈbu">Naboo</phoneme>',
    "Theed": '<phoneme alphabet="ipa" ph="θid">Theed</phoneme>',
    "Yousa": '<phoneme alphabet="ipa" ph="ˈju.sə">Yousa</phoneme>',
    "da": '<phoneme alphabet="ipa" ph="də">da</phoneme>',
    "mooey": '<phoneme alphabet="ipa" ph="ˈmu.i">mooey</phoneme>',
    "Meesa": '<phoneme alphabet="ipa" ph="ˈmi.sə">Meesa</phoneme>',
    "meesa": '<phoneme alphabet="ipa" ph="ˈmi.sə">meesa</phoneme>',
    "waitin": '<phoneme alphabet="ipa" ph="ˈweɪ.tɪn">waitin</phoneme>',
    "dis": '<phoneme alphabet="ipa" ph="dɪs">dis</phoneme>',
    "Theesa": '<phoneme alphabet="ipa" ph="ˈði.sə">Theesa</phoneme>',
    "theresa": '<phoneme alphabet="ipa" ph="ðɛɹz">there\'s</phoneme> a',
}


def _ssml(body: str) -> str:
    return (
        '<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="en-US">'
        + body
        + "</speak>"
    )


def build_dialogue_ssml(female_base: bool) -> dict[str, str]:
    """Build character-calibrated SSML for all 12 story voice lines.

    When running on a Windows machine with only `Microsoft Zira Desktop` (female en-US),
    SAPI5's native `<prosody pitch>` pre-lowers F0 cleanly before our WSOLA+resample
    vocal-tract conversion so all 4 characters sound unmistakably adult male / Gungan.
    """
    # Character prosody baselines (pitch offset, rate offset)
    p_mace = "-9st" if female_base else "-1st"
    p_huyang = "-4st" if female_base else "+0.5st"
    p_anakin = "-5st" if female_base else "+0.5st"
    p_jj_hi = "+1st" if female_base else "+4st"
    p_jj_mid = "-2st" if female_base else "+1st"
    p_jj_lo = "-9st" if female_base else "-4st"

    return {
        "camp_mace_intro": _ssml(
            f'<prosody pitch="{p_mace}" rate="+2%">'
            f'Focus, {PH["Padawan"]}. <break time="240ms"/> '
            f'Construct your blade with Professor {PH["Huyang"]}. <break time="280ms"/> '
            f'A Jedi\'s lightsaber is your life.'
            f'</prosody>'
        ),
        "camp_anakin_holocall": _ssml(
            f'<prosody pitch="{p_anakin}" rate="+16%">'
            f'Master {PH["Windu"]}! <break time="160ms"/> '
            f'I have just learned a terrible truth <break time="190ms"/> '
            f'Chancellor {PH["Palpatine"]} is a Sith Lord!'
            f'</prosody>'
        ),
        "camp_mace_depart": _ssml(
            f'<prosody pitch="{p_mace}" rate="+7%">'
            f'Stay with {PH["Huyang"]} and finish your weapon. <break time="220ms"/> '
            f'If what Skywalker says is true, <break time="140ms"/> '
            f'I must arrest the Chancellor at once.'
            f'</prosody>'
        ),
        "camp_huyang_welcome": _ssml(
            f'<prosody pitch="{p_huyang}" rate="+16%">'
            f'Ah, splendid. <break time="200ms"/> '
            f'Reach out through the Force and place your {PH["Kyber"]} crystal into the chamber, '
            f'<break time="160ms"/> then lock emitter, <break time="90ms"/> switch, '
            f'<break time="90ms"/> sleeve, <break time="90ms"/> and pommel.'
            f'</prosody>'
        ),
        "camp_huyang_complete": _ssml(
            f'<prosody pitch="{p_huyang}" rate="+14%">'
            f'Remarkable craftsmanship, {PH["Padawan"]}. <break time="220ms"/> '
            f'Now activate your ignition switch, and let the blade come alive.'
            f'</prosody>'
        ),
        "camp_order66_alarm": _ssml(
            f'<prosody pitch="{p_huyang}" rate="+22%">'
            f'Order Sixty-Six! <break time="170ms"/> '
            f'Clone troopers are breaching the Temple! <break time="170ms"/> '
            f'Follow me to the Hangar immediately!'
            f'</prosody>'
        ),
        "camp_huyang_venator": _ssml(
            f'<prosody pitch="{p_huyang}" rate="+19%">'
            f'This Interceptor has no hyperdrive. <break time="180ms"/> '
            f'Dive straight through the {PH["Venator"]} hangar shield <break time="150ms"/> '
            f'we will commandeer an {PH["ARC170"]}!'
            f'</prosody>'
        ),
        "camp_naboo_beacon": _ssml(
            f'<prosody pitch="{p_mace}" rate="-2%">'
            f'To any surviving Jedi <break time="380ms"/> '
            f'this is Master {PH["Windu"]}. <break time="340ms"/> '
            f'Rendezvous at {PH["Naboo"]} <break time="340ms"/> '
            f'{PH["Theed"]} Hangar.'
            f'</prosody>'
        ),
        "camp_mace_reunion": _ssml(
            f'<prosody pitch="{p_mace}" rate="+6%">'
            f'You made it, {PH["Padawan"]}. <break time="240ms"/> '
            f'{PH["Palpatine"]} took my arm, <break time="150ms"/> not my resolve. '
            f'<break time="220ms"/> Clone squads incoming <break time="140ms"/> stand with me!'
            f'</prosody>'
        ),
        "camp_jarjar_reveal": _ssml(
            f'<prosody pitch="{p_jj_hi}" rate="+14%">'
            f'{PH["Yousa"]} thought {PH["Palpatine"]} was {PH["da"]} Dark Lord? '
            f'<break time="200ms"/> Oh, {PH["mooey"]} {PH["mooey"]} '
            f'</prosody>'
            f'<prosody pitch="{p_jj_lo}" rate="-6%">'
            f'mistaken, <break time="130ms"/> Master {PH["Windu"]}!'
            f'</prosody>'
        ),
        "camp_jarjar_mace_fall": _ssml(
            f'<prosody pitch="{p_jj_mid}" rate="+8%">'
            f'{PH["Meesa"]} been {PH["waitin"]} a long time '
            f'</prosody>'
            f'<prosody pitch="{p_jj_lo}" rate="-8%">'
            f'for {PH["dis"]}, <break time="140ms"/> Jedi!'
            f'</prosody>'
        ),
        "camp_jarjar_final_words": _ssml(
            f'<prosody pitch="{p_jj_mid}" rate="+4%">'
            f'{PH["Theesa"]} just {PH["da"]} beginning <break time="260ms"/> '
            f'</prosody>'
            f'<prosody pitch="{p_jj_lo}" rate="-4%">'
            f'{PH["theresa"]} whole army of {PH["meesa"]} clones!'
            f'</prosody>'
        ),
    }


def detect_sapi_voice() -> tuple[str, bool]:
    """Detect best installed English SAPI5 voice. Returns (voice_name, is_female)."""
    ps = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$s.GetInstalledVoices() | Where-Object { $_.Enabled } | ForEach-Object { "
        "  $v = $_.VoiceInfo; Write-Output ($v.Name + '|' + $v.Culture.Name + '|' + $v.Gender) "
        "}; $s.Dispose()"
    )
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
        check=True,
        capture_output=True,
        text=True,
    )
    en_male: list[str] = []
    en_female: list[str] = []
    any_voices: list[tuple[str, bool]] = []
    for line in proc.stdout.splitlines():
        parts = [p.strip() for p in line.split("|")]
        if len(parts) != 3:
            continue
        name, culture, gender = parts
        is_fem = gender.lower() == "female"
        any_voices.append((name, is_fem))
        if culture.lower().startswith("en"):
            if is_fem:
                en_female.append(name)
            else:
                en_male.append(name)
    if en_male:
        return en_male[0], False
    if en_female:
        return en_female[0], True
    if any_voices:
        return any_voices[0]
    raise RuntimeError("No enabled Windows SAPI5 voices found.")


def batch_synthesize_sapi(jobs: dict[str, str], voice_name: str) -> dict[str, np.ndarray]:
    """Render all requested SSML lines in one single PowerShell SAPI5 session at 44.1 kHz mono."""
    if not jobs:
        return {}
    with tempfile.TemporaryDirectory(prefix="o66_v300_sapi_") as tmp_dir:
        tmp = Path(tmp_dir)
        manifest_path = tmp / "jobs.json"
        ps_script = tmp / "render_sapi.ps1"
        payload = [
            {"stem": stem, "ssml": ssml, "wav": str(tmp / f"{stem}.wav")}
            for stem, ssml in jobs.items()
        ]
        manifest_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        ps_script.write_text(
            "param([string]$ManifestPath, [string]$VoiceName)\n"
            "$ErrorActionPreference = 'Stop'\n"
            "Add-Type -AssemblyName System.Speech\n"
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer\n"
            "$s.SelectVoice($VoiceName)\n"
            "$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo("
            "44100, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, "
            "[System.Speech.AudioFormat.AudioChannel]::Mono)\n"
            "$jobs = Get-Content -Raw -Encoding UTF8 $ManifestPath | ConvertFrom-Json\n"
            "foreach ($j in $jobs) {\n"
            "    $s.SetOutputToWaveFile($j.wav, $fmt)\n"
            "    $s.SpeakSsml($j.ssml)\n"
            "    $s.SetOutputToNull()\n"
            "}\n"
            "$s.Dispose()\n",
            encoding="utf-8",
        )
        subprocess.run(
            [
                "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(ps_script),
                "-ManifestPath", str(manifest_path),
                "-VoiceName", voice_name,
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        out: dict[str, np.ndarray] = {}
        for stem in jobs:
            x, sr = d.read_wav(tmp / f"{stem}.wav")
            if sr != SR:
                x = resample_cubic(d.to_mono(x), sr / SR, SR)
            out[stem] = trim_silence(d.to_mono(x))
        return out


# ==============================================================================
# CHARACTER VOCAL DSP CHAINS
# ==============================================================================


def _holo_chirp(rng: np.random.Generator, closing: bool = False) -> np.ndarray:
    """Warm Star Wars blue-hologram commlink open/close chirp (strictly <= 3.2 kHz)."""
    dur = 0.20 if closing else 0.24
    t = d.time_axis(dur)
    n = len(t)
    # 3 rapid encrypted carrier pulses (ascending on open, descending on close)
    tones = [(860.0, 0.00, 0.055), (620.0, 0.055, 0.065), (440.0, 0.115, 0.065)] if closing else \
            [(520.0, 0.00, 0.055), (780.0, 0.055, 0.060), (980.0, 0.115, 0.085)]
    y = np.zeros(n)
    for f0, t0, w in tones:
        env = seg_env(t, t0, 0.006, max(0.005, w - 0.020), 0.014)
        fm = f0 * (1.0 + 0.018 * np.sin(TAU * 60.0 * t))
        ph = d.phase_from_freq(fm)
        y += (np.sin(ph) + 0.28 * np.sin(2.0 * ph + 0.5)) * env
    # Subtle mechanical emitter relay tick + brief static sweep
    tick = d.sosfilt(d.butter_bp(600.0, 2600.0, 2), burst(6.0, rng, 2.0))
    place(y, tick * 0.55, 0.004 if not closing else 0.010)
    static = d.band_noise(n, 480.0, 2600.0, rng, order=2, color="pink") * seg_env(t, 0.0, 0.015, dur - 0.06, 0.045)
    y = y * 0.45 + level_to(static, y, -10.5)
    y = d.sosfilt(d.butter_bp(340.0, 3100.0, 4), y)
    return d.fade(y, 1.5, 18.0)


def _jedi_beacon_chirp(rng: np.random.Generator) -> np.ndarray:
    """Solemn 3-pulse encrypted Jedi Temple Recall Beacon handshake (0.44 s, <= 2.8 kHz)."""
    dur = 0.44
    t = d.time_axis(dur)
    n = len(t)
    y = np.zeros(n)
    pulses = [(480.0, 0.02, 0.11), (720.0, 0.14, 0.11), (600.0, 0.26, 0.15)]
    for f0, t0, w in pulses:
        env = seg_env(t, t0, 0.010, max(0.01, w - 0.035), 0.025)
        sig = np.sin(TAU * f0 * t) + 0.32 * np.sin(TAU * (f0 * 1.5) * t + 0.4) + 0.18 * np.sin(TAU * (f0 * 0.5) * t)
        y += sig * env
    # Subtle encrypted radio carrier bed
    car = d.band_noise(n, 380.0, 2400.0, rng, order=2, color="pink") * seg_env(t, 0.0, 0.02, 0.34, 0.08)
    y = y * 0.50 + level_to(car, y, -13.0)
    y = d.sosfilt(d.butter_bp(240.0, 2700.0, 4), y)
    return d.fade(y, 2.0, 25.0)


def _micro_comb_droid(x: np.ndarray, sr: int = SR) -> np.ndarray:
    """Professor Huyang precision-droid micro-comb resonator: 3.5 ms + 6.2 ms subtle -11 dB."""
    d1 = int(round(0.0035 * sr))
    d2 = int(round(0.0062 * sr))
    d3 = int(round(0.0097 * sr))
    g1 = 10.0 ** (-11.0 / 20.0)   # ~0.282
    g2 = 10.0 ** (-12.5 / 20.0)   # ~0.237
    g3 = 10.0 ** (-17.5 / 20.0)   # ~0.133
    # Band-limited comb excitation so metallic body stays crisp & warm without high-freq zing
    c_src = d.sosfilt(d.butter_bp(260.0, 3400.0, 2, sr), x, sr)
    comb = np.zeros(len(x) + d3, dtype=np.float64)
    comb[d1:d1 + len(x)] += g1 * c_src
    comb[d2:d2 + len(x)] -= g2 * c_src
    comb[d3:d3 + len(x)] += g3 * c_src
    return x + comb[:len(x)]


def chain_huyang(raw: np.ndarray, female_base: bool, rng: np.random.Generator,
                 urgent: bool = False, cockpit: bool = False) -> np.ndarray:
    """Professor Huyang: refined architect droid, micro-comb 3.5/6.2 ms, 320-3600 Hz grille + 180 Hz chest."""
    semi = (-3.4 if urgent else -3.8) if female_base else (0.6 if urgent else 0.0)
    spd = 1.04 if urgent else 1.00
    v = pitch_formant_shift(raw, semi, speed=spd)
    v = soft_compress_speech(v, thresh_db=-19.0, ratio=2.6)
    v = _micro_comb_droid(v)
    # Gentle 320-3600 Hz speaker-grille bandpass (2nd-order so warm lows survive) + 180 Hz +3 dB chest resonance
    v = d.sosfilt(
        d.sos_cat(
            d.butter_hp(115.0, 2),
            d.bq_lowshelf(320.0, -3.0, 0.7),
            d.bq_peak(180.0, 3.2, 0.95),
            d.bq_peak(1550.0, 2.8 if urgent else 2.0, 0.95),
            d.bq_peak(2600.0, 1.5 if urgent else 0.5, 1.0),
            d.butter_lp(3650.0, 4),
        ),
        v,
    )
    if cockpit:
        # Tight starfighter cockpit intercom acoustics + subtle warm Eta-2 engine bed (-25 dB)
        v = d.sosfilt(d.sos_cat(d.butter_hp(210.0, 2), d.butter_lp(3400.0, 2)), v)
        t = np.arange(len(v)) / SR
        bed = (
            np.sin(TAU * 64.0 * t)
            + 0.45 * np.sin(TAU * 128.0 * t + 0.4)
            + 0.22 * np.sin(TAU * 192.0 * t + 1.1)
            + 0.25 * d.band_noise(len(v), 70.0, 320.0, rng, order=2, color="brown")
        )
        v = v + level_to(bed, v, -25.0)
    else:
        # Warm Jedi Forge / Temple Hall reflections
        early = [(11, 0.40), (19, 0.30), (31, 0.22), (46, 0.15)]
        v = room_reverb(v, rng, rt60=0.62 if urgent else 0.45, early=early,
                        damp_hz=2000.0, wet_db=-16.0 if urgent else -18.5)
    return d.fade(v, 3.0, 35.0)


def chain_mace(raw: np.ndarray, female_base: bool, rng: np.random.Generator,
               hangar: bool = False) -> np.ndarray:
    """Master Mace Windu: deep commanding baritone, 110-220 Hz +4 dB gravitas boost + crisp diction."""
    semi = -5.0 if female_base else -2.2
    v = pitch_formant_shift(raw, semi, speed=1.00)
    v = soft_compress_speech(v, thresh_db=-18.0, ratio=2.8)
    # 110-220 Hz +4 dB gravitas chest boost + crisp theatrical 1.6-3.0 kHz diction (capped <= 5 kHz)
    v = d.sosfilt(
        d.sos_cat(
            d.butter_hp(72.0, 2),
            d.bq_peak(158.0, 4.0, 0.85),
            d.bq_peak(1850.0, 4.2, 0.80),
            d.bq_peak(2900.0, 2.2, 1.00),
            d.butter_lp(5000.0, 4),
        ),
        v,
    )
    if hangar:
        early = [(18, 0.44), (34, 0.35), (52, 0.27), (74, 0.19), (102, 0.13)]
        v = room_reverb(v, rng, rt60=0.92, early=early, damp_hz=1800.0, wet_db=-16.0)
    else:
        early = [(15, 0.40), (27, 0.30), (43, 0.22), (64, 0.15)]
        v = room_reverb(v, rng, rt60=0.68, early=early, damp_hz=1950.0, wet_db=-17.0)
    return d.fade(v, 4.0, 45.0)


def chain_anakin_holo(raw: np.ndarray, female_base: bool, rng: np.random.Generator) -> np.ndarray:
    """Anakin Skywalker Hologram Commlink: 420-2900 Hz BP + 60 Hz holo-hum + static + open/close chirps."""
    semi = -3.5 if female_base else 0.4
    v = pitch_formant_shift(raw, semi, speed=1.03)
    v = soft_compress_speech(v, thresh_db=-20.0, ratio=3.2)

    # Pad for opening and closing holo-chirps
    lead = int(0.24 * SR)
    tail = int(0.24 * SR)
    n = lead + len(v) + tail
    t = np.arange(n) / SR
    buf = np.zeros(n, dtype=np.float64)
    buf[lead:lead + len(v)] = v

    # Classic Star Wars blue-hologram bandpass (420-2900 Hz) + gentle projector resonance
    holo = d.sosfilt(
        d.sos_cat(
            d.butter_bp(420.0, 2900.0, 4),
            d.bq_peak(1120.0, 2.5, 1.1),
            d.bq_peak(2150.0, -1.5, 1.0),
        ),
        buf,
    )
    # Gentle warm comm saturation
    pk = float(np.max(np.abs(holo))) + 1e-12
    holo = d.soft_sat(holo / pk * 1.15, 1.35) * pk

    # Subtle 60 Hz holo-hum amplitude modulation + low projector carrier hum
    holo *= 1.0 + 0.085 * np.sin(TAU * 60.0 * t)
    hum_bed = (
        0.55 * np.sin(TAU * 60.0 * t)
        + 0.40 * np.sin(TAU * 120.0 * t + 0.6)
        + 0.25 * np.sin(TAU * 180.0 * t + 1.2)
    ) * seg_env(t, 0.06, 0.05, n / SR - 0.18, 0.07)

    # Soft radio static crackle & subtle holographic micro-flutter (LP-capped <= 3.2 kHz)
    static_bed = d.band_noise(n, 480.0, 2800.0, rng, order=2, color="pink")
    crackle_imp = (rng.random(n) < 0.0018) * rng.standard_normal(n) * 4.5
    crackle = d.sosfilt(d.butter_bp(600.0, 3000.0, 2), crackle_imp)
    static = (static_bed * 0.55 + crackle * 0.85) * seg_env(t, 0.05, 0.04, n / SR - 0.14, 0.05)

    # 2 brief holographic signal flutter dips (never obscuring syllables)
    for dt_frac in (0.34, 0.72):
        tc = lead / SR + dt_frac * (len(v) / SR)
        dip = 1.0 - 0.35 * np.exp(-0.5 * ((t - tc) / 0.014) ** 2)
        holo *= dip

    mix = holo + level_to(hum_bed, holo, -23.0) + level_to(static, holo, -20.5)

    # Opening & closing Star Wars holo-chirps
    ch_open = _holo_chirp(rng, closing=False)
    ch_close = _holo_chirp(rng, closing=True)
    place(mix, level_to(ch_open, holo, -5.5), 0.01)
    place(mix, level_to(ch_close, holo, -6.5), (lead + len(v)) / SR + 0.01)

    mix = d.sosfilt(d.sos_cat(d.butter_hp(55.0, 2), d.butter_lp(3500.0, 4)), mix)
    return d.fade(mix, 2.0, 25.0)


def chain_naboo_beacon(raw: np.ndarray, female_base: bool, rng: np.random.Generator) -> np.ndarray:
    """Encrypted Jedi holo-chirp + crackling long-range Mace Windu transmission."""
    # Start from Mace's deep baritone vocal foundation
    semi = -5.2 if female_base else -2.2
    v = pitch_formant_shift(raw, semi, speed=0.98)
    v = soft_compress_speech(v, thresh_db=-19.0, ratio=3.0)
    v = d.sosfilt(
        d.sos_cat(
            d.butter_hp(120.0, 2),
            d.bq_peak(175.0, 4.0, 0.9),     # preserve Mace's unmistakable baritone chest even over subspace!
            d.bq_peak(1050.0, 2.2, 1.0),
            d.butter_lp(2950.0, 4),
        ),
        v,
    )

    lead = int(0.46 * SR)
    tail = int(0.32 * SR)
    n = lead + len(v) + tail
    t = np.arange(n) / SR
    buf = np.zeros(n, dtype=np.float64)
    buf[lead:lead + len(v)] = v

    # Subspace carrier modulation + battle-damaged static crackle
    buf *= 1.0 + 0.06 * np.sin(TAU * 60.0 * t) + 0.05 * smooth_noise(n, 14.0, rng)
    pk = float(np.max(np.abs(buf))) + 1e-12
    buf = d.soft_sat(buf / pk * 1.15, 1.35) * pk

    # Intermittent subspace static swells (stronger between phrases, gentle during speech)
    speech_env = d.sosfilt(d.butter_lp(8.0, 2), np.abs(buf))
    speech_env /= float(np.max(speech_env)) + 1e-12
    crack_imp = (rng.random(n) < 0.0028) * rng.standard_normal(n) * 5.0
    static = d.band_noise(n, 420.0, 2700.0, rng, order=2, color="pink") * 0.5 + \
        d.sosfilt(d.butter_bp(550.0, 2800.0, 2), crack_imp) * 0.9
    static *= (0.45 + 0.75 * (1.0 - np.clip(speech_env * 1.6, 0.0, 0.85)))
    static *= seg_env(t, 0.08, 0.06, n / SR - 0.24, 0.10)

    # Carrier hum
    hum = (0.6 * np.sin(TAU * 60.0 * t) + 0.35 * np.sin(TAU * 120.0 * t + 0.3)) * \
        seg_env(t, 0.10, 0.06, n / SR - 0.26, 0.10)

    mix = buf + level_to(static, buf, -17.5) + level_to(hum, buf, -23.0)

    # Opening encrypted Jedi beacon chirp + closing squelch drop
    beacon = _jedi_beacon_chirp(rng)
    place(mix, level_to(beacon, buf, -4.0), 0.005)
    ch_close = _holo_chirp(rng, closing=True)
    place(mix, level_to(ch_close, buf, -7.5), (lead + len(v)) / SR + 0.04)

    mix = d.sosfilt(d.sos_cat(d.butter_hp(55.0, 2), d.butter_lp(3300.0, 4)), mix)
    return d.fade(mix, 2.0, 40.0)


def _temple_klaxon(rng: np.random.Generator, dur: float = 0.66) -> np.ndarray:
    """Urgent Jedi Temple emergency warning klaxon (warm dark brassy horn, NOT shrill)."""
    t = d.time_axis(dur)
    n = len(t)
    # Iconic Star Wars downward urgent warning pitch contour (265 -> 225 Hz)
    f0 = 265.0 - 40.0 * (t / dur) ** 1.25
    ph = d.phase_from_freq(f0)
    horn = (
        0.90 * np.sin(ph)
        + 0.72 * np.sin(2.0 * ph + 0.3)
        + 0.45 * np.sin(3.0 * ph + 0.9)
        + 0.25 * np.sin(4.0 * ph + 1.4)
        + 0.12 * np.sin(5.0 * ph + 2.0)
    )
    # Subtle brass grit + siren-housing breath
    horn = d.soft_sat(horn * 0.65, 1.65)
    air = d.band_noise(n, 240.0, 1400.0, rng, order=2, color="pink") * 0.14
    env = seg_env(t, 0.0, 0.045, dur - 0.165, 0.12)
    y = (horn + air) * env
    y = d.sosfilt(d.sos_cat(d.butter_bp(160.0, 2100.0, 4), d.bq_peak(480.0, 2.5, 1.0)), y)
    return d.fade(y, 2.0, 20.0)


def build_order66_alarm(raw_huyang: np.ndarray, female_base: bool,
                        rng: np.random.Generator) -> np.ndarray:
    """Urgent Temple warning klaxon + Professor Huyang shouting Order 66 warning."""
    voice = chain_huyang(raw_huyang, female_base, rng, urgent=True, cockpit=False)
    v_start = 1.18
    total_dur = v_start + len(voice) / SR + 0.30
    n = int(round(total_dur * SR))
    t = np.arange(n) / SR
    out = np.zeros(n, dtype=np.float64)

    # Place Huyang's urgent speech
    place(out, voice, v_start, 1.0)

    # Build klaxon track (2 full blasts upfront, then ducked -9.5 dB underneath Huyang)
    klax_track = np.zeros(n, dtype=np.float64)
    klax = _temple_klaxon(rng, 0.62)
    klax = room_reverb(klax, rng, rt60=0.85, early=[(18, 0.45), (35, 0.32), (56, 0.22)],
                       damp_hz=1600.0, wet_db=-12.0)
    k_times = [0.04, 0.78, 1.90, 3.05, 4.20, 5.35]
    for i, tk in enumerate(k_times):
        if tk < total_dur - 0.55:
            g = 1.0 if i < 2 else 0.27  # -11.4 dB once Huyang speaks so every word is crystal clear
            place(klax_track, klax, tk, g)

    # Distant muffled Temple corridor breach rumble (-22 dB)
    rumble = d.band_noise(n, 45.0, 480.0, rng, order=4, color="brown") * \
        (0.55 + 0.45 * np.abs(smooth_noise(n, 3.2, rng))) * seg_env(t, 0.0, 0.15, total_dur - 0.45, 0.30)

    out = out + level_to(klax_track, voice, -4.5) + level_to(rumble, voice, -22.0)
    out = d.sosfilt(d.sos_cat(d.butter_hp(40.0, 2), d.butter_lp(4200.0, 4)), out)
    return d.fade(out, 3.0, 45.0)


def _glottal_train(f0: np.ndarray, rng: np.random.Generator, open_q: float = 0.52,
                   jitter: float = 0.045, shimmer: float = 0.18, sr: int = SR) -> tuple[np.ndarray, np.ndarray]:
    n = len(f0)
    f = f0 * (1.0 + jitter * smooth_noise(n, 34.0, rng, sr))
    ph = np.cumsum(f) / sr
    frac = ph % 1.0
    tp = open_q * 0.64
    tn = open_q * 0.36
    flow = np.where(
        frac < tp,
        0.5 - 0.5 * np.cos(math.pi * frac / tp),
        np.where(frac < tp + tn, np.cos(0.5 * math.pi * (frac - tp) / tn), 0.0),
    )
    dflow = np.diff(flow, prepend=0.0) * sr / np.maximum(f, 35.0)
    amp = 1.0 + shimmer * smooth_noise(n, 28.0, rng, sr)
    return dflow * amp, flow


def synth_sith_jarjar_laugh(rng: np.random.Generator) -> np.ndarray:
    """Synthesize a raspy, menacing, descending Gungan-Sith cackle (~1.48 s) for Jar Jar's final line."""
    # 6 rhythmic sinister laugh syllables: quirky high rasp descending into dark Sith throat cackle
    bursts = [
        # (t0, dur, f0_start, f0_end, (F1, F2, F3), gain)
        (0.02, 0.14, 178.0, 146.0, (660.0, 1620.0, 2380.0), 0.72),  # heh
        (0.20, 0.15, 168.0, 134.0, (690.0, 1480.0, 2340.0), 0.84),  # heh
        (0.39, 0.18, 192.0, 128.0, (740.0, 1220.0, 2280.0), 1.00),  # HAA!
        (0.61, 0.17, 152.0, 112.0, (650.0, 1140.0, 2240.0), 0.92),  # haa
        (0.82, 0.18, 134.0, 96.0,  (590.0, 1020.0, 2180.0), 0.82),  # haa
        (1.03, 0.36, 112.0, 74.0,  (520.0, 920.0,  2120.0), 0.70),  # haaa-grrr...
    ]
    dur = 1.50
    n = int(round(dur * SR))
    y = np.zeros(n, dtype=np.float64)

    for idx, (t0, bd, fa, fb, fmts, g) in enumerate(bursts):
        m = int(round(bd * SR))
        tt = np.arange(m) / SR
        u = tt / bd
        # Quirk-to-sinister downward chuckle pitch contour
        f0 = fa + (fb - fa) * (u ** 0.85) + 6.0 * np.sin(TAU * 11.0 * tt) * np.exp(-u * 2.0)
        src, flow = _glottal_train(f0, rng, open_q=0.46, jitter=0.055, shimmer=0.22)
        # Raspy aspirated breath (menacing wheeze + Gungan cheek-pouch resonance)
        asp = d.sosfilt(d.butter_bp(420.0, 2500.0, 2), rng.standard_normal(m)) * (0.45 + 0.9 * flow)
        exc = src + asp * 3.4
        sos = d.sos_cat(
            klatt_res(fmts[0], 95.0),
            klatt_res(fmts[1], 130.0),
            klatt_res(fmts[2], 180.0),
            d.bq_peak(165.0, 4.5, 0.9),
            d.bq_peak(700.0, 3.0, 1.4),  # Gungan nasal pouch resonance
        )
        syl = d.sosfilt(sos, exc)
        # Initial glottal 'h' breath burst
        h_n = min(m, int(0.032 * SR))
        h_asp = d.sosfilt(d.butter_bp(500.0, 2200.0, 2), burst(32.0, rng, 14.0))[:h_n]
        syl[:h_n] += h_asp * (float(np.max(np.abs(syl))) + 1e-9) * 0.24
        # Final syllable adds sinister vocal-fry rasp
        if idx == len(bursts) - 1:
            fry_f = 58.0 * (1.0 + 0.16 * smooth_noise(m, 22.0, rng))
            fsrc, _ = _glottal_train(fry_f, rng, open_q=0.32, jitter=0.14, shimmer=0.28)
            fry = d.sosfilt(d.sos_cat(klatt_res(500.0, 110.0), klatt_res(950.0, 150.0)), fsrc)
            syl += level_to(fry * (u ** 1.4), syl, -4.5)
        syl *= seg_env(tt, 0.0, 0.016, max(0.01, bd - 0.066), 0.050)
        syl = syl / (float(np.max(np.abs(syl))) + 1e-12)
        place(y, syl, t0, g)

    y = d.sosfilt(d.sos_cat(d.butter_hp(75.0, 2), d.bq_highshelf(2300.0, -4.0, 0.8), d.butter_lp(4200.0, 4)), y)
    return d.fade(y, 3.0, 50.0)


def chain_jarjar(raw: np.ndarray, female_base: bool, rng: np.random.Generator,
                 mode: str = "reveal", append_laugh: bool = False) -> np.ndarray:
    """Darth Jar Jar (Gungan Sith Lord): quirky-upward to sinister-downward pitch warp +
    dual-layer dark Sith sub-octave shadow (-11 dB, 110-260 Hz) + cavernous Naboo Hangar reflection."""
    # Smooth varispeed pitch contour: playful/quirky Gungan inflection plunging into dark Sith drop!
    # With female base, baseline ratio shifts female VTL into male/Gungan (~0.88 quirky -> ~0.72 dark Sith).
    # With male base, ratio shifts (~1.10 quirky -> ~0.88 dark Sith).
    s = 1.0 if female_base else 1.24

    if mode == "reveal":
        # "Yousa thought Palpatine was da Dark Lord? Oh, mooey mooey [DROP ->] mistaken, Master Windu!"
        def rate_fn(u: np.ndarray) -> np.ndarray:
            quirk = 0.032 * np.sin(TAU * 3.8 * u) * np.clip((0.68 - u) / 0.25, 0.0, 1.0)
            drop = 1.0 / (1.0 + np.exp(-(u - 0.64) / 0.075))
            return s * (0.91 - 0.19 * drop + quirk)
    elif mode == "mace_fall":
        # "Meesa been waitin' a long time [DROP ->] for dis, Jedi!"
        def rate_fn(u: np.ndarray) -> np.ndarray:
            quirk = 0.028 * np.sin(TAU * 3.0 * u) * np.clip((0.55 - u) / 0.22, 0.0, 1.0)
            drop = 1.0 / (1.0 + np.exp(-(u - 0.52) / 0.085))
            return s * (0.88 - 0.16 * drop + quirk)
    else:
        # "Theesa just da beginning... [DROP ->] theresa whole army of meesa clones!"
        def rate_fn(u: np.ndarray) -> np.ndarray:
            quirk = 0.024 * np.sin(TAU * 3.2 * u) * np.clip((0.46 - u) / 0.20, 0.0, 1.0)
            drop = 1.0 / (1.0 + np.exp(-(u - 0.45) / 0.085))
            return s * (0.86 - 0.15 * drop + quirk)

    v = resample_varispeed(raw, rate_fn)
    v = soft_compress_speech(v, thresh_db=-18.5, ratio=2.7)

    # Gungan vocal character EQ (expressive cheek-pouch resonance + razor-clear diction, capped <= 4.8 kHz)
    v = d.sosfilt(
        d.sos_cat(
            d.butter_hp(75.0, 2),
            d.bq_peak(165.0, 2.0, 0.9),
            d.bq_peak(700.0, 2.8, 1.45),
            d.bq_peak(1750.0, 4.5, 0.85),
            d.bq_peak(2750.0, 2.2, 1.05),
            d.butter_lp(4800.0, 4),
        ),
        v,
    )

    if append_laugh:
        laugh = synth_sith_jarjar_laugh(rng)
        laugh = level_to(laugh, v, -1.8)
        gap = np.zeros(int(0.14 * SR), dtype=np.float64)
        v = np.concatenate([v, gap, laugh])

    # Dual-layer dark Sith sub-octave shadow (-11 dB, 110-260 Hz growl)
    shadow = pitch_formant_shift(v, -11.5, speed=1.00)
    if len(shadow) < len(v):
        shadow = np.pad(shadow, (0, len(v) - len(shadow)))
    else:
        shadow = shadow[:len(v)]
    shadow = d.sosfilt(d.butter_bp(110.0, 260.0, 4), shadow)
    spk = float(np.max(np.abs(shadow))) + 1e-12
    shadow = d.soft_sat(shadow / spk * 1.45, 1.5) * spk
    shadow = d.sosfilt(d.butter_lp(360.0, 4), shadow)
    # Swell the Sith shadow subtly stronger in the second half (menacing reveal arc!)
    u_v = np.linspace(0.0, 1.0, len(v))
    shadow_env = 0.72 + 0.45 * (1.0 / (1.0 + np.exp(-(u_v - 0.50) / 0.12)))
    v = v + level_to(shadow * shadow_env, v, -11.0)

    # Cavernous Naboo Theed Hangar dark reflection
    early = [(24, 0.44), (43, 0.36), (68, 0.28), (96, 0.20), (132, 0.14)]
    v = room_reverb(v, rng, rt60=1.30, early=early, damp_hz=1500.0, lo_hz=85.0,
                    predelay=0.014, wet_db=-14.0)
    v = d.sosfilt(d.sos_cat(d.butter_hp(55.0, 2), d.butter_lp(4800.0, 4)), v)
    return d.fade(v, 3.0, 65.0)


# ==============================================================================
# VR LIGHTSABER FORGE, SPACE FLIGHT & SITH REVEAL SFX (6 WAVs)
# ==============================================================================


def _steel_latch(rng: np.random.Generator, body_hz: float = 240.0,
                 metal: tuple[float, ...] = (940.0, 1520.0, 2380.0),
                 dur_ms: float = 8.0, weight: float = 1.0) -> np.ndarray:
    """Purely mechanical noise-excited beveled steel latch (Q <= 2.8, ZERO tonal chime)."""
    exc = burst(dur_ms, rng, dur_ms / 3.4)
    modes = [(body_hz * rng.uniform(0.96, 1.04), 2.1, 1.0 * weight)]
    for i, f in enumerate(metal):
        modes.append((f * rng.uniform(0.96, 1.04), min(2.8, 2.2 + 0.25 * i), 0.52 / (1.0 + 0.45 * i)))
    modes.append((rng.uniform(460.0, 640.0), 2.3, 0.72))
    return resonate(exc, modes, tail_s=0.032)


def sfx_camp_part_snap() -> np.ndarray:
    """13. Crisp magnetic metallic hilt lock-in clack (160-450 Hz thud + steel detent, ZERO chime)."""
    rng = np.random.default_rng(300013)
    dur = 0.34
    n = int(round(dur * SR))
    t = np.arange(n) / SR
    y = np.zeros(n, dtype=np.float64)

    # (1) Brief magnetic draw-in seating tug (140-230 Hz damped induction noise, zero tone)
    pull = d.band_noise(int(0.024 * SR), 140.0, 260.0, rng, order=2, color="brown")
    pull *= seg_env(np.arange(len(pull)) / SR, 0.0, 0.008, 0.006, 0.010)
    place(y, pull, 0.002, 0.38)

    # (2) Heavy machined hilt sleeve/emitter housing thunk (160-450 Hz mechanical thud)
    exc_thud = burst(16.0, rng, 5.5, color="pink")
    thunk = resonate(
        exc_thud,
        [(178.0, 2.2, 1.05), (282.0, 2.4, 0.85), (415.0, 2.3, 0.60)],
        tail_s=0.075,
    )
    thunk *= np.exp(-np.arange(len(thunk)) / SR / 0.028)
    place(y, thunk, 0.020, 1.00)

    # (3) Primary beveled steel detent latch snap (crisp damped steel click, Q <= 2.7, zero chime)
    latch1 = _steel_latch(rng, body_hz=260.0, metal=(990.0, 1640.0, 2520.0), dur_ms=6.5, weight=0.90)
    place(y, latch1, 0.023, 1.75)

    # (4) Secondary precision lock-ring pawl click ("ka-CHUNK!" two-stage tactile lock)
    latch2 = _steel_latch(rng, body_hz=330.0, metal=(1280.0, 2060.0, 2980.0), dur_ms=4.0, weight=0.80)
    place(y, latch2, 0.044, 1.45)

    # (5) Tiny pneumatic clamp settle hiss (350-2000 Hz, -15 dB)
    puff = d.band_noise(int(0.055 * SR), 350.0, 2000.0, rng, order=2, color="pink")
    puff *= seg_env(np.arange(len(puff)) / SR, 0.0, 0.005, 0.012, 0.038)
    y = y + level_to(np.pad(puff, (int(0.048 * SR), max(0, n - int(0.048 * SR) - len(puff))))[:n], y, -15.0)

    # Balanced mechanical mastering EQ: solid 160-450 Hz weight + crisp 1-3 kHz detent, capped <= 4.3 kHz
    y = d.sosfilt(
        d.sos_cat(
            d.butter_hp(70.0, 2),
            d.bq_peak(280.0, 2.2, 0.9),
            d.bq_peak(1750.0, 3.2, 0.85),
            d.butter_lp(4300.0, 4),
        ),
        y,
    )
    return d.fade(y, 0.4, 28.0)


def sfx_camp_crystal_seat() -> np.ndarray:
    """14. Resonant Kyber crystal locking into chamber (110-440 Hz warm hum swell + plasma arc + sub pulse)."""
    rng = np.random.default_rng(300014)
    dur = 1.68
    t = d.time_axis(dur)
    n = len(t)
    y = np.zeros(n, dtype=np.float64)

    # (1) Physical crystal cradle prong detent click at t=0.005 s
    cradle = _steel_latch(rng, body_hz=260.0, metal=(1100.0, 1820.0), dur_ms=6.0, weight=0.95)
    place(y, cradle, 0.005, 0.65)

    # (2) Deep Quest-audible sub-bass attunement pulse (48 -> 74 -> 55 Hz + 2nd/3rd harmonics)
    f_sub = np.where(t < 0.22, 48.0 + 26.0 * (t / 0.22) ** 1.4, 55.0 + 19.0 * np.exp(-(t - 0.22) / 0.24))
    ph_sub = d.phase_from_freq(f_sub)
    sub_env = seg_env(t, 0.015, 0.055, 0.22, 0.72)
    sub = (
        np.sin(ph_sub)
        + 0.48 * np.sin(2.0 * ph_sub + 0.4)
        + 0.24 * np.sin(3.0 * ph_sub + 1.0)
    ) * sub_env
    sub = d.force_hpf(sub)

    # (3) Deep warm Kyber harmonic hum swell (110-440 Hz organic beating choir + projector buzz)
    swell_env = seg_env(t, 0.035, 0.30, 0.55, 0.76)
    hum = np.zeros(n, dtype=np.float64)
    partials = [
        (110.0, 1.00, 0.35),
        (165.0, 0.72, 0.50),
        (220.0, 0.64, 0.65),
        (330.0, 0.38, 0.85),
        (440.0, 0.24, 1.10),
    ]
    for f0, amp, beat in partials:
        f_drift = f0 * (0.985 + 0.015 * np.clip(t / 0.28, 0.0, 1.0))
        ph = d.phase_from_freq(f_drift, phase0=rng.uniform(0.0, TAU))
        hum += amp * (0.68 * np.sin(ph) + 0.32 * np.sin(ph + TAU * beat * t + 0.7))
    # Subtle warm magnetic chamber air breath
    breath = d.band_noise(n, 160.0, 620.0, rng, order=2, color="pink") * (0.6 + 0.4 * np.sin(TAU * 4.5 * t))
    hum = (hum + level_to(breath, hum, -14.0)) * swell_env

    # (4) Electrical plasma arc containment lock (0.14 - 0.54 s: warm plasma crackle + energy surge)
    arc = np.zeros(n, dtype=np.float64)
    for _ in range(28):
        t_sp = 0.13 + rng.exponential(0.14)
        if t_sp < 0.72:
            g = resonate(burst(rng.uniform(1.5, 4.5), rng, 1.2),
                         [(rng.uniform(650.0, 2200.0), 2.2, 1.0), (rng.uniform(1300.0, 3100.0), 2.0, 0.45)],
                         tail_s=0.018)
            place(arc, g, t_sp, rng.uniform(0.35, 1.0) * math.exp(-(t_sp - 0.13) / 0.22))
    # Rising plasma field lock surge (180 -> 390 Hz)
    t_arc = np.maximum(0.0, t - 0.12)
    f_arc = 180.0 + 210.0 * np.clip(t_arc / 0.24, 0.0, 1.0) ** 1.3
    surge = (np.sin(d.phase_from_freq(f_arc)) + 0.35 * np.sin(2.0 * d.phase_from_freq(f_arc))) * \
        seg_env(t, 0.12, 0.06, 0.12, 0.28)
    arc = d.sosfilt(d.butter_bp(240.0, 3500.0, 4), arc + level_to(surge, arc, -3.0))

    mix = hum + level_to(sub, hum, -2.5) + level_to(arc, hum, -8.5) + level_to(y, hum, -7.0)
    mix = d.sosfilt(
        d.sos_cat(
            d.butter_hp(32.0, 4),
            d.bq_peak(210.0, 2.5, 0.9),
            d.bq_highshelf(2100.0, -4.5, 0.8),
            d.butter_lp(4400.0, 4),
        ),
        mix,
    )
    return d.fade(mix, 2.0, 90.0)


def sfx_camp_eta2_cockpit_loop() -> np.ndarray:
    """15. Seamless 3.0 s Eta-2 twin-ion cockpit hum + hull vibration (55-240 Hz warm body, NOT shrill)."""
    T = 3.0
    rng = np.random.default_rng(300015)
    t = d.time_axis(T)
    n = len(t)
    g = 1.0 / T  # exact 1/3 Hz periodic loop grid

    # Twin-ion engine warm core: L = 64.0 Hz (192*g), R = 64.333 Hz (193*g) -> slow 0.333 Hz twin beating
    fL = 192.0 * g
    fR = 193.0 * g
    phL = TAU * fL * t
    phR = TAU * fR * t
    phis = rng.uniform(0.0, TAU, 8)
    core = np.zeros(n, dtype=np.float64)
    for k in range(1, 7):
        amp = (k ** -1.35) * (1.2 if k <= 3 else 0.75)
        core += amp * (np.sin(k * phL + phis[k - 1]) + 0.82 * np.sin(k * phR + phis[k - 1] * 0.6))

    # Periodic subtle cockpit airflow / throttle micro-modulation (all on integer multiples of g)
    mod = 1.0 + 0.045 * np.sin(TAU * 1.0 * g * t + 0.2) + 0.025 * np.sin(TAU * 3.0 * g * t + 1.4) + \
        0.015 * np.sin(TAU * 7.0 * g * t + 0.8)
    core *= mod

    # Subtle hull structural vibration (48-190 Hz circular brown noise)
    hull = d.band_noise(n, 48.0, 190.0, rng, order=4, color="brown", circular=True)
    hull *= 0.85 + 0.15 * np.sin(TAU * 2.0 * g * t + 0.9)

    # Gentle twin-ion turbine purr (warm 260-640 Hz resonant pulse + soft 350-1250 Hz cabin turbine air, NOT shrill!)
    pulse = np.zeros(n, dtype=np.float64)
    for k in range(1, 14):
        pulse += (k ** -0.9) * np.sin(k * phL + 0.3 * k)
    purr = (
        d.sosfilt(d.bq_bandpass(295.0, 2.6), pulse, circular=True)
        + 0.65 * d.sosfilt(d.bq_bandpass(445.0, 2.4), pulse, circular=True)
        + 0.32 * d.sosfilt(d.bq_bandpass(620.0, 2.2), pulse, circular=True)
    )
    air = d.band_noise(n, 320.0, 1250.0, rng, order=2, color="pink", circular=True) * \
        (0.88 + 0.12 * np.sin(TAU * 4.0 * g * t + 2.1))

    y = core + level_to(hull, core, -7.0) + level_to(purr, core, -5.0) + level_to(air, core, -12.5)
    y = d.sosfilt(
        d.sos_cat(
            d.butter_hp(40.0, 2),
            d.bq_peak(140.0, 3.2, 0.85),
            d.bq_highshelf(1150.0, -4.5, 0.8),
            d.butter_lp(2000.0, 4),
        ),
        y,
        circular=True,
    )
    return d.best_loop_rotation(y)


def _single_eta2_cannon(rng: np.random.Generator, pm: float = 1.0) -> np.ndarray:
    """One Eta-2 Actis laser cannon barrel burst (180->90 Hz thump + rapid ion zap <= 4.5 kHz)."""
    dur = 0.36
    t = d.time_axis(dur)
    n = len(t)

    # (1) Cockpit recoil thump: 180 -> 90 Hz
    fk = exp_sweep(t, 182.0 * pm, 88.0 * pm, 0.016)
    phk = d.phase_from_freq(fk)
    kick = (np.sin(phk) + 0.35 * np.sin(2.0 * phk + 0.4)) * attack_env(t, 0.0008) * np.exp(-t / 0.056)

    # (2) Wing-mount hull resonance body (240 / 365 / 510 Hz)
    body = resonate(burst(14.0, rng, 4.5), [(245.0 * pm, 3.5, 1.0), (365.0 * pm, 3.8, 0.82), (510.0 * pm, 3.2, 0.52)],
                    tail_s=dur)[:n] * np.exp(-t / 0.070)

    # (3) Iconic starfighter rapid laser cannon zap: 3350 -> 285 Hz (harmonics capped <= 4.2 kHz)
    fz = exp_sweep(t, 3350.0 * pm, 285.0 * pm, 0.026) * (1.0 + 0.015 * smooth_noise(n, 70.0, rng))
    phz = d.phase_from_freq(fz)
    zap = np.sin(phz)
    for k, a in ((2, 0.44), (3, 0.18)):
        zap += a * np.clip((4300.0 - k * fz) / 700.0, 0.0, 1.0) * np.sin(k * phz + 0.8 * k)
    zap *= (1.0 + 0.24 * d.band_noise(n, 320.0, 1500.0, rng, order=2))
    zap *= attack_env(t, 0.0012) * np.exp(-t / 0.088)

    # (4) Capacitor plasma discharge transient
    cap = d.band_noise(n, 220.0, 2000.0, rng, order=2) * attack_env(t, 0.0006) * np.exp(-t / 0.016)

    mix = kick + level_to(body, kick, 1.8) + level_to(zap, kick, 2.2) + level_to(cap, kick, -7.5)
    pk = float(np.max(np.abs(mix))) + 1e-12
    mix = d.soft_sat(mix / pk * 1.45, 1.75) * pk
    return mix


def sfx_camp_eta2_laser() -> np.ndarray:
    """16. Punchy twin starfighter laser cannon burst (staggered twin-linked cannons, <= 4.5 kHz)."""
    rng = np.random.default_rng(300016)
    dur = 0.48
    n = int(round(dur * SR))
    y = np.zeros(n, dtype=np.float64)

    shot1 = _single_eta2_cannon(rng, pm=1.015)
    shot2 = _single_eta2_cannon(rng, pm=0.955)
    place(y, shot1, 0.002, 1.00)
    place(y, shot2, 0.086, 0.94)  # tight twin-linked starfighter double-tap!

    # Tight cockpit hull reflection (17 ms)
    d_idx = int(0.017 * SR)
    refl = d.sosfilt(d.butter_lp(1800.0, 2), y)
    y[d_idx:] += 0.20 * refl[:n - d_idx]

    y = d.sosfilt(
        d.sos_cat(
            d.butter_hp(48.0, 2),
            d.bq_peak(250.0, 3.2, 0.9),
            d.bq_highshelf(2300.0, -3.5, 0.8),
            d.butter_lp(4450.0, 4),
        ),
        y,
    )
    return d.fade(y, 0.3, 35.0)


def sfx_camp_hyperspace_jump() -> np.ndarray:
    """17. Dramatic hyperdrive spool-up -> momentary vacuum beat -> deep sub-bass slipstream boom & starlight whoosh."""
    rng = np.random.default_rng(300017)
    dur = 3.85
    t = d.time_axis(dur)
    n = len(t)

    # --- Act 1 (0.00 - 1.44 s): Hyperdrive motivator spool-up (warm rising turbine choir + cabin suction)
    spool_end = 1.44
    u1 = np.clip(t / spool_end, 0.0, 1.0)
    env1 = seg_env(t, 0.0, 0.14, spool_end - 0.22, 0.08) * (0.28 + 0.72 * (u1 ** 1.35))
    f_sp = 62.0 + 235.0 * (u1 ** 1.85)  # rises warmly 62 -> 297 Hz (never shrill!)
    ph_sp = d.phase_from_freq(f_sp)
    turb = (
        np.sin(ph_sp)
        + 0.58 * np.sin(2.0 * ph_sp + 0.4)
        + 0.32 * np.sin(3.0 * ph_sp + 1.0)
        + 0.16 * np.sin(4.0 * ph_sp + 1.6)
    )
    # Accelerating motivator throb (5 -> 21 Hz)
    ph_throb = d.phase_from_freq(5.0 + 16.0 * (u1 ** 1.6))
    turb *= (0.82 + 0.18 * np.sin(ph_throb)) * env1
    suction = d.tv_bandpass(d.pink(n, rng), 160.0 + 820.0 * (u1 ** 1.6), q=1.2) * env1
    act1 = d.sosfilt(d.butter_lp(2600.0, 4), turb + level_to(suction, turb, -5.5))

    # --- Act 2 (1.44 - 1.54 s): Dramatic 100 ms vacuum contraction beat (subtle inward low-end pull)
    impl_env = seg_env(t, 1.40, 0.08, 0.02, 0.05)
    impl = d.band_noise(n, 70.0, 340.0, rng, order=2, color="brown") * impl_env * 0.25

    # --- Act 3 (1.54 - 3.85 s): Massive deep sub-bass slipstream boom + rushing starlight whoosh
    t_boom = 1.54
    tb = np.maximum(0.0, t - t_boom)
    active_b = (t >= t_boom).astype(np.float64)

    # Quest-audible sub-bass slipstream drop (86 -> 38 Hz + rich 2nd..5th psychoacoustic harmonics)
    fb = exp_sweep(tb, 86.0, 38.0, 0.22)
    phb = d.phase_from_freq(fb)
    sub_env = active_b * attack_env(tb, 0.010) * np.exp(-tb / 0.72)
    harm_env = active_b * attack_env(tb, 0.008) * np.exp(-tb / 0.48)
    sub = np.sin(phb) * sub_env
    harm = np.zeros(n, dtype=np.float64)
    for k, db in ((2, -5.5), (3, -7.0), (4, -8.8), (5, -10.5)):
        keep = np.clip((310.0 - k * fb) / 55.0, 0.0, 1.0)
        harm += (10.0 ** (db / 20.0)) * keep * np.sin(k * phb + 0.6 * k)
    boom_core = d.force_hpf(sub + harm * harm_env)

    # Rushing starlight slipstream whoosh (swept 1950 -> 240 Hz + warm tunnel roar + crystalline starlight trail)
    fc_whoosh = 240.0 + 1710.0 * np.exp(-tb / 0.62)
    whoosh_env = active_b * attack_env(tb, 0.032) * np.exp(-tb / 0.88)
    whoosh = d.tv_bandpass(d.pink(n, rng), fc_whoosh, q=1.05) * whoosh_env
    tunnel = d.band_noise(n, 85.0, 440.0, rng, order=4, color="brown") * \
        active_b * attack_env(tb, 0.025) * np.exp(-tb / 0.95)
    # Warm starlight harmonic streak (damped <= 3.6 kHz)
    f_star = exp_sweep(tb, 620.0, 210.0, 0.55)
    ph_st = d.phase_from_freq(f_star)
    stars = (np.sin(ph_st) + 0.45 * np.sin(1.5 * ph_st + 0.5) + 0.25 * np.sin(2.0 * ph_st + 1.1)) * \
        active_b * attack_env(tb, 0.05) * np.exp(-tb / 0.68)

    act3 = (
        boom_core
        + level_to(whoosh, boom_core, -2.0)
        + level_to(tunnel, boom_core, -4.5)
        + level_to(stars, boom_core, -11.5)
    )

    mix = level_to(act1, act3, -4.5) + impl + act3
    mix = d.sosfilt(
        d.sos_cat(
            d.butter_hp(28.0, 4),
            d.bq_peak(135.0, 2.8, 0.85),
            d.bq_highshelf(2200.0, -4.5, 0.8),
            d.butter_lp(4400.0, 4),
        ),
        mix,
    )
    return d.fade(mix, 8.0, 180.0)


def sfx_camp_sith_reveal_drop() -> np.ndarray:
    """18. Cinematic Darth Jar Jar reveal sub-bass horn/drop:
    36-95 Hz deep sub + 110-240 Hz dark brassy Quest-audible harmonic + eerie high-damped whisper trail.
    Strictly obeys Quest-audible Force/Sith spectral rails (< 1.5% energy > 1 kHz, < 0.5% < 28 Hz)."""
    rng = np.random.default_rng(300018)
    dur = 3.25
    t = d.time_axis(dur)
    n = len(t)

    # (1) Brief dark reverse-suction swell into impact (0.00 - 0.16 s)
    pre_env = seg_env(t, 0.0, 0.13, 0.01, 0.04) * ((np.clip(t / 0.14, 0.0, 1.0)) ** 2.0)
    pre = d.band_noise(n, 75.0, 340.0, rng, order=4, color="brown") * pre_env

    # (2) Deep Sith reveal sub-bass horn/drop (0.14 - 3.15 s)
    t0 = 0.14
    td = np.maximum(0.0, t - t0)
    on = (t >= t0).astype(np.float64)

    # Ominous dropping fundamental: 72 Hz -> 40 Hz (sustained 38-55 Hz sub body)
    f0 = exp_sweep(td, 74.0, 40.0, 0.28)
    f0_det = f0 * 1.0085  # twin detuned dark brass beats slowly (~0.35 Hz)
    ph1 = d.phase_from_freq(f0)
    ph2 = d.phase_from_freq(f0_det, phase0=0.8)

    sub_env = on * attack_env(td, 0.018) * np.exp(-td / 1.15)
    brass_env = on * attack_env(td, 0.014) * np.exp(-td / 0.88)

    # Layer A: 36-95 Hz deep sub core
    sub = (0.72 * np.sin(ph1) + 0.35 * np.sin(ph2)) * sub_env

    # Layer B: 75-240 Hz dark brassy Quest-audible harmonics (2nd..5th + ominous minor-2nd/tritone shadow)
    brass = np.zeros(n, dtype=np.float64)
    for k, db in ((2, -3.5), (3, -5.0), (4, -7.2), (5, -9.8)):
        fk = k * f0
        keep = np.clip((290.0 - fk) / 55.0, 0.0, 1.0)
        brass += (10.0 ** (db / 20.0)) * keep * (0.68 * np.sin(k * ph1 + 0.55 * k) + 0.32 * np.sin(k * ph2 + 0.9 * k))
    # Subtle dissonant Sith horn overtone (tritone / dark fifth around 115-175 Hz)
    f_tri = f0 * 2.828  # ~113-209 Hz dark tritone brass color
    tri_keep = np.clip((260.0 - f_tri) / 45.0, 0.0, 1.0)
    ph_tri = d.phase_from_freq(f_tri, phase0=1.2)
    brass += 0.24 * tri_keep * np.sin(ph_tri) * np.clip((td - 0.12) / 0.25, 0.0, 1.0)
    # Warm brass harmonic enrichment (strictly low-passed afterwards so zero > 1 kHz bleed!)
    bpk = float(np.max(np.abs(brass))) + 1e-12
    brass = d.soft_sat(brass / bpk * 1.35, 1.45) * bpk * brass_env

    # Layer C: Dark sub-pressure rumble bed (85-290 Hz pulsing slowly at 3.2 Hz)
    rumble = d.band_noise(n, 85.0, 290.0, rng, order=4, color="brown") * \
        on * attack_env(td, 0.04) * np.exp(-td / 1.05) * (0.78 + 0.22 * np.sin(TAU * 3.2 * td))

    # Layer D: Eerie high-damped dark Sith whisper trail (0.45 - 3.15 s, strictly LP <= 720 Hz so < 1.5% > 1 kHz!)
    tw = np.maximum(0.0, t - 0.42)
    w_env = (t >= 0.42).astype(np.float64) * attack_env(tw, 0.28) * np.exp(-tw / 0.95)
    w_noise = d.pink(n, rng) * (0.65 + 0.35 * smooth_noise(n, 6.5, rng))
    # Morphing dark vowel formant sweep (520 -> 260 Hz haunted dark-side exhale)
    fc_w = 250.0 + 300.0 * np.exp(-tw / 0.90)
    whisper = d.tv_bandpass(w_noise, fc_w, q=2.6) * w_env
    whisper += 0.55 * d.sosfilt(d.bq_bandpass(360.0, 3.0), w_noise) * w_env * (0.6 + 0.4 * np.sin(TAU * 2.4 * tw))
    whisper = d.sosfilt(d.butter_lp(720.0, 6), whisper)

    core = sub + level_to(brass, sub, -0.5)
    mix = core + level_to(rumble, core, -7.5) + level_to(whisper, core, -10.5) + level_to(pre, core, -10.5)

    # Minimum-phase 28 Hz 4th-order HPF + dark 580 Hz 6th-order LP -> guarantees < 0.5% < 28 Hz AND << 1.5% > 1 kHz
    mix = d.force_hpf(mix)
    mix = d.sosfilt(d.sos_cat(d.bq_peak(145.0, 2.8, 0.9), d.butter_lp(580.0, 6)), mix)
    return d.fade(mix, 4.0, 220.0)


# ==============================================================================
# ASSET REGISTRY & MAIN PIPELINE
# ==============================================================================

# (stem, target_rms_db, is_loop, is_sub_meter, kind)
ASSET_SPECS: list[tuple[str, float, bool, bool, str]] = [
    # Story Dialogue Lines (12 WAVs)
    ("camp_mace_intro",        -14.2, False, False, "dialogue"),
    ("camp_anakin_holocall",   -14.2, False, False, "dialogue"),
    ("camp_mace_depart",       -14.2, False, False, "dialogue"),
    ("camp_huyang_welcome",    -14.2, False, False, "dialogue"),
    ("camp_huyang_complete",   -14.2, False, False, "dialogue"),
    ("camp_order66_alarm",     -14.0, False, False, "dialogue"),
    ("camp_huyang_venator",    -14.2, False, False, "dialogue"),
    ("camp_naboo_beacon",      -14.2, False, False, "dialogue"),
    ("camp_mace_reunion",      -14.2, False, False, "dialogue"),
    ("camp_jarjar_reveal",     -14.1, False, False, "dialogue"),
    ("camp_jarjar_mace_fall",  -14.1, False, False, "dialogue"),
    ("camp_jarjar_final_words",-14.1, False, False, "dialogue"),
    # VR Lightsaber Forge, Space Flight & Sith Reveal SFX (6 WAVs)
    ("camp_part_snap",         -14.2, False, False, "sfx"),
    ("camp_crystal_seat",      -14.1, False, False, "sfx"),
    ("camp_eta2_cockpit_loop", -14.2, True,  False, "sfx"),
    ("camp_eta2_laser",        -13.7, False, False, "sfx"),
    ("camp_hyperspace_jump",   -13.7, False, False, "sfx"),
    ("camp_sith_reveal_drop",  -13.70, False, True,  "sfx"),
]


def render_dialogue(stem: str, raw: np.ndarray, female_base: bool) -> np.ndarray:
    rng = np.random.default_rng(300100 + sum(ord(c) * (i + 1) for i, c in enumerate(stem)))
    if stem == "camp_mace_intro":
        return chain_mace(raw, female_base, rng, hangar=False)
    if stem == "camp_anakin_holocall":
        return chain_anakin_holo(raw, female_base, rng)
    if stem == "camp_mace_depart":
        return chain_mace(raw, female_base, rng, hangar=False)
    if stem == "camp_huyang_welcome":
        return chain_huyang(raw, female_base, rng, urgent=False, cockpit=False)
    if stem == "camp_huyang_complete":
        return chain_huyang(raw, female_base, rng, urgent=False, cockpit=False)
    if stem == "camp_order66_alarm":
        return build_order66_alarm(raw, female_base, rng)
    if stem == "camp_huyang_venator":
        return chain_huyang(raw, female_base, rng, urgent=True, cockpit=True)
    if stem == "camp_naboo_beacon":
        return chain_naboo_beacon(raw, female_base, rng)
    if stem == "camp_mace_reunion":
        return chain_mace(raw, female_base, rng, hangar=True)
    if stem == "camp_jarjar_reveal":
        return chain_jarjar(raw, female_base, rng, mode="reveal", append_laugh=False)
    if stem == "camp_jarjar_mace_fall":
        return chain_jarjar(raw, female_base, rng, mode="mace_fall", append_laugh=False)
    if stem == "camp_jarjar_final_words":
        return chain_jarjar(raw, female_base, rng, mode="final", append_laugh=True)
    raise ValueError(f"Unknown dialogue stem: {stem}")


SFX_BUILDERS: dict[str, Callable[[], np.ndarray]] = {
    "camp_part_snap": sfx_camp_part_snap,
    "camp_crystal_seat": sfx_camp_crystal_seat,
    "camp_eta2_cockpit_loop": sfx_camp_eta2_cockpit_loop,
    "camp_eta2_laser": sfx_camp_eta2_laser,
    "camp_hyperspace_jump": sfx_camp_hyperspace_jump,
    "camp_sith_reveal_drop": sfx_camp_sith_reveal_drop,
}


def verify_and_report(stems: list[str]) -> int:
    spec_map = {s[0]: s for s in ASSET_SPECS}
    failures: list[str] = []
    total_bytes = 0

    print("\n=== ORDER 66 v3.0.0 CAMPAIGN AUDIO VERIFICATION REPORT ===")
    print(f"{'WAV File':30s} | {'Dur':>5s} | {'KB':>6s} | {'K-RMS':>7s} | {'SubRMS':>7s} | {'Peak':>7s} | {'Cent':>6s} | {'>1kHz':>6s} | {'Note'}")
    print("-" * 112)

    for stem in stems:
        p = OUT_DIR / f"{stem}.wav"
        if not p.is_file():
            failures.append(f"Missing output file: {p}")
            continue
        sz = p.stat().st_size
        total_bytes += sz
        x, sr = d.read_wav(p)
        dur = len(x) / sr
        k_db, pk_db = measure_k_active_db(x, sr)
        s_db, _ = measure_sub_active_db(x, sr)
        m = d.metrics(x, sr)
        _, _, is_loop, is_sub, _ = spec_map[stem]
        active_db = s_db if is_sub else k_db

        notes: list[str] = []
        if dur < 0.15:
            failures.append(f"{stem}: suspiciously short ({dur:.3f}s)")
        if not (-14.55 <= active_db <= -13.45):
            failures.append(f"{stem}: active RMS {active_db:+.2f} dBFS outside [-14.5, -13.5]")
        if pk_db > -1.19:
            failures.append(f"{stem}: peak {pk_db:+.2f} dBFS > -1.20 dBFS")
        if m["centroid"] > 4500.0:
            failures.append(f"{stem}: centroid {m['centroid']:.0f} Hz > 4500 Hz (too bright)")
        if m["gt10k"] > 0.05:
            failures.append(f"{stem}: >10 kHz energy {m['gt10k']*100:.2f}% > 5%")

        if is_loop:
            jump = d.seam_jump(x)
            notes.append(f"seam={jump:.5f}")
            if jump >= 0.005:
                failures.append(f"{stem}: loop seam jump {jump:.5f} >= 0.005")

        if stem == "camp_part_snap":
            f_arr, P_arr = d.spectrum(x, sr)
            s_hi = (f_arr >= 500.0) & (f_arr <= 8000.0)
            p2m = float(np.max(P_arr[s_hi]) / (np.mean(P_arr[s_hi]) + 1e-30))
            notes.append(f"tonal_p2m={p2m:.1f}")
            if p2m > 100.0:
                failures.append(f"{stem}: tonal peak/mean {p2m:.1f} > 100 (possible chime)")
            if m["gt5k"] > 0.02:
                failures.append(f"{stem}: >5 kHz energy {m['gt5k']*100:.2f}% > 2%")

        if stem == "camp_sith_reveal_drop":
            sub28 = d.sub28_fraction(x, sr)
            vr_loss = d.vr_speaker_proxy_loss_db(x, sr)
            notes.append(f"sub28={sub28*100:.2f}% vrLoss={vr_loss:.1f}dB b80_300={m['b80_300']*100:.0f}%")
            if m["gt1k"] >= 0.015:
                failures.append(f"{stem}: >1 kHz energy {m['gt1k']*100:.2f}% >= 1.5%")
            if sub28 > 0.005:
                failures.append(f"{stem}: <28 Hz energy {sub28*100:.2f}% > 0.5%")
            if vr_loss > 11.5:
                failures.append(f"{stem}: VR proxy loss {vr_loss:.2f} dB > 11.5 dB")
            if not (-14.55 <= k_db <= -13.45):
                notes.append(f"k_rms={k_db:+.2f}")

        if stem == "camp_eta2_laser":
            notes.append(f">4.5k={d.band_fraction(*d.spectrum(x, sr), 4500.0, sr)*100:.2f}%")

        print(
            f"{stem + '.wav':30s} | {dur:4.2f}s | {sz / 1024:6.1f} | "
            f"{k_db:+6.2f} | {s_db:+6.2f} | {pk_db:+6.2f} | {m['centroid']:5.0f} | "
            f"{m['gt1k'] * 100:5.1f}% | {' '.join(notes)}"
        )

    total_mb = total_bytes / (1024.0 * 1024.0)
    print("-" * 112)
    print(f"Total: {len(stems)} WAVs | {total_mb:.2f} MB (budget < 12.00 MB)")
    if len(stems) == len(ASSET_SPECS) and total_mb >= 12.0:
        failures.append(f"Total size {total_mb:.2f} MB >= 12.0 MB")

    if failures:
        print(f"\nFAIL ({len(failures)} check(s)):")
        for fmsg in failures:
            print(f"  - {fmsg}")
        return 1
    print("OK: All v3.0.0 campaign audio checks PASSED (0 failures).")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate v3.0.0 Padawan Campaign audio (18 camp_*.wav files).")
    parser.add_argument("--only", nargs="*", help="Generate only the specified WAV stems.")
    parser.add_argument("--list", action="store_true", help="List all 18 owned camp_*.wav stems and exit.")
    args = parser.parse_args()

    all_stems = [s[0] for s in ASSET_SPECS]
    if args.list:
        for stem in all_stems:
            print(f"{stem}.wav")
        return 0

    selected = all_stems
    if args.only:
        wanted = [Path(w).stem for w in args.only]
        unknown = [w for w in wanted if w not in all_stems]
        if unknown:
            print(f"ERROR: Unknown stem(s): {unknown}")
            return 1
        selected = [s for s in all_stems if s in wanted]

    spec_map = {s[0]: s for s in ASSET_SPECS}
    dialogue_stems = [s for s in selected if spec_map[s][4] == "dialogue"]
    sfx_stems = [s for s in selected if spec_map[s][4] == "sfx"]

    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Batch-render all requested dialogue lines via local Windows SAPI5
    raw_dialogue: dict[str, np.ndarray] = {}
    female_base = True
    if dialogue_stems:
        voice_name, female_base = detect_sapi_voice()
        print(f"SAPI5 voice: '{voice_name}' (female_base={female_base}) -> synthesizing {len(dialogue_stems)} dialogue lines...")
        ssml_map = build_dialogue_ssml(female_base)
        raw_dialogue = batch_synthesize_sapi({s: ssml_map[s] for s in dialogue_stems}, voice_name)

    # 2. Apply character DSP chains & master each dialogue WAV
    for stem in dialogue_stems:
        _, target_db, is_loop, is_sub, _ = spec_map[stem]
        sig = render_dialogue(stem, raw_dialogue[stem], female_base)
        mastered = master_signal(sig, target_db=target_db, sr=SR, sub_meter=is_sub, circular=is_loop)
        d.write_wav(OUT_DIR / f"{stem}.wav", mastered, sr=SR, peak_db=None)
        print(f"  WROTE {stem}.wav ({len(mastered) / SR:.2f}s)")

    # 3. Synthesize & master each VR / space / Sith SFX WAV
    for stem in sfx_stems:
        _, target_db, is_loop, is_sub, _ = spec_map[stem]
        sig = SFX_BUILDERS[stem]()
        mastered = master_signal(sig, target_db=target_db, sr=SR, sub_meter=is_sub, circular=is_loop)
        d.write_wav(OUT_DIR / f"{stem}.wav", mastered, sr=SR, peak_db=None)
        print(f"  WROTE {stem}.wav ({len(mastered) / SR:.2f}s)")

    # 4. Run full quantitative verification gate
    return verify_and_report(selected)


if __name__ == "__main__":
    raise SystemExit(main())
