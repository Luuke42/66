"""Order 66: Fall of the Temple (v2.2.0) - shared pure-NumPy DSP core for the audio pipeline.

Used by `generate_v220_audio_overhaul.py` and `normalize_audio_loudness.py`.

Design rules (v2.2.0 Sound & Audio Audit):
  * Every EQ / filter is a causal MINIMUM-PHASE IIR biquad cascade (RBJ cookbook / Butterworth SOS).
    There are NO zero-phase FFT brick-wall masks anywhere in this module, so transients never get
    pre-ringing. For speed the exact IIR impulse response is sampled once (frequency sampling of the
    rational transfer function, >= 3 s long so the aliasing floor is < -200 dB) and applied by FFT
    convolution - numerically identical to `scipy.signal.sosfilt` without needing SciPy.
  * Loops are filtered CIRCULARLY (periodic steady state), so a seamless loop stays sample-seamless.
  * The peak limiter is a clean feed-forward envelope limiter (1.5 ms lookahead, 50 ms release,
    smooth gain curve, zero waveshaping) - it never adds harmonic grit and is a no-op on material
    that is already below the ceiling (=> idempotent mastering).

Only depends on NumPy + stdlib (runs under Blender 5.3's bundled Python).
"""

from __future__ import annotations

import math
import wave
from pathlib import Path

import numpy as np

SR = 44100
SR48 = 48000
TAU = 2.0 * math.pi

# ==============================================================================
# WAV I/O
# ==============================================================================


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    """Returns float64 samples (N,) mono or (N, ch) multichannel and the sample rate."""
    with wave.open(str(path), "rb") as w:
        ch, sw, sr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if sw == 2:
        a = np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768.0
    elif sw == 4:
        a = np.frombuffer(raw, dtype=np.int32).astype(np.float64) / 2147483648.0
    else:
        a = (np.frombuffer(raw, dtype=np.uint8).astype(np.float64) - 128.0) / 128.0
    if ch > 1:
        a = a.reshape(-1, ch)
    return a, sr


def to_mono(x: np.ndarray) -> np.ndarray:
    return x.mean(axis=1) if x.ndim == 2 else x


def write_wav(path: Path, x: np.ndarray, sr: int = SR, peak_db: float | None = -1.5) -> Path:
    """Writes 16-bit PCM (mono (N,) or stereo (N, 2)). Optional linear peak normalisation (gain only)."""
    y = np.asarray(x, dtype=np.float64)
    y = np.nan_to_num(y)
    if peak_db is not None:
        pk = float(np.max(np.abs(y))) + 1e-12
        y = y * (10.0 ** (peak_db / 20.0) / pk)
    ch = 1 if y.ndim == 1 else y.shape[1]
    pcm = np.round(np.clip(y, -1.0, 1.0) * 32767.0).astype("<i2")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".wav.tmp")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    tmp.replace(path)
    return path


# ==============================================================================
# MINIMUM-PHASE BIQUAD DESIGN (RBJ Audio-EQ-Cookbook) - rows are [b0 b1 b2 a0 a1 a2]
# ==============================================================================


def _norm(b0, b1, b2, a0, a1, a2) -> np.ndarray:
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def _w(f: float, sr: int) -> tuple[float, float, float]:
    f = min(max(f, 1.0), 0.49 * sr)
    w0 = TAU * f / sr
    return w0, math.cos(w0), math.sin(w0)


def bq_lowpass(f: float, q: float = 0.7071, sr: int = SR) -> np.ndarray:
    w0, c, s = _w(f, sr)
    al = s / (2 * q)
    return _norm((1 - c) / 2, 1 - c, (1 - c) / 2, 1 + al, -2 * c, 1 - al)


def bq_highpass(f: float, q: float = 0.7071, sr: int = SR) -> np.ndarray:
    w0, c, s = _w(f, sr)
    al = s / (2 * q)
    return _norm((1 + c) / 2, -(1 + c), (1 + c) / 2, 1 + al, -2 * c, 1 - al)


