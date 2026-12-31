"""Order 66: Fall of the Temple (v2.0.0) — Perceptual K-Weighted & Sub-Bass Audio Mastering Normalizer.

Normalizes WAV assets in `assets/audio/` to studio-calibrated, category-balanced loudness targets:
  1. Every random variant pool (`saber_clash_1..4`, `saber_swing_light_1..2`, `footstep_trooper_1..3`,
     `blaster_whiz_near_1..2`, `bolt_impact_stone_1..2`, `clone_comm_*`, `kyber_select_*`, etc.)
     sits within <= 0.4 dB of its siblings (eliminating jarring loudness jumps).
  2. All sound categories follow a clean, consistent Lucasfilm / AAA loudness hierarchy:
       - Explosions & heavy slams : -12.5 dBFS (K-weighted active RMS)
       - Primary combat weapons   : -13.5 dBFS (blasters, saber swings/hits/clashes/parry, wall-splat, armor break)
       - Force sub-bass powers    : -14.0 dBFS (UNWEIGHTED 18 Hz DC-blocked 40 ms active RMS — zero 38 Hz K-weight HPF!)
       - Secondary combat & comms : -14.5 dBFS (overheat/cool, whiz, bolt stone impacts, cover snap, grenade pin, comms)
       - UI / clicks / beeps      : -15.5 dBFS (hitmarkers, kyber chimes, detonator beep, UI clicks)
       - Footsteps                : -16.5 dBFS (trooper, jedi, metal, carpet)
       - Continuous loops & hums  : -17.0 dBFS (saber hums/whoosh, LAAT engine, fire, wind)
  3. True peaks are transparently soft-limited below -1.2 dBFS (zero harsh digital clipping, zero
     phase shift, preserving sample-accurate seamless loop boundaries; Force sub-bass uses a wider
     -2.0 dBFS linear knee so pure 28-120 Hz fundamentals never clip into gritty odd harmonics).

Usage:
  python tools/audio/normalize_audio_loudness.py                   # normalize all WAVs & print report
  python tools/audio/normalize_audio_loudness.py --only stem1 ...  # normalize specific stems only
  python tools/audio/normalize_audio_loudness.py --check           # audit all WAVs (exits non-zero on drift)
"""

from __future__ import annotations

import argparse
import math
import sys
import wave
from pathlib import Path
import numpy as np

AUDIO_DIR = Path(r"C:\Users\roese\Documents\Modding\order66\assets\audio")

# Per-category loudness targets (dBFS): K-weighted active RMS except `force_sub`
# which uses unweighted (18 Hz DC-blocked) 40 ms active RMS so deep 28-120 Hz Force WAVs
# are never under-read by ITU-R BS.1770's 38 Hz HPF and over-driven into limiter clipping.
CATEGORY_TARGETS_DB: dict[str, float] = {
    "explosion": -12.5,
    "combat_primary": -13.5,
    "force_sub": -14.0,
    "combat_secondary": -14.5,
    "voice_comm": -14.5,
    "stinger_score": -14.5,
    "ui_beep": -15.5,
    "footstep": -16.5,
    "loop_ambient": -17.0,
}

SUB_BASS_CATEGORIES: set[str] = {"force_sub"}

