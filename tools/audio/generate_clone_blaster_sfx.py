"""Physically modeled Star Wars Republic Clone Trooper DC-15S & DC-17 blaster SFX synthesizer.

Clean-room physical acoustics modeling Ben Burtt's Episode II/III & Battlefront II Clone
Trooper DC-15S / DC-17 blaster sound design:
  1. Stage 1 (0..38 ms): Heavy kinetic rifle/plasma discharge blast — deep chest-rattling sub
     cannon kick (55-150 Hz), gritty explosive broadband plasma crack (250 Hz - 7.5 kHz), and
     hollow metallic DC-15 steel receiver bark (280 / 375 / 470 Hz).
  2. Stage 2 (+24..195 ms): Coherent-impulse dispersive steel guy-wire / helical spring-tank
     physics (H(f) = exp(-j * 2*pi * (t0*f + alpha*sqrt(f)))) with multi-strand tension spread,
     far-end cable reflections, and metallic comb teeth — intermodulated directly with the
     explosive muzzle roar through asymmetric diode/tape overdrive so the laser whip fuses into
     a fierce, gritty, roaring Republic military rifle blast ("KRRAAK-BWEEEOOW!").
  3. Stage 3 (40..360 ms): Dense Coruscant concrete/steel hall slapback + low-mid barrel decay.

Run with Blender 5.3 bundled Python (`numpy` + stdlib):
  "C:\\Program Files\\Blender Foundation\\Blender 5.3\\5.3\\python\\bin\\python.exe" tools/audio/generate_clone_blaster_sfx.py
"""

from __future__ import annotations

import math
import wave
from pathlib import Path
import numpy as np

SR = 44100
OUT_DIR = Path(__import__("os").environ.get("ORDER66_AUDIO_OUT") or Path(r"C:\Users\roese\Documents\Modding\order66\assets\audio"))  # build_audio.py stages generator output via ORDER66_AUDIO_OUT


def fft_bandpass(x: np.ndarray, lo_hz: float, hi_hz: float, sr: int = SR, order: float = 2.0) -> np.ndarray:
    n = x.size
    pad = min(n, int(sr * 0.06))
    buf = np.pad(x.astype(np.float64), (pad, pad))
    spec = np.fft.rfft(buf)
    f = np.fft.rfftfreq(buf.size, 1.0 / sr)
    mask = np.ones_like(f)
    if lo_hz > 0.0:
        mask *= 1.0 / np.sqrt(1.0 + (lo_hz / np.maximum(f, 1e-3)) ** (2.0 * order))
    if hi_hz > 0.0:
        mask *= 1.0 / np.sqrt(1.0 + (f / hi_hz) ** (2.0 * order))
    out = np.fft.irfft(spec * mask, n=buf.size)
    return out[pad:pad + n].astype(np.float32)


def coherent_guy_wire_pulse(
    n: int,
    alpha: float,
    delay_ms: float,
    lo_hz: float = 240.0,
    hi_hz: float = 4900.0,
    tilt_power: float = 0.10,
    phase_offset: float = 0.0,
    comb_hz: float = 0.0,
    comb_depth: float = 0.0,
    sr: int = SR,
) -> np.ndarray:
    """Exact phase-coherent struck guy-wire flexural wave response with optional metallic comb teeth."""
    n_fft = 1
    while n_fft < n + int(sr * 0.42):
        n_fft <<= 1
    f = np.fft.rfftfreq(n_fft, 1.0 / sr)
    t0 = delay_ms / 1000.0
    phi = -2.0 * math.pi * (t0 * f + alpha * np.sqrt(np.maximum(f, 1.0))) + phase_offset
    hp = 1.0 / np.sqrt(1.0 + (lo_hz / np.maximum(f, 1.0)) ** 6.0)
    lp = 1.0 / np.sqrt(1.0 + (f / hi_hz) ** 4.0)
    mag = hp * lp * ((np.maximum(f, 200.0) / 1400.0) ** tilt_power)
    if comb_hz > 10.0 and comb_depth > 0.0:
        # Helical spring / barrel cavity comb ripples give gritty metallic voice instead of pure sterile chirp
        mag *= (1.0 - comb_depth * 0.5) + (comb_depth * 0.5) * np.cos(2.0 * math.pi * f / comb_hz)
    spec = mag * np.exp(1j * phi)
    y = np.fft.irfft(spec, n=n_fft)[:n]
    peak = float(np.max(np.abs(y)))
    if peak > 1e-9:
        y = y / peak
    return y.astype(np.float32)