def bq_bandpass(f: float, q: float = 1.0, sr: int = SR) -> np.ndarray:
    """Constant 0 dB peak-gain band-pass (resonator)."""
    w0, c, s = _w(f, sr)
    al = s / (2 * q)
    return _norm(al, 0.0, -al, 1 + al, -2 * c, 1 - al)


def bq_peak(f: float, gain_db: float, q: float = 1.0, sr: int = SR) -> np.ndarray:
    w0, c, s = _w(f, sr)
    A = 10 ** (gain_db / 40)
    al = s / (2 * q)
    return _norm(1 + al * A, -2 * c, 1 - al * A, 1 + al / A, -2 * c, 1 - al / A)


def bq_lowshelf(f: float, gain_db: float, slope: float = 0.8, sr: int = SR) -> np.ndarray:
    w0, c, s = _w(f, sr)
    A = 10 ** (gain_db / 40)
    al = s / 2 * math.sqrt((A + 1 / A) * (1 / slope - 1) + 2)
    sa = 2 * math.sqrt(A) * al
    return _norm(A * ((A + 1) - (A - 1) * c + sa), 2 * A * ((A - 1) - (A + 1) * c), A * ((A + 1) - (A - 1) * c - sa),
                 (A + 1) + (A - 1) * c + sa, -2 * ((A - 1) + (A + 1) * c), (A + 1) + (A - 1) * c - sa)


def bq_highshelf(f: float, gain_db: float, slope: float = 0.8, sr: int = SR) -> np.ndarray:
    w0, c, s = _w(f, sr)
    A = 10 ** (gain_db / 40)
    al = s / 2 * math.sqrt((A + 1 / A) * (1 / slope - 1) + 2)
    sa = 2 * math.sqrt(A) * al
    return _norm(A * ((A + 1) + (A - 1) * c + sa), -2 * A * ((A - 1) + (A + 1) * c), A * ((A + 1) + (A - 1) * c - sa),
                 (A + 1) - (A - 1) * c + sa, 2 * ((A - 1) - (A + 1) * c), (A + 1) - (A - 1) * c - sa)