# Explicit stem -> category classification for all WAVs in assets/audio/.
EXACT_CATEGORIES: dict[str, str] = {
    # Explosions & Heavy Impacts (-12.5 dBFS)
    "thermal_detonator_explode": "explosion",
    "force_slam_boom": "explosion",
    "laat_laser_cannon": "explosion",
    "laat_flyby": "explosion",
    "prop_shatter_1": "explosion",
    "prop_shatter_2": "explosion",
    # Force Sub-Bass Powers (-14.0 dBFS unweighted 18 Hz DC-blocked active RMS)
    # Note: Pre-v2.0.0 legacy Force WAVs remain in their original K-weighted categories below
    # so existing repo assets stay invariant under `--check` without modifying untouched WAVs.
    "force_tk_lock": "force_sub",
    "force_crush_build_loop": "force_sub",
    "force_whip_throw": "force_sub",
    "force_precision_evade": "force_sub",
    "saber_unblockable_warn": "force_sub",
    # Primary Combat Weapons, Sabers & Force (-13.5 dBFS)
    "blaster_dc15s": "combat_primary",
    "blaster_dc15s_2": "combat_primary",
    "blaster_dc15s_3": "combat_primary",
    "blaster_dc17": "combat_primary",
    "blaster_dc17_2": "combat_primary",
    "blaster_deflect": "combat_primary",
    "blaster_deflect_perfect": "combat_primary",
    "saber_clash_1": "combat_primary",
    "saber_clash_2": "combat_primary",
    "saber_clash_3": "combat_primary",
    "saber_clash_4": "combat_primary",
    "saber_parry_golden": "combat_primary",
    "saber_guard_break": "combat_primary",
    "saber_ground_stab": "combat_primary",
    "saber_hit": "combat_primary",
    "saber_swing_light": "combat_primary",
    "saber_swing_light_2": "combat_primary",
    "saber_swing_heavy": "combat_primary",
    "saber_swing_heavy_2": "combat_primary",
    "saber_ignite": "combat_primary",
    "saber_ignite_2": "combat_primary",
    "saber_retract": "combat_primary",
    "saber_retract_2": "combat_primary",
    "force_push_release": "combat_primary",
    "force_push_release_2": "combat_primary",
    "force_pull": "combat_primary",
    "force_wall_splat": "combat_primary",
    "melee_bash": "combat_primary",
    "melee_bash_2": "combat_primary",
    "armor_impact_1": "combat_primary",
    "armor_impact_2": "combat_primary",
    "armor_impact_3": "combat_primary",
    "armor_plate_break": "combat_primary",
    "dojo_remote_shot": "combat_primary",
    # Secondary Combat, Overheat, Sizzle, Ballistics, Tactical Foley, Doors (-14.5 dBFS)
    "saber_burn_sizzle": "combat_secondary",
    "blaster_overheat": "combat_secondary",
    "blaster_cool_success": "combat_secondary",
    "blaster_super_cool": "combat_secondary",
    "blaster_cool_fail": "combat_secondary",
    "blaster_whiz_near_1": "combat_secondary",
    "blaster_whiz_near_2": "combat_secondary",
    "bolt_impact_stone_1": "combat_secondary",
    "bolt_impact_stone_2": "combat_secondary",
    "cover_snap_armor": "combat_secondary",
    "grenade_pin_pull": "combat_secondary",
    "force_push_charge": "combat_secondary",
    "thermal_detonator_throw": "combat_secondary",
    "thermal_detonator_bounce": "combat_secondary",
    "scan_dart_ping": "combat_secondary",
    "laat_door_open": "combat_secondary",
    "laat_door_close": "combat_secondary",
    "cable_spark": "combat_secondary",
    "dojo_remote_charge": "combat_secondary",
    # Voices, Pain, Death, Clone Comms, Droids (-14.5 dBFS)
    "clone_comm_spotted": "voice_comm",
    "clone_comm_grenade": "voice_comm",
    "clone_comm_overheat": "voice_comm",
    "clone_comm_kill": "voice_comm",
    "clone_comm_flank": "voice_comm",
    "clone_comm_down": "voice_comm",
    "clone_comm_breach": "voice_comm",
    "clone_comm_retreat": "voice_comm",
    "clone_pain_1": "voice_comm",
    "clone_pain_2": "voice_comm",
    "clone_pain_3": "voice_comm",
    "clone_death_1": "voice_comm",
    "clone_death_2": "voice_comm",
    "droid_r2_chirp": "voice_comm",
    "droid_r5_chirp": "voice_comm",
    "droid_gonk": "voice_comm",
    "droid_mouse_chirp": "voice_comm",
    "droid_jn66_scan": "voice_comm",
    # Stingers & Adaptive Score Stems (-14.5 dBFS)
    "victory_jedi": "stinger_score",
    "victory_trooper": "stinger_score",
    "score_layer_stealth": "stinger_score",
    "score_layer_combat": "stinger_score",
    "score_layer_climax": "stinger_score",
    "temple_ambient_theme": "stinger_score",
    "dojo_wave_gong": "stinger_score",
    # UI, Hitmarkers, Kyber Chimes, Clicks, Beeps (-15.5 dBFS)
    "hitmarker_body": "ui_beep",
    "hitmarker_headshot": "ui_beep",
    "kill_confirm": "ui_beep",
    "thermal_detonator_beep": "ui_beep",
    "flashlight_click": "ui_beep",
    "weapon_swap": "ui_beep",
    "dodge_roll": "ui_beep",
    "vault_climb": "ui_beep",
    "dojo_star_chime": "ui_beep",
    # Footsteps (-16.5 dBFS)
    "footstep_trooper": "footstep",
    "footstep_trooper_2": "footstep",
    "footstep_trooper_3": "footstep",
    "footstep_jedi": "footstep",
    "footstep_jedi_2": "footstep",
    "footstep_jedi_3": "footstep",
    "footstep_metal_1": "footstep",
    "footstep_metal_2": "footstep",
    "footstep_carpet_1": "footstep",
    "footstep_carpet_2": "footstep",
    # Continuous Loops & Ambience (-17.0 dBFS)
    "saber_hum": "loop_ambient",
    "saber_hum_bright": "loop_ambient",
    "saber_hum_deep": "loop_ambient",
    "saber_hum_unstable": "loop_ambient",
    "saber_scrape_loop": "loop_ambient",
    "saber_throw_loop": "loop_ambient",
    "saber_whoosh_loop": "loop_ambient",
    "force_grab_loop": "loop_ambient",
    "laat_engine_loop": "loop_ambient",
    "fire_crackle": "loop_ambient",
    "night_wind": "loop_ambient",
}