def resonant_cavity(x: np.ndarray, freqs_hz: list[float], qs: list[float], gains: list[float], sr: int = SR) -> np.ndarray:
    n = x.size
    n_fft = 1
    while n_fft < n + int(sr * 0.16):
        n_fft <<= 1
    spec = np.fft.rfft(x.astype(np.float64), n=n_fft)
    f = np.fft.rfftfreq(n_fft, 1.0 / sr)
    H = np.zeros_like(f, dtype=np.complex128)
    for f0, q, g in zip(freqs_hz, qs, gains):
        w = f / f0
        H += g * (1j * w / q) / (1.0 - w * w + 1j * w / q)
    y = np.fft.irfft(spec * H, n=n_fft)
    return y[:n].astype(np.float32)


def add_chamber_reflections(x: np.ndarray, rng: np.random.Generator, wet: float = 0.36, sr: int = SR) -> np.ndarray:
    """Dense Battlefront II Coruscant concrete/steel hall slapback reflections."""
    out = x.copy()
    taps = [
        (11.0,  0.34), (19.5, -0.28), (29.0,  0.24), (42.0, -0.20),
        (58.0,  0.16), (76.0, -0.13), (98.0,  0.10), (126.0, -0.075),
        (158.0, 0.055), (195.0, -0.04),
    ]
    tail = np.zeros_like(x)
    for ms, g in taps:
        jitter = float(rng.uniform(-1.3, 1.3))
        d = int(round((ms + jitter) * sr / 1000.0))
        if 0 < d < x.size:
            tail[d:] += x[:-d] * g
    tail = fft_bandpass(tail, 95.0, 3200.0, order=1.5)
    return out + tail * wet