def _butter_qs(order: int) -> list[float]:
    return [1.0 / (2.0 * math.sin((2 * k + 1) * math.pi / (2 * order))) for k in range(order // 2)]


def butter_lp(f: float, order: int = 4, sr: int = SR) -> np.ndarray:
    """Butterworth low-pass, `order` even (order 4 = 24 dB/oct)."""
    return np.vstack([bq_lowpass(f, q, sr) for q in _butter_qs(order)])


def butter_hp(f: float, order: int = 4, sr: int = SR) -> np.ndarray:
    return np.vstack([bq_highpass(f, q, sr) for q in _butter_qs(order)])


def butter_bp(lo: float, hi: float, order: int = 4, sr: int = SR) -> np.ndarray:
    return np.vstack([butter_hp(lo, order, sr), butter_lp(hi, order, sr)])


def sos_cat(*parts: np.ndarray) -> np.ndarray:
    return np.vstack([p for p in parts if p is not None and len(p)])


def sos_response(sos: np.ndarray, freqs: np.ndarray, sr: int = SR) -> np.ndarray:
    """Complex frequency response of an SOS cascade at `freqs` (Hz)."""
    z1 = np.exp(-1j * TAU * np.asarray(freqs, dtype=np.float64) / sr)
    z2 = z1 * z1
    h = np.ones_like(z1)
    for b0, b1, b2, a0, a1, a2 in sos:
        h = h * (b0 + b1 * z1 + b2 * z2) / (a0 + a1 * z1 + a2 * z2)
    return h


_IR_CACHE: dict[tuple, np.ndarray] = {}


def sos_impulse(sos: np.ndarray, sr: int = SR, max_len_s: float = 3.0) -> np.ndarray:
    """Exact causal impulse response of the IIR cascade, truncated at -180 dB of its energy."""
    key = (sos.tobytes(), sr)
    h = _IR_CACHE.get(key)
    if h is not None:
        return h
    n = 1 << int(math.ceil(math.log2(max_len_s * sr)))
    f = np.fft.rfftfreq(n, 1.0 / sr)
    h = np.fft.irfft(sos_response(sos, f, sr), n=n)
    e = np.cumsum((h * h)[::-1])[::-1]
    tot = e[0] + 1e-300
    keep = int(np.searchsorted(-e, -tot * 1e-18))  # first index where remaining energy < -180 dB
    h = h[: max(keep + 1, 8)].copy()
    _IR_CACHE[key] = h
    return h


def _fftconv(x: np.ndarray, h: np.ndarray, n_out: int) -> np.ndarray:
    n = len(x) + len(h) - 1
    nfft = 1 << int(math.ceil(math.log2(max(n, 2))))
    return np.fft.irfft(np.fft.rfft(x, nfft) * np.fft.rfft(h, nfft), nfft)[:n_out]


def sosfilt(sos: np.ndarray, x: np.ndarray, sr: int = SR, circular: bool = False, keep_tail: bool = False) -> np.ndarray:
    """Causal minimum-phase IIR filtering (works on (N,) or (N, ch)).

    circular=True -> periodic steady-state response (for seamless loops: seam stays seamless).
    keep_tail=True -> returns len(x)+len(ir)-1 samples (natural ring-out for one-shots).
    """
    x = np.asarray(x, dtype=np.float64)
    if x.ndim == 2:
        return np.stack([sosfilt(sos, x[:, c], sr, circular, keep_tail) for c in range(x.shape[1])], axis=1)
    h = sos_impulse(sos, sr)
    n = len(x)
    if circular:
        L = len(h)
        hw = np.zeros(n)
        # fold the IR modulo the loop length (exact periodic convolution)
        for k in range(0, L, n):
            seg = h[k:k + n]
            hw[: len(seg)] += seg
        return np.fft.irfft(np.fft.rfft(x) * np.fft.rfft(hw), n)
    return _fftconv(x, h, n + len(h) - 1 if keep_tail else n)


def eq(x: np.ndarray, *sections: np.ndarray, sr: int = SR, circular: bool = False) -> np.ndarray:
    return sosfilt(sos_cat(*sections), x, sr, circular=circular)


# ==============================================================================
# MINIMUM-PHASE HIGH-PASS USED ON ALL FORCE STEMS
# ==============================================================================


def force_hpf(x: np.ndarray, sr: int = SR, circular: bool = False) -> np.ndarray:
    """4th-order (24 dB/oct) Butterworth 28 Hz minimum-phase high-pass (biquad cascade)."""
    return sosfilt(butter_hp(28.0, 4, sr), x, sr, circular=circular)


# ==============================================================================
# CLEAN ENVELOPE LOOKAHEAD LIMITER (no waveshaping, idempotent below ceiling)
# ==============================================================================


def _sliding_min(a: np.ndarray, w: int) -> np.ndarray:
    """out[n] = min(a[n .. n+w-1]) (forward window), edge-padded with 1.0."""
    if w <= 1:
        return a.copy()
    pad = np.concatenate([a, np.ones(w - 1)])
    return np.lib.stride_tricks.sliding_window_view(pad, w).min(axis=1)


def lookahead_limit(x: np.ndarray, ceiling_db: float = -1.2, sr: int = SR, lookahead_ms: float = 1.5,
                    release_ms: float = 50.0, circular: bool = False) -> np.ndarray:
    """Feed-forward brick-wall envelope limiter.

    gain(n) = moving-average(attack = lookahead) of release-held forward-min of the required gain.
    Guarantees |y| <= ceiling for every sample while the gain curve stays smooth (no clipping, no tanh
    grit). When nothing exceeds the ceiling it returns the input unchanged (strictly idempotent).
    """
    x = np.asarray(x, dtype=np.float64)
    ceil = 10.0 ** (ceiling_db / 20.0)
    a = np.abs(x).max(axis=1) if x.ndim == 2 else np.abs(x)
    if float(a.max(initial=0.0)) <= ceil:
        return x
    n = len(a)
    L = max(1, int(round(lookahead_ms * 1e-3 * sr)))
    pad = min(n, L + int(release_ms * 1e-3 * sr * 4)) if circular else 0
    if circular:
        a = np.concatenate([a[-pad:], a, a[:pad]])
    req = np.minimum(1.0, ceil / np.maximum(a, 1e-12))
    m = _sliding_min(req, L + 1)
    # release: linear-in-dB recovery with an e-fold (8.69 dB) per `release_ms`
    rate = (20.0 * math.log10(math.e)) / (release_ms * 1e-3 * sr)
    gdb = 20.0 * np.log10(np.maximum(m, 1e-9))
    k = np.arange(len(gdb), dtype=np.float64)
    held = np.minimum.accumulate(gdb - rate * k) + rate * k
    held = np.minimum(held, 0.0)
    g = 10.0 ** (held / 20.0)
    # attack smoothing: backward moving average over L+1 samples (never exceeds required gain,
    # including transients within the first L samples of a non-circular one-shot).
    c = np.concatenate([np.full(L, g[0]), g])
    cs = np.cumsum(c)
    sm = (cs[L:] - np.concatenate([[0.0], cs[:-L - 1]])) / (L + 1)
    sm = np.minimum(sm, 1.0)
    if circular:
        sm = sm[pad:pad + n]
    y = x * (sm[:, None] if x.ndim == 2 else sm)
    # float safety net for rounding at the exact ceiling
    over = float(np.max(np.abs(y)))
    if over > ceil:
        y = y * (ceil / over)
    return y


# ==============================================================================
# NOISE / OSCILLATOR / ENVELOPE PRIMITIVES
# ==============================================================================


def white(n: int, rng: np.random.Generator) -> np.ndarray:
    return rng.standard_normal(n)


def pink(n: int, rng: np.random.Generator) -> np.ndarray:
    X = np.fft.rfft(rng.standard_normal(n))
    f = np.arange(len(X), dtype=np.float64)
    f[0] = 1.0
    y = np.fft.irfft(X / np.sqrt(f), n)
    return y / (np.std(y) + 1e-12)


def brown(n: int, rng: np.random.Generator, sr: int = SR) -> np.ndarray:
    """Brown (1/f^2) noise, DC-free (periodic -> loop-safe)."""
    X = np.fft.rfft(rng.standard_normal(n))
    f = np.fft.rfftfreq(n, 1.0 / sr)
    f = np.maximum(f, 8.0)
    X = X / f
    X[0] = 0.0
    y = np.fft.irfft(X, n)
    return y / (np.std(y) + 1e-12)


def band_noise(n: int, lo: float, hi: float, rng: np.random.Generator, sr: int = SR, order: int = 4,
               color: str = "white", circular: bool = False) -> np.ndarray:
    src = {"white": white, "pink": pink}.get(color)
    base = brown(n, rng, sr) if color == "brown" else src(n, rng)
    y = sosfilt(butter_bp(lo, hi, order, sr), base, sr, circular=circular)
    return y / (np.std(y) + 1e-12)


def time_axis(dur: float, sr: int = SR) -> np.ndarray:
    return np.arange(int(round(dur * sr)), dtype=np.float64) / sr


def phase_from_freq(f: np.ndarray, sr: int = SR, phase0: float = 0.0) -> np.ndarray:
    return phase0 + TAU * np.cumsum(f) / sr


def adsr_exp(t: np.ndarray, t0: float, attack: float, decay_tau: float) -> np.ndarray:
    tt = t - t0
    env = np.where(tt < 0, 0.0, np.where(tt < attack, (np.maximum(tt, 0) / max(attack, 1e-6)) ** 1.5,
                                         np.exp(-(tt - attack) / max(decay_tau, 1e-6))))
    return env


def fade(x: np.ndarray, fin_ms: float = 1.0, fout_ms: float = 8.0, sr: int = SR) -> np.ndarray:
    y = np.array(x, dtype=np.float64, copy=True)
    a = int(fin_ms * 1e-3 * sr)
    b = int(fout_ms * 1e-3 * sr)
    if a > 1:
        r = np.sin(np.linspace(0, math.pi / 2, a)) ** 2
        y[:a] *= r if y.ndim == 1 else r[:, None]
    if b > 1:
        r = np.cos(np.linspace(0, math.pi / 2, b)) ** 2
        y[-b:] *= r if y.ndim == 1 else r[:, None]
    return y


def trim_tail(x: np.ndarray, thresh_db: float = -70.0, sr: int = SR, min_s: float = 0.05) -> np.ndarray:
    a = np.abs(to_mono(x))
    pk = a.max() + 1e-12
    idx = np.nonzero(a > pk * 10 ** (thresh_db / 20))[0]
    end = max(int(min_s * sr), (idx[-1] + 1) if len(idx) else len(a))
    return fade(x[:end], 0.0, 6.0, sr)


def modal(n: int, t0: float, modes: list[tuple[float, float, float]], exc: np.ndarray | None = None,
          sr: int = SR) -> np.ndarray:
    """Sum of damped resonant modes (freq, amp, decay_tau_s) struck at t0 (excitation = `exc` noise burst
    filtered by each mode's resonator when given -> inharmonic, noise-excited, non-sine character)."""
    out = np.zeros(n)
    i0 = int(t0 * sr)
    if i0 >= n:
        return out
    tt = np.arange(n - i0) / sr
    for f, amp, tau in modes:
        if exc is not None:
            q = max(0.5, math.pi * f * tau)  # Q implied by decay
            q = min(q, 3.0)                  # Q <= 3 : dull, mechanical, zero ringing tone
            r = sosfilt(bq_bandpass(f, q, sr), exc, sr)[: n - i0]
            out[i0:] += amp * r * np.exp(-tt / tau)
        else:
            out[i0:] += amp * np.sin(TAU * f * tt) * np.exp(-tt / tau)
    return out


def tv_bandpass(x: np.ndarray, fc: np.ndarray, q: float = 1.2, sr: int = SR) -> np.ndarray:
    """Time-varying (swept) band-pass: topology-preserving-transform state-variable filter, per-sample
    coefficients (causal, minimum-phase, zipper-free). Unity peak gain."""
    x = np.asarray(x, dtype=np.float64)
    fc = np.broadcast_to(np.asarray(fc, dtype=np.float64), x.shape)
    g = np.tan(np.pi * np.clip(fc, 10.0, 0.45 * sr) / sr)
    k = 1.0 / q
    a1 = 1.0 / (1.0 + g * (g + k))
    out = np.empty_like(x)
    ic1 = ic2 = 0.0
    xs = x.tolist()
    gs = g.tolist()
    a1s = a1.tolist()
    for i in range(len(xs)):
        gi = gs[i]
        v1 = a1s[i] * (ic1 + gi * (xs[i] - ic2))
        v2 = ic2 + gi * v1
        ic1 = 2.0 * v1 - ic1
        ic2 = 2.0 * v2 - ic2
        out[i] = v1
    return out * k


def soft_sat(x: np.ndarray, drive: float = 1.5) -> np.ndarray:
    """Gentle warm tape-like saturation used *inside* synthesis (never in mastering)."""
    return np.tanh(x * drive) / math.tanh(drive)


def normalize_peak(x: np.ndarray, peak: float = 0.9) -> np.ndarray:
    pk = float(np.max(np.abs(x))) + 1e-12
    return x * (peak / pk)


def rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(x)))) + 1e-12