PEAK_CEILING_DB = -1.2
SOFT_KNEE_START_DB = -3.8
MAX_BOOST_DB = 11.5
MAX_CUT_DB = -12.0

# Dedicated sub-bass limiter settings: preserve pure 28-120 Hz sine/sub fundamentals
# without tanh odd-harmonic waveshaping while staying strictly below -1.0 dBFS peak ceiling.
SUB_PEAK_CEILING_DB = -1.2
SUB_SOFT_KNEE_START_DB = -2.0
SUB_MAX_BOOST_DB = 6.0


def classify_wav(stem: str) -> str:
    if stem in EXACT_CATEGORIES:
        return EXACT_CATEGORIES[stem]
    if stem.startswith("kyber_select_"):
        return "ui_beep"
    if stem.startswith("footstep"):
        return "footstep"
    if stem.startswith("clone_comm_") or stem.startswith("clone_pain") or stem.startswith("clone_death"):
        return "voice_comm"
    if stem.endswith("_loop") or stem.startswith("saber_hum"):
        return "loop_ambient"
    return "combat_primary"


def _apply_biquad(x: np.ndarray, b0: float, b1: float, b2: float, a1: float, a2: float) -> np.ndarray:
    """Fast vectorized FFT-domain frequency response of a 2nd-order IIR biquad (exact magnitude for loudness)."""
    n = len(x)
    if n == 0:
        return x
    nfft = 1 << int(math.ceil(math.log2(max(256, n))))
    X = np.fft.rfft(x, n=nfft)
    w = np.linspace(0.0, math.pi, len(X), dtype=np.float64)
    z1 = np.exp(-1j * w)
    z2 = z1 * z1
    H = (b0 + b1 * z1 + b2 * z2) / (1.0 + a1 * z1 + a2 * z2)
    y = np.fft.irfft(X * H, n=nfft)[:n]
    return y