def synth_dc15s_shot(seed: int = 15, pitch_mul: float = 1.0, bright_mul: float = 1.0) -> np.ndarray:
    """Synthesize a fierce, heavy, authentic Episode III / Battlefront II Republic DC-15S blast."""
    dur = 0.45
    n = int(SR * dur)
    t = np.arange(n, dtype=np.float32) / SR
    rng = np.random.default_rng(seed)

    # ------------------------------------------------------------------
    # STAGE 1 (0..45 ms): HEAVY MILITARY RIFLE EXPLOSIVE MUZZLE PUNCH
    # Deep sub-bass chest cannon (48..145 Hz) + roaring plasma blast + metallic 281/375 Hz breech bark
    # ------------------------------------------------------------------
    f_kick = (155.0 * np.exp(-t * 36.0) + 48.0) * pitch_mul
    ph_kick = 2.0 * math.pi * np.cumsum(f_kick) / SR
    kick = (
        np.sin(ph_kick) * np.exp(-t * 12.5) * 1.35
        + np.sin(ph_kick * 1.98) * np.exp(-t * 24.0) * 0.55
    ) * np.minimum(1.0, t / 0.0008)

    # Explosive kinetic gunshot blast body (warm taut low-mid plasma bark 110..1150 Hz + tight crisp crack, no papery hiss!)
    blast_raw = rng.standard_normal(n).astype(np.float32)
    blast_low = fft_bandpass(blast_raw, 100.0, 1150.0) * np.exp(-t * 23.0) * np.minimum(1.0, t / 0.0005) * 1.62
    blast_crack = fft_bandpass(rng.standard_normal(n).astype(np.float32), 1450.0, 6200.0 * bright_mul) * np.exp(-t * 84.0) * np.minimum(1.0, t / 0.0003) * 1.12

    # Hollow DC-15 steel receiver bark centered right on the measured 281 / 375 / 469 Hz modes
    imp = rng.standard_normal(n).astype(np.float32) * np.exp(-t * 76.0)
    imp[10:150] += rng.standard_normal(140).astype(np.float32) * 2.8 * np.exp(-np.linspace(0, 3.2, 140))
    receiver_bark = resonant_cavity(
        imp,
        [275.0 * pitch_mul, 368.0 * pitch_mul, 465.0 * pitch_mul, 790.0 * pitch_mul],
        [4.5, 5.2, 4.0, 3.0],
        [1.55, 1.25, 0.90, 0.42],
    ) * np.exp(-t * 11.2)

    # ------------------------------------------------------------------
    # STAGE 2 (+18..185 ms): TIGHT UNIFIED GRITTY DISPERSIVE GUY-WIRE WHIP!
    # Tightly fused with the heavy hollow DC-15 muzzle blast — chunky, gritty, menacing Republic rifle bark!
    # ------------------------------------------------------------------
    a0 = 5.20 / math.sqrt(pitch_mul)
    w1 = coherent_guy_wire_pulse(n, alpha=a0,         delay_ms=-8.5, lo_hz=210.0 * pitch_mul, hi_hz=4250.0 * bright_mul, tilt_power=0.06, phase_offset=0.0, comb_hz=365.0, comb_depth=0.48)
    w2 = coherent_guy_wire_pulse(n, alpha=a0 * 1.052, delay_ms=-6.8, lo_hz=220.0 * pitch_mul, hi_hz=3950.0 * bright_mul, tilt_power=0.03, phase_offset=1.3, comb_hz=490.0, comb_depth=0.44)
    w3 = coherent_guy_wire_pulse(n, alpha=a0 * 1.46,  delay_ms=+3.5, lo_hz=240.0 * pitch_mul, hi_hz=3300.0 * bright_mul, tilt_power=0.00, phase_offset=2.8, comb_hz=305.0, comb_depth=0.38)
    w4 = coherent_guy_wire_pulse(n, alpha=a0 * 1.96,  delay_ms=+15.0, lo_hz=260.0 * pitch_mul, hi_hz=2500.0 * bright_mul, tilt_power=-0.04, phase_offset=4.2)

    # Fast metallic bite right out of muzzle (+2..28 ms) fusing muzzle blast & dispersive wire into ONE unified impact
    w_pre = coherent_guy_wire_pulse(n, alpha=2.30 / math.sqrt(pitch_mul), delay_ms=-11.0, lo_hz=440.0, hi_hz=4600.0 * bright_mul, tilt_power=0.10, phase_offset=0.4)
    w_pre *= np.exp(-t * 38.0) * 0.42

    wire_gate = 1.0 / (1.0 + np.exp(-(t - 0.018) / 0.0040))
    wire_env = wire_gate * np.exp(-np.maximum(0.0, t - 0.036) * 11.2)
    wire_raw = (w1 * 1.00 + w2 * 0.72 - w3 * 0.64 + w4 * 0.36) * wire_env + w_pre

    # Modulate the guy-wire slightly with crunchy bandpass plasma grit (gives ferocious Clone Wars bite!)
    grit_noise = fft_bandpass(rng.standard_normal(n).astype(np.float32), 210.0, 1950.0)
    wire_textured = wire_raw * (1.0 + 0.46 * grit_noise * np.exp(-t * 9.5)) + grit_noise * np.abs(wire_raw) * 0.42
    wire_driven = np.tanh(wire_textured * 2.55) * 0.85

    # Metallic barrel resonator adds deep hollow Clone-rifle body around 295 & 810 Hz
    wire_ring = resonant_cavity(
        wire_driven,
        [295.0 * pitch_mul, 810.0 * pitch_mul, 1620.0 * pitch_mul, 2950.0 * pitch_mul],
        [2.5, 2.1, 1.8, 1.5],
        [0.72, 0.52, 0.44, 0.32],
    )
    wire_layer = wire_driven * 0.70 + wire_ring * 0.60

    # ------------------------------------------------------------------
    # STAGE 3: INTERMODULATED OVERDRIVE & WARM EXPLOSIVE TAIL
    # ------------------------------------------------------------------
    pre_drive = (
        kick * 1.20
        + blast_low * 1.05
        + blast_crack * 0.82
        + receiver_bark * 1.05
        + wire_layer * 1.28
    )

    # Hard-hitting asymmetric analog saturation (heavy rifle punch + snarling plasma midrange!)
    driven = np.tanh((pre_drive + 0.12 * pre_drive * pre_drive) * 2.05)
    # Re-inject clean tight sub-punch & crisp transient around the saturated core
    driven = driven * 0.82 + kick * 0.34 + blast_crack * 0.14
    driven = fft_bandpass(driven, 42.0, 11800.0, order=2.0)

    # Dense Battlefront II hall/concrete slapback tail
    wet = add_chamber_reflections(driven, rng, wet=0.40)

    # Low-end explosive rumble tail decaying smoothly across 120..420 ms
    sub_tail = fft_bandpass(rng.standard_normal(n).astype(np.float32), 45.0, 220.0) * np.exp(-np.maximum(0.0, t - 0.02) * 8.5) * 0.28
    wet += sub_tail

    env = np.minimum(1.0, t / 0.0005) * np.exp(-np.maximum(0.0, t - 0.21) * 10.5)
    fo = int(SR * 0.040)
    env[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)
    out = wet * env
    out -= float(np.mean(out))
    peak = float(np.max(np.abs(out)))
    if peak > 1e-6:
        out = out * (0.93 / peak)
    return out.astype(np.float32)