# ==============================================================================
# LOOP HELPERS
# ==============================================================================


def make_loop(x: np.ndarray, loop_len: int, xfade: int) -> np.ndarray:
    """Equal-power crossfade of the region past `loop_len` back into the start (x must be >= loop_len+xfade)."""
    y = np.array(x[:loop_len], dtype=np.float64, copy=True)
    tail = x[loop_len:loop_len + xfade]
    r = np.linspace(0.0, 1.0, xfade)
    fi = np.sin(r * math.pi / 2)
    fo = np.cos(r * math.pi / 2)
    if y.ndim == 2:
        fi, fo = fi[:, None], fo[:, None]
    y[:xfade] = y[:xfade] * fi + tail * fo
    return y


def best_loop_rotation(x: np.ndarray) -> np.ndarray:
    """Rotate a periodic loop so the wrap point sits on the smoothest (smallest step, near-zero) sample."""
    m = to_mono(x)
    nxt = np.roll(m, -1)
    step = np.abs(nxt - m) + 0.5 * np.abs(m) + 0.5 * np.abs(nxt)
    k = int(np.argmin(step)) + 1
    return np.roll(x, -k, axis=0)


def seam_jump(x: np.ndarray) -> float:
    a = np.atleast_2d(x.T).T if x.ndim == 2 else x[:, None]
    return float(np.max(np.abs(a[0] - a[-1])))


