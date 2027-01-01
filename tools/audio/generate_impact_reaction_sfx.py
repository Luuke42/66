"""Synthesizes visceral Clone Trooper plastoid armor impact cracks & helmet-vocoder pain/death SFX.

Clean-room physical synthesis for Order 66: Fall of the Temple (v1.25.0):
  - armor_impact_1..3.wav: Punchy low-end kinetic body thud (55-140 Hz) + hollow composite
    plastoid shell crack modes (720-3100 Hz) + crisp tactical webbing/buckle rattle.
  - clone_pain_1..3.wav: Gritty, low-register Episode III / Battlefront II helmet-vocoder
    impact grunts ("Ugh!", "Ghk!", "Agh!") — formant-filtered glottal impulse train through
    a tight Republic Phase II helmet bandpass (380-2600 Hz) + subtle mic-squelch gate.
  - clone_death_1..2.wav: Deeper descending vocoder collapse groan + brief helmet comm static.

Run with Blender 5.3 bundled Python (`numpy` + stdlib):
  "C:\\Program Files\\Blender Foundation\\Blender 5.3\\5.3\\python\\bin\\python.exe" tools/audio/generate_impact_reaction_sfx.py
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
    pad = min(n, int(sr * 0.05))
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


def resonant_bank(x: np.ndarray, freqs_hz: list[float], qs: list[float], gains: list[float], sr: int = SR) -> np.ndarray:
    n = x.size
    n_fft = 1
    while n_fft < n + int(sr * 0.14):
        n_fft <<= 1
    spec = np.fft.rfft(x.astype(np.float64), n=n_fft)
    f = np.fft.rfftfreq(n_fft, 1.0 / sr)
    H = np.zeros_like(f, dtype=np.complex128)
    for f0, q, g in zip(freqs_hz, qs, gains):
        w = f / max(f0, 1.0)
        H += g * (1j * w / q) / (1.0 - w * w + 1j * w / q)
    y = np.fft.irfft(spec * H, n=n_fft)
    return y[:n].astype(np.float32)


def write_mono_wav(path: Path, samples: np.ndarray, peak_db: float = -1.2) -> None:
    y = samples.astype(np.float64)
    # Remove DC offset
    y -= np.mean(y)
    # Gentle fade-in / fade-out (2 ms / 14 ms)
    fi = min(int(SR * 0.002), y.size // 4)
    fo = min(int(SR * 0.014), y.size // 3)
    if fi > 1:
        y[:fi] *= np.linspace(0.0, 1.0, fi)
    if fo > 1:
        y[-fo:] *= np.linspace(1.0, 0.0, fo)
    peak = float(np.max(np.abs(y)))
    target = 10.0 ** (peak_db / 20.0)
    if peak > 1e-9:
        y = y * (target / peak)
    pcm = np.clip(np.round(y * 32767.0), -32768, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


def synth_armor_impact(seed: int, pitch_mul: float = 1.0, crack_bias: float = 1.0) -> np.ndarray:
    """Hollow composite plastoid breastplate crack + visceral sub-bass kinetic thump + gear clack."""
    dur = 0.30
    n = int(SR * dur)
    t = np.arange(n, dtype=np.float32) / SR
    rng = np.random.default_rng(seed)

    # 1. Deep kinetic chest thud (54..145 Hz fast pitch drop)
    f_sub = (148.0 * np.exp(-t * 34.0) + 52.0) * pitch_mul
    ph_sub = 2.0 * math.pi * np.cumsum(f_sub) / SR
    sub_thud = (
        np.sin(ph_sub) * np.exp(-t * 15.5) * 1.45
        + np.sin(ph_sub * 2.02) * np.exp(-t * 28.0) * 0.42
    ) * np.minimum(1.0, t / 0.0012)

    # 2. Hollow plastoid composite shell knock & polymer crack (distinct non-metallic snap!)
    imp = rng.standard_normal(n).astype(np.float32) * np.exp(-t * 88.0)
    imp[:int(SR * 0.006)] *= 2.4
    shell_modes = resonant_bank(
        imp,
        [295.0 * pitch_mul, 540.0 * pitch_mul, 980.0 * pitch_mul, 1680.0 * pitch_mul, 2650.0 * pitch_mul],
        [4.2, 5.0, 6.2, 5.5, 4.0],
        [1.15, 0.95, 1.10 * crack_bias, 0.85 * crack_bias, 0.45 * crack_bias],
    ) * np.exp(-t * 17.0)

    # 3. Secondary armor plate clatter / belt pouch rattle (+18..65 ms)
    rattle_src = np.zeros(n, dtype=np.float32)
    for delay_ms, amp in [(18.0, 0.45), (34.0, 0.32), (55.0, 0.20), (82.0, 0.12)]:
        d = int((delay_ms + float(rng.uniform(-3.0, 3.0))) * SR / 1000.0)
        w = int(0.012 * SR)
        if 0 <= d < n - w:
            burst = rng.standard_normal(w).astype(np.float32) * np.exp(-np.linspace(0.0, 5.5, w))
            rattle_src[d:d + w] += burst * amp
    rattle = resonant_bank(
        rattle_src,
        [620.0 * pitch_mul, 1340.0 * pitch_mul, 2320.0 * pitch_mul],
        [4.5, 5.5, 4.2],
        [0.8, 0.7, 0.4],
    )

    # 4. Crisp initial strike transient slap
    snap = fft_bandpass(rng.standard_normal(n).astype(np.float32), 700.0, 3400.0) * np.exp(-t * 125.0) * 0.95

    mix = sub_thud * 0.92 + shell_modes * 0.88 + rattle * 0.45 + snap * 0.65
    # Warm tape-like compression so it hits heavy without harsh clipping
    mix = np.tanh(mix * 1.45)
    mix = fft_bandpass(mix, 42.0, 4400.0, order=1.6)
    return mix.astype(np.float32)


def _synth_glottal_grunt(
    dur: float,
    f0_start: float,
    f0_end: float,
    formants: list[tuple[float, float, float]],
    seed: int,
    breath_gain: float = 0.28,
    end_click: bool = True,
) -> np.ndarray:
    """Physical source-filter vocal tract + Phase II Clone helmet vocoder bandpass."""
    n = int(SR * dur)
    t = np.arange(n, dtype=np.float32) / SR
    rng = np.random.default_rng(seed)

    # Natural stressed male pitch drop + subtle chest tremor
    env_pitch = np.exp(-t * (4.5 if dur < 0.4 else 2.6))
    f0 = f0_end + (f0_start - f0_end) * env_pitch + np.sin(2.0 * math.pi * 24.0 * t) * 2.5
    phase = np.cumsum(f0 / SR) % 1.0

    # LF-style asymmetrical glottal pulse train (rich low harmonics, natural raspy throat edge)
    glottal = np.where(phase < 0.42, np.maximum(0.0, np.sin(math.pi * phase / 0.42)) ** 1.6, -0.28 * np.exp(-(phase - 0.42) * 10.0))
    # Add strained vocal fry roughness & breathy chest air burst
    breath = fft_bandpass(rng.standard_normal(n).astype(np.float32), 450.0, 2600.0)
    attack = np.minimum(1.0, t / 0.012)
    decay = np.exp(-np.maximum(0.0, t - 0.035) * (8.5 if dur < 0.4 else 4.2))
    amp_env = attack * decay
    if dur < 0.4:
        # Sharp percussive abdominal air expulsion at t=0..35ms
        amp_env *= (1.0 + 0.55 * np.exp(-t * 36.0))
    src = (glottal * (1.0 + 0.14 * rng.standard_normal(n)) + breath * breath_gain) * amp_env

    # Vocal tract formant resonance bank
    f_hz = [item[0] for item in formants]
    f_q = [item[1] for item in formants]
    f_g = [item[2] for item in formants]
    voiced = resonant_bank(src.astype(np.float32), f_hz, f_q, f_g)

    # Clone Phase II Helmet acoustic chamber + comm speaker bandpass (gritty mid-focused radio bark!)
    helmet = fft_bandpass(voiced, 320.0, 2550.0, order=2.2)
    # Subtle helmet speaker harmonic crunch + gentle 1.35 kHz faceplate presence
    helmet = np.tanh(helmet * 2.2)
    helmet += resonant_bank(helmet, [780.0, 1420.0], [3.5, 4.0], [0.35, 0.30])
    # Very subtle dry chest resonance under the helmet so it feels grounded in 3D space
    chest = fft_bandpass(voiced, 110.0, 340.0, order=1.8) * 0.32
    out = helmet * 0.85 + chest

    # Signature subtle Phase II helmet comm-mic squelch click at tail end
    if end_click and n > int(SR * 0.08):
        click_pos = int(n * 0.84)
        cw = int(SR * 0.014)
        if click_pos + cw < n:
            ct = np.arange(cw, dtype=np.float32) / SR
            c_noise = fft_bandpass(rng.standard_normal(cw).astype(np.float32), 1100.0, 3100.0)
            click = (c_noise * 0.45 + np.sin(2.0 * math.pi * 1650.0 * ct) * 0.18) * np.exp(-ct * 190.0)
            out[click_pos:click_pos + cw] += click * 0.22

    return fft_bandpass(out, 95.0, 3300.0, order=1.8).astype(np.float32)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Three plastoid armor crack / heavy impact variants
    armor_specs = [
        ("armor_impact_1.wav", 101, 1.00, 1.05),
        ("armor_impact_2.wav", 202, 0.91, 1.18),
        ("armor_impact_3.wav", 303, 1.08, 0.92),
    ]
    for fname, seed, pm, cb in armor_specs:
        wav = synth_armor_impact(seed, pm, cb)
        write_mono_wav(OUT_DIR / fname, wav, peak_db=-1.0)
        print(f"Wrote {fname} ({wav.size / SR:.3f}s)")

    # 2. Three Clone Trooper Phase II helmet-vocoder pain grunts (short, heavy, masculine)
    pain_specs = [
        # "UGH!" — guttural chest punch
        ("clone_pain_1.wav", 0.27, 134.0, 96.0, [(560.0, 5.2, 1.25), (1120.0, 6.4, 0.90), (2180.0, 7.5, 0.40)], 401, 0.30),
        # "GHK!" — sharp blade slash wind-knocked-out
        ("clone_pain_2.wav", 0.24, 148.0, 104.0, [(640.0, 5.0, 1.18), (1280.0, 6.2, 0.95), (2320.0, 7.2, 0.44)], 402, 0.36),
        # "AGH!" — heavier recoil groan
        ("clone_pain_3.wav", 0.32, 126.0, 88.0, [(680.0, 4.8, 1.30), (1180.0, 6.0, 0.88), (2050.0, 7.0, 0.38)], 403, 0.28),
    ]
    for fname, dur, f0s, f0e, formants, seed, br in pain_specs:
        wav = _synth_glottal_grunt(dur, f0s, f0e, formants, seed, br, end_click=True)
        write_mono_wav(OUT_DIR / fname, wav, peak_db=-2.2)
        print(f"Wrote {fname} ({wav.size / SR:.3f}s)")

    # 3. Two Clone Trooper lethal collapse helmet-vocoder groans
    death_specs = [
        ("clone_death_1.wav", 0.54, 132.0, 76.0, [(620.0, 4.8, 1.30), (1140.0, 6.0, 0.86), (2120.0, 7.2, 0.36)], 501, 0.34),
        ("clone_death_2.wav", 0.60, 122.0, 70.0, [(540.0, 5.0, 1.32), (1050.0, 6.2, 0.82), (1980.0, 7.5, 0.34)], 502, 0.38),
    ]
    for fname, dur, f0s, f0e, formants, seed, br in death_specs:
        wav = _synth_glottal_grunt(dur, f0s, f0e, formants, seed, br, end_click=True)
        write_mono_wav(OUT_DIR / fname, wav, peak_db=-1.8)
        print(f"Wrote {fname} ({wav.size / SR:.3f}s)")


if __name__ == "__main__":
    main()