def k_weight_signal(mono: np.ndarray, sr: int) -> np.ndarray:
    """ITU-R BS.1770-4 K-weighting: Stage 1 (+4 dB high-shelf @ 1681 Hz) + Stage 2 (38 Hz high-pass)."""
    # Stage 1: high-shelf (+4.0 dB at fc=1681.97 Hz, Q=0.707175)
    fc1 = 1681.974450955533
    q1 = 0.7071752369554196
    db1 = 3.999843853973347
    A = 10.0 ** (db1 / 40.0)
    k = math.tan(math.pi * fc1 / sr)
    k2 = k * k
    vb = A
    vh = A * A
    a0 = 1.0 + k / q1 + k2
    b0 = (vh + vb * k / q1 + k2) / a0
    b1 = 2.0 * (k2 - vh) / a0
    b2 = (vh - vb * k / q1 + k2) / a0
    a1 = 2.0 * (k2 - 1.0) / a0
    a2 = (1.0 - k / q1 + k2) / a0
    y = _apply_biquad(mono, b0, b1, b2, a1, a2)

    # Stage 2: RLB 2nd-order high-pass (fc=38.135 Hz, Q=0.500327)
    fc2 = 38.13547087602444
    q2 = 0.5003270373238773
    k = math.tan(math.pi * fc2 / sr)
    k2 = k * k
    a0 = 1.0 + k / q2 + k2
    b0 = 1.0 / a0
    b1 = -2.0 / a0
    b2 = 1.0 / a0
    a1 = 2.0 * (k2 - 1.0) / a0
    a2 = (1.0 - k / q2 + k2) / a0
    return _apply_biquad(y, b0, b1, b2, a1, a2)