# ==============================================================================
# ANALYSIS (shared by generator reports and `normalize_audio_loudness.py --check`)
# ==============================================================================


def spectrum(x: np.ndarray, sr: int) -> tuple[np.ndarray, np.ndarray]:
    m = to_mono(x)
    m = m - m.mean()
    P = np.abs(np.fft.rfft(m)) ** 2
    f = np.fft.rfftfreq(len(m), 1.0 / sr)
    return f, P


def band_fraction(f: np.ndarray, P: np.ndarray, lo: float, hi: float, floor_hz: float = 20.0) -> float:
    tot = P[f >= floor_hz].sum() + 1e-30
    return float(P[(f >= lo) & (f < hi)].sum() / tot)


def centroid(f: np.ndarray, P: np.ndarray, floor_hz: float = 20.0) -> float:
    s = f >= floor_hz
    return float((f[s] * P[s]).sum() / (P[s].sum() + 1e-30))


def flatness(x: np.ndarray, sr: int, lo: float = 100.0, hi: float = 8000.0) -> float:
    f, P = spectrum(x, sr)
    s = (f >= lo) & (f <= hi) & (P > 0)
    p = P[s] + 1e-30
    return float(np.exp(np.mean(np.log(p))) / np.mean(p))


def vr_speaker_proxy_loss_db(x: np.ndarray, sr: int) -> float:
    """Energy lost through a Quest 3/3S speaker proxy (2nd-order 12 dB/oct 180 Hz HPF)."""
    m = to_mono(x)
    y = sosfilt(butter_hp(180.0, 2, sr), m, sr)
    return 10.0 * math.log10((np.sum(m * m) + 1e-30) / (np.sum(y * y) + 1e-30))