def synth_dc17_shot(seed: int = 17, pitch_mul: float = 1.0) -> np.ndarray:
    """Synthesize an authentic Clone Wars Captain Rex DC-17 Blaster Pistol shot (~0.32s)."""
    dur = 0.32
    n = int(SR * dur)
    t = np.arange(n, dtype=np.float32) / SR
    rng = np.random.default_rng(seed)

    # Snappy punchy pistol kick (210 Hz -> 72 Hz)
    f_kick = (215.0 * np.exp(-t * 48.0) + 72.0) * pitch_mul
    ph_kick = 2.0 * math.pi * np.cumsum(f_kick) / SR
    kick = np.sin(ph_kick) * np.exp(-t * 22.0) * np.minimum(1.0, t / 0.0007) * 1.05

    # Crisp pistol blast + compact metallic breech snap (390 / 540 / 880 Hz)
    blast_low = fft_bandpass(rng.standard_normal(n).astype(np.float32), 200.0, 1900.0) * np.exp(-t * 32.0) * 1.15
    blast_crack = fft_bandpass(rng.standard_normal(n).astype(np.float32), 1800.0, 9600.0) * np.exp(-t * 88.0) * 1.25
    imp = rng.standard_normal(n).astype(np.float32) * np.exp(-t * 95.0)
    imp[8:100] += rng.standard_normal(92).astype(np.float32) * 2.2
    receiver = resonant_cavity(
        imp,
        [390.0 * pitch_mul, 545.0 * pitch_mul, 860.0 * pitch_mul],
        [4.2, 4.8, 3.5],
        [1.22, 0.96, 0.48],
    ) * np.exp(-t * 15.0)

    # Tight high-velocity dispersive guy-wire with comb grit (5.2 kHz @ +22ms -> 460 Hz @ +105ms)
    a0 = 4.35 / math.sqrt(pitch_mul)
    w1 = coherent_guy_wire_pulse(n, alpha=a0,         delay_ms=-7.5, lo_hz=360.0 * pitch_mul, hi_hz=6000.0, tilt_power=0.18, phase_offset=0.2, comb_hz=480.0, comb_depth=0.40)
    w2 = coherent_guy_wire_pulse(n, alpha=a0 * 1.055, delay_ms=-6.2, lo_hz=380.0 * pitch_mul, hi_hz=5500.0, tilt_power=0.14, phase_offset=1.5, comb_hz=620.0, comb_depth=0.38)
    w3 = coherent_guy_wire_pulse(n, alpha=a0 * 1.50,  delay_ms=+3.0, lo_hz=410.0 * pitch_mul, hi_hz=4400.0, tilt_power=0.06, phase_offset=2.9)
    wire_gate = 1.0 / (1.0 + np.exp(-(t - 0.014) / 0.0032))
    wire_env = wire_gate * np.exp(-np.maximum(0.0, t - 0.028) * 14.8)
    wire_raw = (w1 * 1.00 + w2 * 0.68 - w3 * 0.56) * wire_env
    grit = fft_bandpass(rng.standard_normal(n).astype(np.float32), 340.0, 2800.0)
    wire_driven = np.tanh((wire_raw * (1.0 + 0.40 * grit) + grit * np.abs(wire_raw) * 0.35) * 2.25) * 0.85

    pre_drive = kick * 0.82 + blast_low * 0.84 + blast_crack * 0.86 + receiver * 0.82 + wire_driven * 1.38
    driven = np.tanh((pre_drive + 0.09 * pre_drive * pre_drive) * 1.82) * 0.86 + kick * 0.22 + blast_crack * 0.16
    driven = fft_bandpass(driven, 68.0, 13600.0, order=2.0)
    wet = add_chamber_reflections(driven, rng, wet=0.28)

    env = np.minimum(1.0, t / 0.0004) * np.exp(-np.maximum(0.0, t - 0.14) * 15.0)
    fo = int(SR * 0.028)
    env[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)
    out = wet * env
    out -= float(np.mean(out))
    peak = float(np.max(np.abs(out)))
    if peak > 1e-6:
        out = out * (0.92 / peak)
    return out.astype(np.float32)