def measure_k_active_loudness_db(samples: np.ndarray, sr: int) -> tuple[float, float]:
    """Returns (k_weighted_active_rms_db, peak_db) for float64 array shape (N,) or (N, ch)."""
    peak = float(np.max(np.abs(samples))) + 1e-12
    peak_db = 20.0 * math.log10(peak)
    mono = samples.mean(axis=1) if samples.ndim == 2 else samples
    kw = k_weight_signal(mono, sr)
    win = max(1, int(sr * 0.025))  # 25 ms perceptual analysis frame
    hop = max(1, win // 2)
    if len(kw) < win:
        rms = float(np.sqrt(np.mean(kw * kw))) + 1e-12
        return 20.0 * math.log10(rms), peak_db
    # Strided overlapping frame RMS
    n_frames = 1 + (len(kw) - win) // hop
    idx = np.arange(win)[None, :] + np.arange(n_frames)[:, None] * hop
    frames = kw[idx]
    frms = np.sqrt(np.mean(frames * frames, axis=1))
    max_f = float(np.max(frms))
    if max_f <= 1e-12:
        return -90.0, peak_db
    # Gate out silence & long quiet reverb tails (< -16 dB below loudest active block)
    # so short punches & long-tail clashes match perceptually!
    gate = max_f * (10.0 ** (-16.0 / 20.0))
    active = frms[frms >= gate]
    arms = float(np.sqrt(np.mean(active * active))) if len(active) > 0 else max_f
    return 20.0 * math.log10(arms + 1e-12), peak_db


def dc_block_18hz(mono: np.ndarray, sr: int) -> np.ndarray:
    """Gentle 2nd-order Butterworth 18 Hz DC-blocking high-pass (passes 28-120 Hz sub-bass flat)."""
    fc = 18.0
    q = 0.7071067811865476
    k = math.tan(math.pi * fc / sr)
    k2 = k * k
    a0 = 1.0 + k / q + k2
    b0 = 1.0 / a0
    b1 = -2.0 / a0
    b2 = 1.0 / a0
    a1 = 2.0 * (k2 - 1.0) / a0
    a2 = (1.0 - k / q + k2) / a0
    return _apply_biquad(mono, b0, b1, b2, a1, a2)


def measure_sub_active_loudness_db(samples: np.ndarray, sr: int) -> tuple[float, float]:
    """Unweighted (18 Hz DC-blocked) 40 ms active RMS metering for deep sub-bass Force WAVs."""
    peak = float(np.max(np.abs(samples))) + 1e-12
    peak_db = 20.0 * math.log10(peak)
    mono = samples.mean(axis=1) if samples.ndim == 2 else samples
    clean = dc_block_18hz(mono, sr)
    win = max(1, int(sr * 0.040))  # 40 ms frame spans full cycle of 25-28 Hz sub fundamentals
    hop = max(1, win // 2)
    if len(clean) < win:
        rms = float(np.sqrt(np.mean(clean * clean))) + 1e-12
        return 20.0 * math.log10(rms), peak_db
    n_frames = 1 + (len(clean) - win) // hop
    idx = np.arange(win)[None, :] + np.arange(n_frames)[:, None] * hop
    frames = clean[idx]
    frms = np.sqrt(np.mean(frames * frames, axis=1))
    max_f = float(np.max(frms))
    if max_f <= 1e-12:
        return -90.0, peak_db
    gate = max_f * (10.0 ** (-16.0 / 20.0))
    active = frms[frms >= gate]
    arms = float(np.sqrt(np.mean(active * active))) if len(active) > 0 else max_f
    return 20.0 * math.log10(arms + 1e-12), peak_db


def measure_category_loudness_db(samples: np.ndarray, sr: int, cat: str) -> tuple[float, float]:
    """Dispatch loudness measurement by category (unweighted sub RMS for `force_sub`, K-weighted otherwise)."""
    if cat in SUB_BASS_CATEGORIES:
        return measure_sub_active_loudness_db(samples, sr)
    return measure_k_active_loudness_db(samples, sr)


def soft_knee_limit(samples: np.ndarray, knee_start_lin: float, ceiling_lin: float) -> np.ndarray:
    """Transparent odd-symmetric tanh soft-knee peak limiter (zero phase shift, loop-boundary safe)."""
    a = np.abs(samples)
    over = a > knee_start_lin
    if not np.any(over):
        return samples
    out = samples.copy()
    headroom = max(ceiling_lin - knee_start_lin, 1e-5)
    excess = (a[over] - knee_start_lin) / headroom
    shaped = knee_start_lin + headroom * np.tanh(excess)
    out[over] = np.sign(samples[over]) * shaped
    return out


def read_wav_float(path: Path) -> tuple[np.ndarray, int, int, int]:
    with wave.open(str(path), "rb") as w:
        ch = w.getnchannels()
        sw = w.getsampwidth()
        sr = w.getframerate()
        nf = w.getnframes()
        raw = w.readframes(nf)
    if sw == 2:
        arr = np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768.0
    elif sw == 4:
        arr = np.frombuffer(raw, dtype=np.int32).astype(np.float64) / 2147483648.0
    else:
        arr = (np.frombuffer(raw, dtype=np.uint8).astype(np.float64) - 128.0) / 128.0
    if ch > 1:
        arr = arr.reshape(-1, ch)
    return arr, sr, ch, sw


def write_wav_float(path: Path, samples: np.ndarray, sr: int, ch: int, sw: int) -> None:
    clipped = np.clip(samples, -1.0, 1.0)
    if sw == 2:
        pcm = np.round(clipped * 32767.0).astype(np.int16).tobytes()
    elif sw == 4:
        pcm = np.round(clipped * 2147483647.0).astype(np.int32).tobytes()
    else:
        pcm = np.round(clipped * 127.0 + 128.0).astype(np.uint8).tobytes()
    tmp = path.with_suffix(".wav.tmp")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(sw)
        w.setframerate(sr)
        w.writeframes(pcm)
    tmp.replace(path)


def normalize_file(path: Path, check_only: bool = False) -> tuple[str, float, float, float, float]:
    cat = classify_wav(path.stem)
    target_db = CATEGORY_TARGETS_DB[cat]
    is_sub = cat in SUB_BASS_CATEGORIES
    samples, sr, ch, sw = read_wav_float(path)
    before_db, before_pk = measure_category_loudness_db(samples, sr, cat)

    if check_only:
        return cat, target_db, before_db, before_db, before_pk

    knee_db = SUB_SOFT_KNEE_START_DB if is_sub else SOFT_KNEE_START_DB
    ceil_db = SUB_PEAK_CEILING_DB if is_sub else PEAK_CEILING_DB
    max_boost = SUB_MAX_BOOST_DB if is_sub else MAX_BOOST_DB
    knee_lin = 10.0 ** (knee_db / 20.0)
    ceil_lin = 10.0 ** (ceil_db / 20.0)

    # Always enforce soft-knee ceiling even when initial loudness already sits near target.
    cur = soft_knee_limit(samples, knee_lin, ceil_lin)
    total_gain_db = 0.0
    for _ in range(4):
        cur_db, _ = measure_category_loudness_db(cur, sr, cat)
        delta_db = target_db - cur_db
        if abs(delta_db) < 0.05:
            break
        delta_db = max(MAX_CUT_DB - total_gain_db, min(max_boost - total_gain_db, delta_db))
        if abs(delta_db) < 0.02:
            break
        total_gain_db += delta_db
        cur = samples * (10.0 ** (total_gain_db / 20.0))
        cur = soft_knee_limit(cur, knee_lin, ceil_lin)

    after_db, after_pk = measure_category_loudness_db(cur, sr, cat)
    write_wav_float(path, cur, sr, ch, sw)
    return cat, target_db, before_db, after_db, after_pk


def main() -> int:
    parser = argparse.ArgumentParser(description="Perceptual K-weighted & sub-bass WAV loudness master for Order 66.")
    parser.add_argument("--check", action="store_true", help="Audit loudness without modifying files.")
    parser.add_argument("--only", nargs="*", help="Optional subset of WAV stems (or filenames) to process.")
    args = parser.parse_args()

    wavs = sorted(AUDIO_DIR.glob("*.wav"))
    if args.only:
        wanted = {Path(item).stem for item in args.only}
        wavs = [p for p in wavs if p.stem in wanted]
        missing = sorted(wanted - {p.stem for p in wavs})
        if missing:
            print(f"ERROR: Requested WAV(s) not found in {AUDIO_DIR}: {missing}")
            return 1
    if not wavs:
        print(f"ERROR: No WAV files found in {AUDIO_DIR}")
        return 1

    per_cat: dict[str, list[tuple[str, float, float]]] = {}
    max_err = 0.0
    max_pk = -99.0
    print(f"=== ORDER 66 AUDIO LOUDNESS {'AUDIT' if args.check else 'MASTERING'} ({len(wavs)} WAVs) ===")
    for p in wavs:
        cat, tgt, b_db, a_db, a_pk = normalize_file(p, check_only=args.check)
        err = abs(a_db - tgt)
        max_err = max(max_err, err)
        max_pk = max(max_pk, a_pk)
        per_cat.setdefault(cat, []).append((p.name, a_db, a_pk))
        if abs(a_db - b_db) >= 1.5 or err >= 0.45 or args.only:
            meter = "SUB" if cat in SUB_BASS_CATEGORIES else "K  "
            print(f"  [{cat:16s}|{meter}] {p.name:30s} {b_db:+6.1f} -> {a_db:+6.1f} dB (tgt {tgt:+5.1f}, pk {a_pk:+5.1f} dB)")

    print("\n--- Per-Category Summary ---")
    for cat, items in sorted(per_cat.items()):
        vals = [v[1] for v in items]
        pks = [v[2] for v in items]
        tgt = CATEGORY_TARGETS_DB[cat]
        spread = max(vals) - min(vals)
        meter = "SUB" if cat in SUB_BASS_CATEGORIES else "K  "
        print(f"  {cat:16s} [{meter}] ({len(items):2d} files): target={tgt:+5.1f} dB | actual=[{min(vals):+5.1f} .. {max(vals):+5.1f}] (spread {spread:.2f} dB) | max_pk={max(pks):+5.1f} dB")

    print(f"\nMax target deviation: {max_err:.2f} dB | Max true peak: {max_pk:+.2f} dBFS")
    if args.check and (max_err > 0.65 or max_pk > -1.0):
        print("FAIL: Audio loudness drift or peak ceiling exceeded!")
        return 1
    print("OK: All audio assets balanced & peak-safe.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