def sub28_fraction(x: np.ndarray, sr: int) -> float:
    """Fraction of total spectral energy below 28 Hz (excluding DC)."""
    f, P = spectrum(x, sr)
    tot = P[f > 0.0].sum() + 1e-30
    return float(P[(f > 0.0) & (f < 28.0)].sum() / tot)


def max_xcorr(a: np.ndarray, b: np.ndarray) -> float:
    """Peak |normalised cross-correlation| over all lags."""
    a = to_mono(a) - to_mono(a).mean()
    b = to_mono(b) - to_mono(b).mean()
    n = len(a) + len(b) - 1
    nfft = 1 << int(math.ceil(math.log2(n)))
    c = np.fft.irfft(np.fft.rfft(a, nfft) * np.conj(np.fft.rfft(b, nfft)), nfft)
    return float(np.max(np.abs(c)) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-30))


def metrics(x: np.ndarray, sr: int) -> dict[str, float]:
    f, P = spectrum(x, sr)
    return {
        "centroid": centroid(f, P),
        "lt40": band_fraction(f, P, 0, 40),
        "b80_300": band_fraction(f, P, 80, 300),
        "b160_600": band_fraction(f, P, 160, 600),
        "b150_600": band_fraction(f, P, 150, 600),
        "b2_6k": band_fraction(f, P, 2000, 6000),
        "gt1k": band_fraction(f, P, 1000, sr),
        "gt4k": band_fraction(f, P, 4000, sr),
        "gt5k": band_fraction(f, P, 5000, sr),
        "gt10k": band_fraction(f, P, 10000, sr),
        "flat": flatness(x, sr),
    }
