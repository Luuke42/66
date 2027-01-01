"""Synthesizes v1.26.0 AAA Audio Pack for Order 66: Fall of the Temple.

Clean-room physical & musical synthesis using Blender 5.3 bundled Python (`numpy` + `wave`):
  1. Adaptive 3-Layer Orchestral Battle Score (108 BPM, D Minor, 8-bar seamless 17.778s loops,
     22.05 kHz mono to keep ZIP/APK footprint compact while remaining rich and cinematic):
       - score_layer_stealth.wav : Brooding low-cello D1/A1 pedal, soft dark temple pad & distant timpani
       - score_layer_combat.wav  : Driving staccato low-string/brass 8th-note ostinato & 501st snare march
       - score_layer_climax.wav  : Tragic soaring D-minor brass/string melody, octave horns & war drums
  2. Surface-Aware Footsteps (44.1 kHz mono):
       - footstep_metal_1.wav, footstep_metal_2.wav   (Hangar deck steel grate clang + boot heel)
       - footstep_carpet_1.wav, footstep_carpet_2.wav (Grand Hall crimson runner muffled soft thud)
  3. Combat & Destruction SFX (44.1 kHz mono):
       - prop_shatter_1.wav, prop_shatter_2.wav       (Crate/stone/glass destruction crunch + debris scatter)
       - saber_throw_loop.wav                         (Seamless spinning lightsaber Doppler whirl loop)
       - force_slam_boom.wav                          (Sub-bass Force-Jump Slam & Force Repulse shockwave)
  4. Expanded 501st Helmet-Vocoder Tactical Radio Callouts (44.1 kHz mono):
       - clone_comm_flank.wav, clone_comm_down.wav, clone_comm_breach.wav, clone_comm_retreat.wav

Run:
  "C:\\Program Files\\Blender Foundation\\Blender 5.3\\5.3\\python\\bin\\python.exe" tools/audio/generate_aaa_audio_pack.py
"""

from __future__ import annotations

import math
import wave
from pathlib import Path
import numpy as np

SR = 44100
SR_MUSIC = 22050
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


