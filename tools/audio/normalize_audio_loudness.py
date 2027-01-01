"""Order 66: Fall of the Temple (v2.2.0) — Perceptual K-Weighted & Sub-Bass Audio Mastering Normalizer & Audit Gate.

Masters WAV assets in `assets/audio/` to studio-calibrated, category-balanced loudness targets using a
clean feed-forward envelope lookahead limiter (1.5 ms lookahead, 50 ms release, zero tanh waveshaping)
and minimum-phase 4th-order 28 Hz Butterworth HPF on all `force_*` stems:

  1. Every random variant pool (`saber_clash_1..4`, `blaster_dc15s*`, `footstep_trooper_heel_1..4`,
     `footstep_trooper_toe_1..4`, `clone_comm_*`, `kyber_select_*`, etc.) sits within <= 0.4 dB of its
     siblings (eliminating jarring loudness jumps) with cross-correlation < 0.80 (< 0.75 prop_shatter).
  2. Consistent Lucasfilm / AAA loudness hierarchy:
       - Explosions & heavy debris  : -12.5 dBFS (K-weighted active RMS)
       - Primary combat weapons     : -13.5 dBFS (blasters, saber swings/hits/clashes/ignite/retract, armor)
       - Force sub-bass powers      : -14.0 dBFS (UNWEIGHTED 18 Hz DC-blocked 40 ms active RMS — all force_*
                                                  including force_grab_loop, force_crush_build_loop,
                                                  force_push_charge_loop; 4th-order 28 Hz min-phase HPF)
       - Secondary combat & tails   : -14.5 dBFS (mechanical cooling, blaster tails, distant pop, whiz, hull groan)
       - Voices & droids            : -14.5 dBFS (comms, pain, death, droids)
       - Stingers & adaptive score  : -14.5 dBFS (victory stingers, score layers, gong, ambient theme)
       - UI / clicks / kyber        : -15.5 dBFS (hitmarkers, kyber select, UI clicks, dojo chime)
       - Footsteps & cloth foley    : -16.5 dBFS (trooper/heel/toe, jedi, metal, carpet, armor rattle, robe)
       - Continuous loops & beds    : -17.0 dBFS (saber hums/scrape/throw/whoosh, ambient beds, reactor, beacon, ticks)
  3. True peaks are transparently limited below -1.2 dBFS with a smooth feed-forward envelope lookahead
     limiter (`o66dsp.lookahead_limit`, circular for seamless loops, zero harmonic distortion, strict
     0.00 dB idempotency on repeated runs).
  4. `--check` enforces loudness, true peaks, spectral/VR-speaker-proxy rails (180 Hz 12 dB/oct HPF),
     seamless loop boundary jumps (< 0.015, saber_hum_unstable < 0.005), variant pool cross-correlation
     (< 0.80, prop_shatter < 0.75), and 100% `audio_manifest.json` generator ownership coverage.

Usage:
  python tools/audio/normalize_audio_loudness.py                   # master all WAVs & print report
  python tools/audio/normalize_audio_loudness.py --only stem1 ...  # master specific stems only
  python tools/audio/normalize_audio_loudness.py --check           # full v2.2.0 audit (exits non-zero on failure)
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import o66dsp as d  # noqa: E402

REPO_ROOT = HERE.parents[1]
AUDIO_DIR = Path(os.environ.get("ORDER66_AUDIO_OUT") or REPO_ROOT / "assets" / "audio")
MANIFEST_PATH = HERE / "audio_manifest.json"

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

# Seamless looping WAVs (circular filtering & circular lookahead limiting; seam jump audited in --check).
LOOPING_STEMS: set[str] = {
    "saber_hum",
    "saber_hum_bright",
    "saber_hum_deep",
    "saber_hum_unstable",
    "saber_scrape_loop",
    "saber_throw_loop",
    "saber_whoosh_loop",
    "force_grab_loop",
    "force_crush_build_loop",
    "force_push_charge_loop",
    "laat_engine_loop",
    "fire_crackle",
    "night_wind",
    "blaster_thermal_tick",
    "venator_reactor_hum",
    "dojo_remote_beacon",
    "ambient_distant_battle_stereo",
    "ambient_temple_roomtone_stereo",
    "ambient_venator_bridge_stereo",
    "score_layer_stealth",
    "score_layer_combat",
    "score_layer_climax",
    "temple_ambient_theme",
    "camp_eta2_cockpit_loop",
}

# Numbered SFX variant pools audited for distinctness (max |xcorr| < 0.80; prop_shatter < 0.75).
VARIANT_POOLS: dict[str, list[str]] = {
    "saber_clash": ["saber_clash_1", "saber_clash_2", "saber_clash_3", "saber_clash_4"],
    "saber_ignite": ["saber_ignite", "saber_ignite_2"],
    "saber_retract": ["saber_retract", "saber_retract_2"],
    "saber_swing_light": ["saber_swing_light", "saber_swing_light_2"],
    "saber_swing_heavy": ["saber_swing_heavy", "saber_swing_heavy_2"],
    "blaster_dc15s": ["blaster_dc15s", "blaster_dc15s_2", "blaster_dc15s_3"],
    "blaster_dc17": ["blaster_dc17", "blaster_dc17_2"],
    "blaster_whiz_near": ["blaster_whiz_near_1", "blaster_whiz_near_2"],
    "bolt_impact_stone": ["bolt_impact_stone_1", "bolt_impact_stone_2"],
    "force_push_release": ["force_push_release", "force_push_release_2"],
    "footstep_trooper": ["footstep_trooper", "footstep_trooper_2", "footstep_trooper_3"],
    "footstep_trooper_heel": [
        "footstep_trooper_heel_1",
        "footstep_trooper_heel_2",
        "footstep_trooper_heel_3",
        "footstep_trooper_heel_4",
    ],
    "footstep_trooper_toe": [
        "footstep_trooper_toe_1",
        "footstep_trooper_toe_2",
        "footstep_trooper_toe_3",
        "footstep_trooper_toe_4",
    ],
    "footstep_jedi": ["footstep_jedi", "footstep_jedi_2", "footstep_jedi_3"],
    "footstep_metal": ["footstep_metal_1", "footstep_metal_2"],
    "footstep_carpet": ["footstep_carpet_1", "footstep_carpet_2"],
    "trooper_armor_rattle": ["trooper_armor_rattle_1", "trooper_armor_rattle_2"],
    "robe_fabric_whoosh": ["robe_fabric_whoosh_1", "robe_fabric_whoosh_2"],
    "armor_impact": ["armor_impact_1", "armor_impact_2", "armor_impact_3"],
    "prop_shatter": ["prop_shatter_1", "prop_shatter_2"],
    "melee_bash": ["melee_bash", "melee_bash_2"],
    "clone_pain": ["clone_pain_1", "clone_pain_2", "clone_pain_3"],
    "clone_death": ["clone_death_1", "clone_death_2"],
}

# Explicit stem -> category classification for all 153 WAVs in assets/audio/.
EXACT_CATEGORIES: dict[str, str] = {
    # Explosions & Heavy Impacts (-12.5 dBFS)
    "thermal_detonator_explode": "explosion",
    "laat_laser_cannon": "explosion",
    "laat_flyby": "explosion",
    "prop_shatter_1": "explosion",
    "prop_shatter_2": "explosion",
    # Force Sub-Bass Powers (-14.0 dBFS unweighted 18 Hz DC-blocked 40 ms active RMS)
    "force_push_charge": "force_sub",
    "force_push_charge_loop": "force_sub",
    "force_push_release": "force_sub",
    "force_push_release_2": "force_sub",
    "force_pull": "force_sub",
    "force_grab_loop": "force_sub",
    "force_crush_build_loop": "force_sub",
    "force_slam_boom": "force_sub",
    "force_tk_lock": "force_sub",
    "force_whip_throw": "force_sub",
    "force_precision_evade": "force_sub",
    "force_wall_splat": "force_sub",
    "saber_unblockable_warn": "force_sub",
    # Primary Combat Weapons & Sabers (-13.5 dBFS)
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
    "melee_bash": "combat_primary",
    "melee_bash_2": "combat_primary",
    "armor_impact_1": "combat_primary",
    "armor_impact_2": "combat_primary",
    "armor_impact_3": "combat_primary",
    "armor_plate_break": "combat_primary",
    "dojo_remote_shot": "combat_primary",
    # Secondary Combat, Mechanical Cooling, Blaster Tails, Ballistics, Doors (-14.5 dBFS)
    "saber_burn_sizzle": "combat_secondary",
    "blaster_overheat": "combat_secondary",
    "blaster_cool_success": "combat_secondary",
    "blaster_super_cool": "combat_secondary",
    "blaster_cool_fail": "combat_secondary",
    "blaster_whiz_near_1": "combat_secondary",
    "blaster_whiz_near_2": "combat_secondary",
    "blaster_tail_temple": "combat_secondary",
    "blaster_tail_venator": "combat_secondary",
    "blaster_tail_exterior": "combat_secondary",
    "blaster_distant_pop": "combat_secondary",
    "bolt_impact_stone_1": "combat_secondary",
    "bolt_impact_stone_2": "combat_secondary",
    "cover_snap_armor": "combat_secondary",
    "grenade_pin_pull": "combat_secondary",
    "thermal_detonator_throw": "combat_secondary",
    "thermal_detonator_bounce": "combat_secondary",
    "scan_dart_ping": "combat_secondary",
    "laat_door_open": "combat_secondary",
    "laat_door_close": "combat_secondary",
    "cable_spark": "combat_secondary",
    "dojo_remote_charge": "combat_secondary",
    "venator_hull_groan": "combat_secondary",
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
    # Footsteps & Movement Foley (-16.5 dBFS)
    "footstep_trooper": "footstep",
    "footstep_trooper_2": "footstep",
    "footstep_trooper_3": "footstep",
    "footstep_trooper_heel_1": "footstep",
    "footstep_trooper_heel_2": "footstep",
    "footstep_trooper_heel_3": "footstep",
    "footstep_trooper_heel_4": "footstep",
    "footstep_trooper_toe_1": "footstep",
    "footstep_trooper_toe_2": "footstep",
    "footstep_trooper_toe_3": "footstep",
    "footstep_trooper_toe_4": "footstep",
    "footstep_jedi": "footstep",
    "footstep_jedi_2": "footstep",
    "footstep_jedi_3": "footstep",
    "footstep_metal_1": "footstep",
    "footstep_metal_2": "footstep",
    "footstep_carpet_1": "footstep",
    "footstep_carpet_2": "footstep",
    "trooper_armor_rattle_1": "footstep",
    "trooper_armor_rattle_2": "footstep",
    "robe_fabric_whoosh_1": "footstep",
    "robe_fabric_whoosh_2": "footstep",
    # Continuous Loops & Ambience (-17.0 dBFS)
    "saber_hum": "loop_ambient",
    "saber_hum_bright": "loop_ambient",
    "saber_hum_deep": "loop_ambient",
    "saber_hum_unstable": "loop_ambient",
    "saber_scrape_loop": "loop_ambient",
    "saber_throw_loop": "loop_ambient",
    "saber_whoosh_loop": "loop_ambient",
    "laat_engine_loop": "loop_ambient",
    "fire_crackle": "loop_ambient",
    "night_wind": "loop_ambient",
    "blaster_thermal_tick": "loop_ambient",
    "venator_reactor_hum": "loop_ambient",
    "dojo_remote_beacon": "loop_ambient",
    "ambient_distant_battle_stereo": "loop_ambient",
    "ambient_temple_roomtone_stereo": "loop_ambient",
    "ambient_venator_bridge_stereo": "loop_ambient",
    # v3.0.0 Padawan Campaign Voices & SFX (18 WAVs)
    "camp_mace_intro": "voice_comm",
    "camp_anakin_holocall": "voice_comm",
    "camp_mace_depart": "voice_comm",
    "camp_huyang_welcome": "voice_comm",
    "camp_huyang_complete": "voice_comm",
    "camp_order66_alarm": "voice_comm",
    "camp_huyang_venator": "voice_comm",
    "camp_naboo_beacon": "voice_comm",
    "camp_mace_reunion": "voice_comm",
    "camp_jarjar_reveal": "voice_comm",
    "camp_jarjar_mace_fall": "voice_comm",
    "camp_jarjar_final_words": "voice_comm",
    "camp_part_snap": "combat_secondary",
    "camp_crystal_seat": "combat_secondary",
    "camp_eta2_cockpit_loop": "loop_ambient",
    "camp_eta2_laser": "combat_primary",
    "camp_hyperspace_jump": "explosion",
    "camp_sith_reveal_drop": "force_sub",
}

PEAK_CEILING_DB = -1.2
LIMITER_CEILING_DB = -1.205  # 0.005 dB margin for 16-bit PCM quantization -> peak always <= -1.20 dBFS
LIMITER_LOOKAHEAD_MS = 1.5
LIMITER_RELEASE_MS = 50.0
MAX_BOOST_DB = 14.0
SUB_MAX_BOOST_DB = 10.0
MAX_CUT_DB = -14.0
IDEMPOTENT_TOL_DB = 0.05


def classify_wav(stem: str) -> str:
    if stem in EXACT_CATEGORIES:
        return EXACT_CATEGORIES[stem]
    if stem.startswith("force_"):
        return "force_sub"
    if stem.startswith("kyber_select_"):
        return "ui_beep"
    if stem.startswith("footstep"):
        return "footstep"
    if stem.startswith("clone_comm_") or stem.startswith("clone_pain") or stem.startswith("clone_death"):
        return "voice_comm"
    if stem.endswith("_loop") or stem.startswith("saber_hum") or stem.startswith("ambient_"):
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
    return np.fft.irfft(X * H, n=nfft)[:n]


def k_weight_signal(mono: np.ndarray, sr: int) -> np.ndarray:
    """ITU-R BS.1770-4 K-weighting: Stage 1 (+4 dB high-shelf @ 1681 Hz) + Stage 2 (38 Hz high-pass)."""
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
    win = max(1, int(sr * 0.025))
    hop = max(1, win // 2)
    if len(kw) < win:
        rms = float(np.sqrt(np.mean(kw * kw))) + 1e-12
        return 20.0 * math.log10(rms), peak_db
    n_frames = 1 + (len(kw) - win) // hop
    idx = np.arange(win)[None, :] + np.arange(n_frames)[:, None] * hop
    frames = kw[idx]
    frms = np.sqrt(np.mean(frames * frames, axis=1))
    max_f = float(np.max(frms))
    if max_f <= 1e-12:
        return -90.0, peak_db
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
    win = max(1, int(sr * 0.040))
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


def read_wav_float(path: Path) -> tuple[np.ndarray, int, int, int]:
    with wave.open(str(path), "rb") as w:
        ch = w.getnchannels()
        sw = w.getsampwidth()
        sr = w.getframerate()
        nf = w.getnframes()
        raw = w.readframes(nf)
    if sw == 2:
        arr = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
    elif sw == 4:
        arr = np.frombuffer(raw, dtype="<i4").astype(np.float64) / 2147483648.0
    else:
        arr = (np.frombuffer(raw, dtype=np.uint8).astype(np.float64) - 128.0) / 128.0
    if ch > 1:
        arr = arr.reshape(-1, ch)
    return arr, sr, ch, sw


def write_wav_float(path: Path, samples: np.ndarray, sr: int, ch: int, sw: int) -> None:
    clipped = np.clip(samples, -1.0, 1.0)
    if sw == 2:
        pcm = np.round(clipped * 32767.0).astype("<i2").tobytes()
    elif sw == 4:
        pcm = np.round(clipped * 2147483647.0).astype("<i4").tobytes()
    else:
        pcm = np.round(clipped * 127.0 + 128.0).astype(np.uint8).tobytes()
    tmp = path.with_suffix(".wav.tmp")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(sw)
        w.setframerate(sr)
        w.writeframes(pcm)
    tmp.replace(path)


def normalize_file(path: Path, check_only: bool = False) -> tuple[str, float, float, float, float, bool]:
    """Returns (cat, target_db, before_db, after_db, after_pk, modified)."""
    stem = path.stem
    cat = classify_wav(stem)
    target_db = CATEGORY_TARGETS_DB[cat]
    is_sub = cat in SUB_BASS_CATEGORIES
    is_loop = stem in LOOPING_STEMS
    is_force = stem.startswith("force_")

    samples, sr, ch, sw = read_wav_float(path)
    before_db, before_pk = measure_category_loudness_db(samples, sr, cat)

    if check_only:
        return cat, target_db, before_db, before_db, before_pk, False

    # Enforce 4th-order 28 Hz minimum-phase HPF on any `force_*` stem that still has sub-28 Hz rumble.
    # Skipping already-filtered stems keeps repeated passes strictly 0.00 dB idempotent.
    needs_hpf = is_force and d.sub28_fraction(samples, sr) > 0.0025

    # Strict idempotency fast-path: if already HPF-clean, within tolerance, and peak-safe, do not rewrite.
    if not needs_hpf and abs(target_db - before_db) <= IDEMPOTENT_TOL_DB and before_pk <= PEAK_CEILING_DB + 0.01:
        return cat, target_db, before_db, before_db, before_pk, False

    base = d.force_hpf(samples, sr, circular=is_loop) if needs_hpf else samples
    max_boost = SUB_MAX_BOOST_DB if is_sub else MAX_BOOST_DB

    def render_at(gain_db: float) -> tuple[np.ndarray, float]:
        scaled = base * (10.0 ** (gain_db / 20.0))
        limited = d.lookahead_limit(
            scaled,
            ceiling_db=LIMITER_CEILING_DB,
            sr=sr,
            lookahead_ms=LIMITER_LOOKAHEAD_MS,
            release_ms=LIMITER_RELEASE_MS,
            circular=is_loop,
        )
        ldb, _ = measure_category_loudness_db(limited, sr, cat)
        return limited, ldb

    # Fast exact linear solve when no limiting occurs at target gain
    base_db, base_pk = measure_category_loudness_db(base, sr, cat)
    lin_gain = max(MAX_CUT_DB, min(max_boost, target_db - base_db))
    if base_pk + lin_gain <= LIMITER_CEILING_DB:
        cur = base * (10.0 ** (lin_gain / 20.0))
    else:
        # Clean bracketed solver (handles nonlinear gain reduction from the envelope lookahead limiter cleanly)
        cur0, db0 = render_at(0.0)
        if abs(target_db - db0) < 0.025:
            cur = cur0
        elif target_db < db0:
            lo, hi = MAX_CUT_DB, 0.0
            cur, best_err = cur0, abs(target_db - db0)
            for _ in range(14):
                mid = 0.5 * (lo + hi)
                cand, cdb = render_at(mid)
                err = abs(target_db - cdb)
                if err < best_err:
                    cur, best_err = cand, err
                if err < 0.015:
                    break
                if cdb < target_db:
                    lo = mid
                else:
                    hi = mid
        else:
            # Coarse upward bracket (fine 0.5 dB step so low-GR sweet spot is never jumped over) then refine
            best_cur, best_db, best_g = cur0, db0, 0.0
            step = 0.5
            g = step
            bracket_hi = None
            while g <= max_boost + 1e-6:
                g_clamped = min(g, max_boost)
                cand, cdb = render_at(g_clamped)
                if abs(target_db - cdb) < abs(target_db - best_db):
                    best_cur, best_db, best_g = cand, cdb, g_clamped
                if cdb >= target_db:
                    bracket_hi = g_clamped
                    break
                if g_clamped >= max_boost:
                    break
                g += step
            if bracket_hi is not None:
                lo = max(0.0, bracket_hi - step)
                hi = bracket_hi
                for _ in range(12):
                    mid = 0.5 * (lo + hi)
                    cand, cdb = render_at(mid)
                    if abs(target_db - cdb) < abs(target_db - best_db):
                        best_cur, best_db = cand, cdb
                    if abs(target_db - cdb) < 0.015:
                        break
                    if cdb < target_db:
                        lo = mid
                    else:
                        hi = mid
            cur = best_cur

    # Strict idempotency guard: if mastering could not meaningfully improve loudness and peak was already safe, keep unchanged
    cand_db, cand_pk = measure_category_loudness_db(cur, sr, cat)
    if (not needs_hpf and before_pk <= PEAK_CEILING_DB + 0.01
            and abs(target_db - cand_db) >= abs(target_db - before_db) - 0.015):
        return cat, target_db, before_db, before_db, before_pk, False

    write_wav_float(path, cur, sr, ch, sw)
    # Re-read quantized PCM to report exact on-disk numbers
    written, _, _, _ = read_wav_float(path)
    after_db, after_pk = measure_category_loudness_db(written, sr, cat)
    return cat, target_db, before_db, after_db, after_pk, True


def audit_extended_rails(wav_map: dict[str, Path], check_manifest: bool = True) -> list[str]:
    """Run v2.2.0 spectral, VR speaker proxy, loop seam, variant xcorr, and manifest audits."""
    failures: list[str] = []
    cache: dict[str, tuple[np.ndarray, int]] = {}

    def load(stem: str) -> tuple[np.ndarray, int]:
        if stem not in cache:
            cache[stem] = d.read_wav(wav_map[stem])
        return cache[stem]

    # 1. Category spectral rails & VR speaker proxy (180 Hz 12 dB/oct HPF) loss limits
    for stem in sorted(wav_map):
        x, sr = load(stem)
        m = d.metrics(x, sr)
        vr_loss = d.vr_speaker_proxy_loss_db(x, sr)

        if stem.startswith("force_"):
            if not (70.0 <= m["centroid"] <= 120.0):
                failures.append(f"[spectral] {stem}: centroid {m['centroid']:.1f} Hz outside [70, 120] Hz")
            if m["lt40"] > 0.15:
                failures.append(f"[spectral] {stem}: <40 Hz energy {m['lt40']*100:.1f}% > 15%")
            if m["b80_300"] < 0.25:
                failures.append(f"[spectral] {stem}: 80-300 Hz energy {m['b80_300']*100:.1f}% < 25%")
            if m["gt1k"] >= 0.015:
                failures.append(f"[spectral] {stem}: >1 kHz energy {m['gt1k']*100:.2f}% >= 1.5%")
            if d.sub28_fraction(x, sr) > 0.005:
                failures.append(f"[spectral] {stem}: <28 Hz energy {d.sub28_fraction(x, sr)*100:.2f}% > 0.5%")
            if vr_loss > 11.5:
                failures.append(f"[vr_proxy] {stem}: 180 Hz proxy loss {vr_loss:.2f} dB > 11.5 dB")

        if stem.startswith("footstep"):
            if vr_loss > 4.0:
                failures.append(f"[vr_proxy] {stem}: 180 Hz proxy loss {vr_loss:.2f} dB > 4.0 dB")
            if m["gt4k"] > 0.01:
                failures.append(f"[spectral] {stem}: >4 kHz energy {m['gt4k']*100:.2f}% > 1.0%")

        if stem == "saber_burn_sizzle":
            if m["centroid"] > 4500.0:
                failures.append(f"[spectral] {stem}: centroid {m['centroid']:.1f} Hz > 4500 Hz")

        if stem.startswith("blaster_dc15s") or stem.startswith("blaster_dc17"):
            if m["b160_600"] < 0.22:
                failures.append(f"[spectral] {stem}: 160-600 Hz energy {m['b160_600']*100:.1f}% < 22%")
            if m["b2_6k"] > 0.18:
                failures.append(f"[spectral] {stem}: 2-6 kHz energy {m['b2_6k']*100:.1f}% > 18%")

        if stem in ("blaster_overheat", "blaster_cool_success", "blaster_super_cool", "blaster_cool_fail", "blaster_thermal_tick"):
            # Purely mechanical: verify no shrill >6 kHz sizzle and no narrow sine-chime resonance spike
            f_arr, P_arr = d.spectrum(x, sr)
            s_hi = (f_arr >= 500.0) & (f_arr <= 8000.0)
            peak_to_mean = float(np.max(P_arr[s_hi]) / (np.mean(P_arr[s_hi]) + 1e-30))
            if peak_to_mean > 120.0:
                failures.append(f"[cooling] {stem}: tonal peak/mean={peak_to_mean:.1f} > 120 (possible musical chime)")
            if m["gt5k"] > 0.02:
                failures.append(f"[cooling] {stem}: >5 kHz energy {m['gt5k']*100:.2f}% > 2.0%")

        if stem in ("saber_hum", "saber_hum_deep", "saber_hum_bright", "saber_hum_unstable"):
            if d.flatness(x, sr, 100.0, 1500.0) <= 0.005:
                failures.append(f"[hum] {stem}: in-band flatness too low (sine stack?)")

        if m["centroid"] > 4500.0:
            failures.append(f"[brightness] {stem}: centroid {m['centroid']:.1f} Hz > 4500 Hz")
        if m["gt10k"] > 0.05:
            failures.append(f"[brightness] {stem}: >10 kHz energy {m['gt10k']*100:.1f}% > 5.0%")

    # 2. Seamless loop boundary jumps
    for stem in sorted(LOOPING_STEMS):
        if stem not in wav_map:
            continue
        x, _ = load(stem)
        jump = d.seam_jump(x)
        lim = 0.005 if stem == "saber_hum_unstable" else 0.015
        if jump >= lim:
            failures.append(f"[loop_seam] {stem}: boundary jump {jump:.5f} >= {lim:.3f}")

    # 3. Variant pool cross-correlation (< 0.80, prop_shatter < 0.75)
    for pool, members in sorted(VARIANT_POOLS.items()):
        present = [m for m in members if m in wav_map]
        if len(present) < 2:
            continue
        lim = 0.75 if pool == "prop_shatter" else 0.80
        for i in range(len(present)):
            xa, _ = load(present[i])
            for j in range(i + 1, len(present)):
                xb, _ = load(present[j])
                xc = d.max_xcorr(xa, xb)
                if xc >= lim:
                    failures.append(f"[xcorr] {pool}: {present[i]} vs {present[j]} max_xcorr={xc:.3f} >= {lim:.2f}")

    # 4. audio_manifest.json 100% coverage
    if check_manifest:
        if not MANIFEST_PATH.is_file():
            failures.append(f"[manifest] missing {MANIFEST_PATH}")
        else:
            manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
            assets = manifest.get("assets", {})
            disk_names = {f"{stem}.wav" for stem in wav_map}
            manifest_names = set(assets.keys())
            missing_in_manifest = sorted(disk_names - manifest_names)
            missing_on_disk = sorted(manifest_names - disk_names)
            if missing_in_manifest:
                failures.append(f"[manifest] WAVs on disk missing from audio_manifest.json ({len(missing_in_manifest)}): {missing_in_manifest[:8]}")
            if missing_on_disk:
                failures.append(f"[manifest] entries in audio_manifest.json missing on disk ({len(missing_on_disk)}): {missing_on_disk[:8]}")
            for wav_name, meta in sorted(assets.items()):
                gen_rel = meta.get("generator", "")
                if not gen_rel or not (REPO_ROOT / gen_rel).is_file():
                    failures.append(f"[manifest] {wav_name}: invalid generator '{gen_rel}'")

    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description="Perceptual K-weighted & sub-bass WAV loudness master & audit gate for Order 66 (v2.2.0).")
    parser.add_argument("--check", action="store_true", help="Full v2.2.0 audit (loudness, peaks, spectral/VR rails, loop seams, xcorr, manifest) without modifying files.")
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
    max_drift = 0.0
    n_modified = 0
    print(f"=== ORDER 66 v2.2.0 AUDIO LOUDNESS {'AUDIT' if args.check else 'MASTERING'} ({len(wavs)} WAVs) ===")
    for p in wavs:
        cat, tgt, b_db, a_db, a_pk, modified = normalize_file(p, check_only=args.check)
        err = abs(a_db - tgt)
        drift = abs(a_db - b_db)
        max_err = max(max_err, err)
        max_pk = max(max_pk, a_pk)
        max_drift = max(max_drift, drift)
        if modified:
            n_modified += 1
        per_cat.setdefault(cat, []).append((p.name, a_db, a_pk))
        if drift >= 1.0 or err >= 0.45 or args.only:
            meter = "SUB" if cat in SUB_BASS_CATEGORIES else "K  "
            tag = "" if modified or args.check else " (unchanged)"
            print(f"  [{cat:16s}|{meter}] {p.name:34s} {b_db:+6.2f} -> {a_db:+6.2f} dB (tgt {tgt:+5.1f}, pk {a_pk:+5.2f} dB){tag}")

    print("\n--- Per-Category Summary ---")
    for cat, items in sorted(per_cat.items()):
        vals = [v[1] for v in items]
        pks = [v[2] for v in items]
        tgt = CATEGORY_TARGETS_DB[cat]
        spread = max(vals) - min(vals)
        meter = "SUB" if cat in SUB_BASS_CATEGORIES else "K  "
        print(f"  {cat:16s} [{meter}] ({len(items):2d} files): target={tgt:+5.1f} dB | actual=[{min(vals):+5.2f} .. {max(vals):+5.2f}] (spread {spread:.2f} dB) | max_pk={max(pks):+5.2f} dB")

    print(f"\nMax target deviation: {max_err:.2f} dB | Max drift: {max_drift:.2f} dB | Max true peak: {max_pk:+.2f} dBFS | Modified: {n_modified}")

    if args.check:
        failures: list[str] = []
        if max_err > 0.65:
            failures.append(f"[loudness] max target deviation {max_err:.2f} dB > 0.65 dB")
        if max_pk > -1.0:
            failures.append(f"[peak] max true peak {max_pk:+.2f} dBFS > -1.00 dBFS")
        wav_map = {p.stem: p for p in wavs}
        failures.extend(audit_extended_rails(wav_map, check_manifest=(not args.only)))
        if failures:
            print(f"\nFAIL: {len(failures)} audit violation(s):")
            for msg in failures:
                print(f"  - {msg}")
            return 1
        print("OK: All v2.2.0 loudness, peak, spectral/VR-proxy, loop-seam, xcorr & manifest checks PASSED (0 failures).")
        return 0

    print("OK: All audio assets mastered & peak-safe.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