def write_wav_mono16(path: Path, samples: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())
    print(f"[BLASTER SFX] {path.name} ({samples.size / SR:.3f}s, peak={np.max(np.abs(samples)):.3f})")


def main() -> None:
    write_wav_mono16(OUT_DIR / "blaster_dc15s.wav",   synth_dc15s_shot(seed=1501, pitch_mul=0.985, bright_mul=1.00))
    write_wav_mono16(OUT_DIR / "blaster_dc15s_2.wav", synth_dc15s_shot(seed=1502, pitch_mul=1.015, bright_mul=1.04))
    write_wav_mono16(OUT_DIR / "blaster_dc15s_3.wav", synth_dc15s_shot(seed=1503, pitch_mul=0.955, bright_mul=0.96))

    write_wav_mono16(OUT_DIR / "blaster_dc17.wav",   synth_dc17_shot(seed=1701, pitch_mul=0.990))
    write_wav_mono16(OUT_DIR / "blaster_dc17_2.wav", synth_dc17_shot(seed=1702, pitch_mul=1.022))

    burst_path = Path(r"C:\Users\roese\.t3\userdata\providers\antigravity\ac0a3dfd6dddb20962cecff6ee5fe65e19d3923be20e52c5ab52ff877f7e4c32\antigravity-acp\brain\69ef078c-25be-4a01-8372-aa5fc1d40f82\scratch\audition_dc15s_burst.wav")
    dc15s = [
        synth_dc15s_shot(1501, 0.985, 1.00),
        synth_dc15s_shot(1502, 1.015, 1.04),
        synth_dc15s_shot(1503, 0.955, 0.96),
    ]
    dc17s = [
        synth_dc17_shot(1701, 0.990),
        synth_dc17_shot(1702, 1.022),
    ]
    buf = np.zeros(int(SR * 3.8), dtype=np.float32)
    for idx, t0 in enumerate([0.05, 0.65, 1.30, 1.44, 1.58, 1.72, 1.86]):
        s = dc15s[idx % 3]
        i0 = int(t0 * SR)
        buf[i0:i0 + s.size] += s * 0.85
    for idx, t0 in enumerate([2.60, 2.77, 2.94]):
        s = dc17s[idx % 2]
        i0 = int(t0 * SR)
        buf[i0:i0 + s.size] += s * 0.85
    write_wav_mono16(burst_path, np.tanh(buf * 1.15) * 0.91)


if __name__ == "__main__":
    main()