def write_mono_wav(path: Path, samples: np.ndarray, sr: int = SR, peak_db: float = -1.5, seamless: bool = False) -> None:
    y = samples.astype(np.float64)
    y -= np.mean(y)
    if seamless:
        # Crossfade wrap tail into head for click-free loop boundaries
        xf = min(int(sr * 0.035), y.size // 12)
        if xf > 4:
            ramp = np.linspace(0.0, 1.0, xf)
            y[:xf] = y[:xf] * ramp + y[-xf:] * (1.0 - ramp)
            y = y[:-xf]
    else:
        fi = min(int(sr * 0.002), y.size // 4)
        fo = min(int(sr * 0.015), y.size // 3)
        if fi > 1:
            y[:fi] *= np.linspace(0.0, 1.0, fi)
        if fo > 1:
            y[-fo:] *= np.linspace(1.0, 0.0, fo)
    peak = float(np.max(np.abs(y)))
    target = 10.0 ** (peak_db / 20.0)
    if peak > 1e-9:
        y *= target / peak
    pcm = np.clip(np.round(y * 32767.0), -32768, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def _midi_hz(midi: float) -> float:
    return 440.0 * (2.0 ** ((midi - 69.0) / 12.0))


def _saw_rich(phase: np.ndarray, harmonics: int = 7) -> np.ndarray:
    out = np.zeros_like(phase, dtype=np.float64)
    for k in range(1, harmonics + 1):
        out += np.sin(2.0 * math.pi * k * phase) / (k ** 1.15)
    return out


def synth_adaptive_music_layers() -> None:
    """Three perfectly phase-aligned 108 BPM D-minor orchestral stems (8 bars = 17.778s)."""
    bpm = 108.0
    beat_s = 60.0 / bpm
    bars = 8
    beats_total = bars * 4  # 32 beats
    dur = beats_total * beat_s
    sr = SR_MUSIC
    xf = int(sr * 0.035)
    n = int(round(dur * sr)) + xf
    t = np.arange(n, dtype=np.float64) / sr
    rng = np.random.default_rng(6601)

    # Chord roots per 2-bar phrase in D minor: Dm -> Bb -> Gm -> A7sus4/A
    chord_roots_midi = [38, 38, 34, 34, 31, 31, 33, 33]  # D2, Bb1, G1, A1
    chord_fifths_midi = [45, 45, 41, 41, 38, 38, 40, 40]
    chord_thirds_midi = [41, 41, 38, 38, 34, 34, 37, 37]

    bar_idx = np.clip((t / (4.0 * beat_s)).astype(np.int32) % bars, 0, bars - 1)
    root_f = np.array([_midi_hz(chord_roots_midi[i]) for i in bar_idx])
    fifth_f = np.array([_midi_hz(chord_fifths_midi[i]) for i in bar_idx])
    third_f = np.array([_midi_hz(chord_thirds_midi[i]) for i in bar_idx])

    # Smooth portamento across bar changes so strings/choir never click
    def smooth_pitch(arr: np.ndarray) -> np.ndarray:
        win = int(sr * 0.06)
        k = np.ones(win) / win
        return np.convolve(np.pad(arr, (win // 2, win - 1 - win // 2), mode="edge"), k, mode="valid")

    rf = smooth_pitch(root_f)
    ff = smooth_pitch(fifth_f)
    tf = smooth_pitch(third_f)

    # --- LAYER 1: STEALTH / QUIET HUNT (brooding low cello pedal, dark choir swell, distant timpani) ---
    ph_r = np.cumsum(rf / sr)
    ph_r2 = np.cumsum((rf * 1.003) / sr)
    ph_f = np.cumsum(ff / sr)
    ph_t = np.cumsum((tf * 2.0) / sr)
    cello_pedal = (_saw_rich(ph_r, 5) * 0.55 + _saw_rich(ph_r2, 4) * 0.45) * (0.78 + 0.22 * np.sin(2.0 * math.pi * t / (4.0 * beat_s)))
    dark_pad = (_saw_rich(ph_f, 3) * 0.5 + np.sin(2.0 * math.pi * ph_t) * 0.35) * (0.55 + 0.45 * np.sin(2.0 * math.pi * t / (8.0 * beat_s) - 0.8))
    timpani = np.zeros(n, dtype=np.float64)
    for b in range(0, beats_total, 4):
        idx = int(b * beat_s * sr)
        w = int(sr * 0.85)
        if idx + w < n:
            lt = np.arange(w) / sr
            f_timp = _midi_hz(chord_roots_midi[(b // 4) % bars]) * (1.0 + 0.08 * np.exp(-lt * 22.0))
            timpani[idx:idx + w] += np.sin(2.0 * math.pi * np.cumsum(f_timp / sr)) * np.exp(-lt * 4.2) * np.minimum(1.0, lt / 0.008) * 0.65
    stealth = fft_bandpass((cello_pedal * 0.55 + dark_pad * 0.30 + timpani * 0.60).astype(np.float32), 38.0, 1250.0, sr=sr, order=1.8)
    write_mono_wav(OUT_DIR / "score_layer_stealth.wav", stealth, sr=sr, peak_db=-4.0, seamless=True)

    # --- LAYER 2: SKIRMISH / COMBAT (driving 8th-note low-string ostinato + 501st military snare cadence) ---
    combat = np.zeros(n, dtype=np.float64)
    ostinato_pattern = [0, 0, 7, 0, 3, 0, 7, 5]  # Semitone intervals above chord root
    step_s = beat_s * 0.5
    total_steps = int(round(dur / step_s))
    for st in range(total_steps):
        idx = int(st * step_s * sr)
        w = int(step_s * 0.92 * sr)
        if idx + w >= n:
            break
        lt = np.arange(w) / sr
        bar_i = (st // 8) % bars
        semi = ostinato_pattern[st % 8]
        f_note = _midi_hz(chord_roots_midi[bar_i] + semi)
        accent = 1.25 if (st % 4 == 0) else (0.95 if (st % 2 == 0) else 0.72)
        env = np.minimum(1.0, lt / 0.008) * np.exp(-lt * 8.5)
        note = (_saw_rich(f_note * lt, 6) + 0.5 * _saw_rich(f_note * 2.004 * lt, 4)) * env * accent
        combat[idx:idx + w] += note * 0.42
        # Crisp military marching snare & low tom on 501st march pattern
        if st % 4 == 2 or st % 8 == 7:
            sw = int(sr * 0.14)
            if idx + sw < n:
                slt = np.arange(sw) / sr
                sn = fft_bandpass(rng.standard_normal(sw).astype(np.float32), 950.0, 4600.0, sr=sr) * np.exp(-slt * 26.0)
                body = np.sin(2.0 * math.pi * 195.0 * slt) * np.exp(-slt * 32.0) * 0.45
                combat[idx:idx + sw] += (sn * 0.36 + body * 0.25)
        if st % 4 == 0:
            kw = int(sr * 0.22)
            if idx + kw < n:
                klt = np.arange(kw) / sr
                fk = 98.0 * np.exp(-klt * 20.0) + 48.0
                combat[idx:idx + kw] += np.sin(2.0 * math.pi * np.cumsum(fk / sr)) * np.exp(-klt * 10.5) * 0.55
    combat_f = fft_bandpass(np.tanh(combat * 1.15).astype(np.float32), 45.0, 4200.0, sr=sr, order=1.8)
    write_mono_wav(OUT_DIR / "score_layer_combat.wav", combat_f, sr=sr, peak_db=-3.0, seamless=True)

    # --- LAYER 3: CLIMAX / HECTIC ASSAULT & LAST STAND (soaring tragic D-minor brass melody + war drums) ---
    climax = np.zeros(n, dtype=np.float64)
    # Iconic tragic descending minor horn theme across 8 bars (midi, start_beat, dur_beats)
    melody = [
        (62, 0.0, 3.0), (65, 3.0, 1.0), (64, 4.0, 2.0), (62, 6.0, 2.0),
        (65, 8.0, 3.0), (69, 11.0, 1.0), (67, 12.0, 2.0), (65, 14.0, 2.0),
        (67, 16.0, 3.0), (70, 19.0, 1.0), (69, 20.0, 2.0), (67, 22.0, 2.0),
        (69, 24.0, 2.0), (67, 26.0, 1.5), (65, 27.5, 1.5), (64, 29.0, 3.0),
    ]
    for midi_n, sb, db in melody:
        idx = int(sb * beat_s * sr)
        w = int(db * beat_s * sr)
        if idx + w >= n:
            w = n - idx - 1
        if w <= 16:
            continue
        lt = np.arange(w) / sr
        f0 = _midi_hz(midi_n)
        vib = 1.0 + 0.0045 * np.sin(2.0 * math.pi * 5.2 * lt) * np.minimum(1.0, lt / 0.25)
        ph1 = np.cumsum((f0 * vib) / sr)
        ph_lo = np.cumsum((f0 * 0.5 * vib) / sr)
        env = np.minimum(1.0, lt / 0.085) * np.minimum(1.0, (lt[-1] - lt + 0.001) / 0.14)
        brass = (_saw_rich(ph1, 8) * 0.65 + _saw_rich(ph_lo, 6) * 0.55) * env
        climax[idx:idx + w] += brass * 0.42
    # Heavy epic war drum impacts on beats 1 & 3
    for b in range(0, beats_total, 2):
        idx = int(b * beat_s * sr)
        w = int(sr * 0.42)
        if idx + w < n:
            lt = np.arange(w) / sr
            fd = 115.0 * np.exp(-lt * 18.0) + 42.0
            drum = np.sin(2.0 * math.pi * np.cumsum(fd / sr)) * np.exp(-lt * 6.5)
            climax[idx:idx + w] += drum * (0.70 if b % 4 == 0 else 0.48)
    climax_f = fft_bandpass(np.tanh(climax * 1.2).astype(np.float32), 42.0, 3800.0, sr=sr, order=1.6)
    write_mono_wav(OUT_DIR / "score_layer_climax.wav", climax_f, sr=sr, peak_db=-2.8, seamless=True)
    print("Wrote 3 adaptive orchestral score stems (108 BPM D minor, 17.78s seamless loops)")


def synth_surface_footsteps() -> None:
    """Hangar metal-grate & Grand Hall carpet runner surface-aware footsteps."""
    for i, seed in enumerate([701, 702], start=1):
        rng = np.random.default_rng(seed)
        dur = 0.22
        n = int(SR * dur)
        t = np.arange(n, dtype=np.float32) / SR
        pm = 1.0 + (i - 1) * 0.07
        # Hangar steel deck grating: tight low boot weight + damped metallic grate ring
        thud = np.sin(2.0 * math.pi * np.cumsum((120.0 * np.exp(-t * 36.0) + 58.0) / SR)) * np.exp(-t * 22.0) * 0.85
        imp = rng.standard_normal(n).astype(np.float32) * np.exp(-t * 95.0)
        grate = resonant_bank(imp, [385.0 * pm, 790.0 * pm, 1460.0 * pm, 2380.0 * pm], [8.0, 9.5, 8.5, 6.0], [0.95, 0.85, 0.55, 0.28]) * np.exp(-t * 16.0)
        wav = fft_bandpass(np.tanh((thud + grate * 0.72) * 1.25), 55.0, 3400.0)
        write_mono_wav(OUT_DIR / f"footstep_metal_{i}.wav", wav, peak_db=-3.5)

    for i, seed in enumerate([711, 712], start=1):
        rng = np.random.default_rng(seed)
        dur = 0.18
        n = int(SR * dur)
        t = np.arange(n, dtype=np.float32) / SR
        # Crimson runner carpet: warm muffled bass sole thump + soft cloth brush
        thud = np.sin(2.0 * math.pi * np.cumsum((95.0 * np.exp(-t * 40.0) + 46.0) / SR)) * np.exp(-t * 28.0) * 0.90
        brush = fft_bandpass(rng.standard_normal(n).astype(np.float32), 180.0, 950.0) * np.exp(-t * 44.0) * 0.45
        wav = fft_bandpass(thud + brush, 40.0, 1100.0)
        write_mono_wav(OUT_DIR / f"footstep_carpet_{i}.wav", wav, peak_db=-5.0)
    print("Wrote surface-aware footstep_metal_1..2 & footstep_carpet_1..2")


def synth_combat_and_destruction() -> None:
    """Destructible prop shatter, spinning saber throw loop, and Force-Jump Slam sub-bass boom."""
    # 1. Destructible prop shatter (crates/consoles/marble)
    for i, seed in enumerate([801, 802], start=1):
        rng = np.random.default_rng(seed)
        dur = 0.58
        n = int(SR * dur)
        t = np.arange(n, dtype=np.float32) / SR
        boom = np.sin(2.0 * math.pi * np.cumsum((155.0 * np.exp(-t * 24.0) + 44.0) / SR)) * np.exp(-t * 11.0) * 1.2
        crack = fft_bandpass(rng.standard_normal(n).astype(np.float32), 380.0, 3800.0) * np.exp(-t * 28.0) * 1.15
        debris = np.zeros(n, dtype=np.float32)
        for _ in range(14):
            d = int(rng.uniform(0.03, 0.42) * SR)
            w = int(0.025 * SR)
            if d + w < n:
                seg = rng.standard_normal(w).astype(np.float32) * np.exp(-np.linspace(0.0, 5.5, w))
                debris[d:d + w] += resonant_bank(seg, [float(rng.uniform(420.0, 1950.0)), float(rng.uniform(2100.0, 3800.0))], [6.0, 5.0], [0.7, 0.4]) * float(rng.uniform(0.18, 0.42))
        wav = fft_bandpass(np.tanh((boom + crack + debris) * 1.35), 40.0, 4800.0)
        write_mono_wav(OUT_DIR / f"prop_shatter_{i}.wav", wav, peak_db=-1.2)

    # 2. Seamless spinning lightsaber throw Doppler whirl loop (0.375 s -> exact 3 revolutions @ 8 Hz)
    dur_l = 0.375
    xf = int(SR * 0.035)
    nl = int(SR * dur_l) + xf
    tl = np.arange(nl, dtype=np.float64) / SR
    lfo = np.sin(2.0 * math.pi * 8.0 * tl)  # 8 full Doppler swooshes/sec
    f_hum = 112.0 * (1.0 + 0.13 * lfo)
    ph = np.cumsum(f_hum / SR)
    hum = (np.sin(2.0 * math.pi * ph) * 0.7 + np.sin(4.0 * math.pi * ph) * 0.48 + np.sin(6.0 * math.pi * ph) * 0.25) * (0.72 + 0.28 * lfo)
    rng_l = np.random.default_rng(810)
    whoosh = fft_bandpass(rng_l.standard_normal(nl).astype(np.float32), 260.0, 1900.0) * (0.45 + 0.55 * (0.5 + 0.5 * lfo))
    throw_wav = fft_bandpass((hum * 0.85 + whoosh * 0.32).astype(np.float32), 55.0, 2600.0)
    write_mono_wav(OUT_DIR / "saber_throw_loop.wav", throw_wav, peak_db=-2.0, seamless=True)

    # 3. Force-Jump Slam & Dual-Hand VR Force Repulse deep sub-bass shockwave boom (pure bass!)
    dur_b = 0.85
    nb = int(SR * dur_b)
    tb = np.arange(nb, dtype=np.float32) / SR
    rng_b = np.random.default_rng(820)
    f_sub = 135.0 * np.exp(-tb * 14.0) + 34.0
    sub = np.sin(2.0 * math.pi * np.cumsum(f_sub / SR)) * np.exp(-tb * 4.2) * np.minimum(1.0, tb / 0.004) * 1.5
    rumble = fft_bandpass(rng_b.standard_normal(nb).astype(np.float32), 32.0, 260.0) * np.exp(-tb * 5.2) * 0.95
    crack_lo = fft_bandpass(rng_b.standard_normal(nb).astype(np.float32), 280.0, 1200.0) * np.exp(-tb * 24.0) * 0.55
    boom_wav = fft_bandpass(np.tanh((sub + rumble + crack_lo) * 1.4), 28.0, 1600.0)
    write_mono_wav(OUT_DIR / "force_slam_boom.wav", boom_wav, peak_db=-0.8)
    print("Wrote prop_shatter_1..2, saber_throw_loop & force_slam_boom")


def synth_clone_radio_callouts() -> None:
    """Four distinct 501st helmet-vocoder tactical radio cadence barks (flank, down, breach, retreat)."""
    specs = [
        # (filename, syllable envelopes (start, dur, f0, f1, f2), seed)
        ("clone_comm_flank.wav", [(0.02, 0.14, 138.0, 620.0, 1520.0), (0.19, 0.18, 126.0, 540.0, 1180.0)], 901),
        ("clone_comm_down.wav", [(0.02, 0.15, 146.0, 680.0, 1320.0), (0.20, 0.24, 112.0, 480.0, 960.0)], 902),
        ("clone_comm_breach.wav", [(0.02, 0.16, 142.0, 510.0, 1680.0), (0.22, 0.15, 132.0, 590.0, 1240.0)], 903),
        ("clone_comm_retreat.wav", [(0.02, 0.12, 130.0, 560.0, 1450.0), (0.17, 0.14, 124.0, 610.0, 1380.0), (0.34, 0.16, 114.0, 490.0, 1020.0)], 904),
    ]
    for fname, syls, seed in specs:
        rng = np.random.default_rng(seed)
        dur = 0.58
        n = int(SR * dur)
        t = np.arange(n, dtype=np.float32) / SR
        out = np.zeros(n, dtype=np.float32)
        for st, sd, f0, f1, f2 in syls:
            i0 = int(st * SR)
            w = min(int(sd * SR), n - i0 - 1)
            if w <= 16:
                continue
            lt = np.arange(w, dtype=np.float32) / SR
            pitch = f0 * (1.0 - 0.14 * (lt / max(sd, 0.05)))
            ph = np.cumsum(pitch / SR) % 1.0
            glot = np.where(ph < 0.42, np.maximum(0.0, np.sin(math.pi * ph / 0.42)) ** 1.5, -0.25 * np.exp(-(ph - 0.42) * 9.0))
            env = np.minimum(1.0, lt / 0.015) * np.minimum(1.0, (sd - lt) / 0.03)
            src = (glot + 0.16 * rng.standard_normal(w).astype(np.float32)) * env
            voiced = resonant_bank(src.astype(np.float32), [f1, f2, 2350.0], [5.2, 6.4, 7.2], [1.25, 0.92, 0.42])
            out[i0:i0 + w] += voiced
        # Helmet comm-box bandpass + subtle squelch click open & close
        radio = np.tanh(fft_bandpass(out, 360.0, 2650.0, order=2.4) * 2.1)
        for click_t in (0.008, 0.52):
            ci = int(click_t * SR)
            cw = int(0.012 * SR)
            if ci + cw < n:
                ct = np.arange(cw, dtype=np.float32) / SR
                radio[ci:ci + cw] += (fft_bandpass(rng.standard_normal(cw).astype(np.float32), 1200.0, 3200.0) * 0.35 + np.sin(2.0 * math.pi * 1780.0 * ct) * 0.16) * np.exp(-ct * 180.0)
        write_mono_wav(OUT_DIR / fname, radio, peak_db=-3.2)
    print("Wrote 4 expanded 501st tactical radio callouts")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    synth_adaptive_music_layers()
    synth_surface_footsteps()
    synth_combat_and_destruction()
    synth_clone_radio_callouts()


if __name__ == "__main__":
    main()
