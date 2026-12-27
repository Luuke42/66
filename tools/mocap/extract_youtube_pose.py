"""Free, local, offline MediaPipe PoseLandmarker extractor for Order 66: Fall of the Temple.

Downloads a clip segment from YouTube (via yt-dlp + FFmpeg) or reads a local video,
runs Google's free Apache-2.0 MediaPipe PoseLandmarker Heavy model in VIDEO mode,
interpolates brief dropouts, applies Savitzky-Golay 3D trajectory smoothing, and writes
a structured order66_pose.json file ready for retarget_to_order66_rig.py.

Usage:
  C:\\Users\\roese\\AppData\\Local\\Order66_MocapVenv\\Scripts\\python.exe ^
    tools/mocap/extract_youtube_pose.py ^
    --url "https://www.youtube.com/watch?v=lRJxzPXgYdU" ^
    --start 20.0 --duration 4.5 --fps 30 ^
    --out "%TEMP%\\order66_mocap_demo\\pose.json"
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision
from PIL import Image, ImageDraw
from scipy.signal import savgol_filter

DEFAULT_MODEL = Path(r"C:\Users\roese\AppData\Local\Order66_MocapVenv\models\pose_landmarker_heavy.task")
DEFAULT_FFMPEG_DIR = Path(r"C:\Users\roese\Tools\ffmpeg\bin")

LANDMARK_NAMES = [
    "nose",
    "left_eye_inner",
    "left_eye",
    "left_eye_outer",
    "right_eye_inner",
    "right_eye",
    "right_eye_outer",
    "left_ear",
    "right_ear",
    "mouth_left",
    "mouth_right",
    "left_shoulder",
    "right_shoulder",
    "left_elbow",
    "right_elbow",
    "left_wrist",
    "right_wrist",
    "left_pinky",
    "right_pinky",
    "left_index",
    "right_index",
    "left_thumb",
    "right_thumb",
    "left_hip",
    "right_hip",
    "left_knee",
    "right_knee",
    "left_ankle",
    "right_ankle",
    "left_heel",
    "right_heel",
    "left_foot_index",
    "right_foot_index",
]

POSE_CONNECTIONS = [
    (11, 12), (11, 23), (12, 24), (23, 24),
    (11, 13), (13, 15), (15, 19), (15, 17), (15, 21),
    (12, 14), (14, 16), (16, 20), (16, 18), (16, 22),
    (23, 25), (25, 27), (27, 29), (27, 31), (29, 31),
    (24, 26), (26, 28), (28, 30), (28, 32), (30, 32),
    (0, 11), (0, 12),
]


def find_ffmpeg_exe(ffmpeg_dir: Path) -> Path:
    cand = ffmpeg_dir / "ffmpeg.exe"
    if cand.exists():
        return cand
    which = shutil.which("ffmpeg")
    if which:
        return Path(which)
    raise FileNotFoundError(f"FFmpeg not found at {cand} or on PATH")


def find_yt_dlp_cmd() -> List[str]:
    # Prefer yt-dlp inside the active Python environment
    venv_exe = Path(sys.executable).parent / "yt-dlp.exe"
    if venv_exe.exists():
        return [str(venv_exe)]
    return [sys.executable, "-m", "yt_dlp"]


def download_and_trim_youtube(
    url: str,
    start_sec: float,
    duration_sec: float,
    fps: int,
    ffmpeg_dir: Path,
    work_dir: Path,
) -> Path:
    """Download a compact YouTube clip segment and normalize to exact CFR MP4."""
    ffmpeg_exe = find_ffmpeg_exe(ffmpeg_dir)
    yt_cmd = find_yt_dlp_cmd()

    raw_tmpl = str(work_dir / "yt_raw.%(ext)s")
    end_sec = start_sec + duration_sec
    # Request a tiny pad before/after when using --download-sections so CFR trim has exact frame coverage
    pad_pre = min(1.0, max(0.0, start_sec))
    dl_start = max(0.0, start_sec - pad_pre)
    dl_end = end_sec + 1.0

    # Attempt 1: Fast bounded section download with exact keyframe cuts
    section_spec = f"*{dl_start:.3f}-{dl_end:.3f}"
    # Prefer HLS/m3u8 or clean <=720p streams (avoids occasional YouTube DASH HTTP 403 without JS runtime)
    fmt_primary = (
        "bestvideo[height<=720][protocol*=m3u8]/"
        "bestvideo[height<=720][ext=mp4]/"
        "best[height<=720][ext=mp4]/"
        "bestvideo[height<=720]/best[height<=720]/best"
    )
    fmt_fallback = (
        "bestvideo[height<=720][protocol*=m3u8]/"
        "best[height<=720][protocol*=m3u8]/"
        "bestvideo[height<=480]/best[height<=480]/best"
    )
    js_args: List[str] = []
    if shutil.which("node"):
        js_args = ["--js-runtimes", "node"]

    attempts = [
        ("section-primary", True, fmt_primary),
        ("full-primary", False, fmt_primary),
        ("full-fallback", False, fmt_fallback),
    ]
    raw_video: Optional[Path] = None
    used_section = False
    last_err = ""

    for tag, use_sec, fmt in attempts:
        for stale in work_dir.glob("yt_raw.*"):
            stale.unlink(missing_ok=True)
        cmd = [
            *yt_cmd,
            "--no-playlist",
            "--ffmpeg-location", str(ffmpeg_dir),
            *js_args,
            "-f", fmt,
        ]
        if use_sec:
            cmd += ["--download-sections", section_spec, "--force-keyframes-at-cuts"]
        cmd += ["-o", raw_tmpl, url]

        print(f"[YT-DLP] Trying {tag} ({section_spec if use_sec else 'full'}) from {url} ...")
        res = subprocess.run(cmd, capture_output=True, text=True)
        raw_files = [
            p for p in sorted(work_dir.glob("yt_raw.*"))
            if not p.name.endswith(".part") and p.stat().st_size > 1024
        ]
        if res.returncode == 0 and raw_files:
            raw_video = raw_files[0]
            used_section = use_sec
            break
        last_err = res.stderr.strip()[-500:]
        print(f"[YT-DLP] {tag} fallback (rc={res.returncode}): {last_err[-240:]}")

    if raw_video is None:
        raise RuntimeError(f"yt-dlp failed to download {url}:\n{last_err}")

    trim_offset = pad_pre if used_section else start_sec
    return trim_video_to_cfr(raw_video, trim_offset, duration_sec, fps, ffmpeg_exe, work_dir / "clip_cfr.mp4")


def trim_video_to_cfr(
    src_video: Path,
    start_sec: float,
    duration_sec: float,
    fps: int,
    ffmpeg_exe: Path,
    out_mp4: Path,
) -> Path:
    """Convert any source video slice to exact constant-frame-rate H.264 MP4."""
    cmd = [
        str(ffmpeg_exe),
        "-y",
        "-hide_banner",
        "-loglevel", "warning",
        "-ss", f"{max(0.0, start_sec):.3f}",
        "-i", str(src_video),
        "-t", f"{duration_sec:.3f}",
        "-vf", f"fps={fps},scale='min(1280,iw)':-2",
        "-an",
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "18",
        "-pix_fmt", "yuv420p",
        str(out_mp4),
    ]
    print(f"[FFMPEG] Normalizing clip to {fps} FPS CFR ({duration_sec:.2f}s @ +{start_sec:.2f}s) ...")
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not out_mp4.exists() or out_mp4.stat().st_size < 1024:
        raise RuntimeError(f"FFmpeg trim failed (rc={res.returncode}): {res.stderr}")
    return out_mp4


def interpolate_dropouts(
    arr: np.ndarray,
    valid_mask: np.ndarray,
) -> Tuple[np.ndarray, int]:
    """Linearly interpolate missing frames (valid_mask == False) along axis 0."""
    n = len(valid_mask)
    valid_idxs = np.flatnonzero(valid_mask)
    if len(valid_idxs) == 0:
        raise RuntimeError("MediaPipe detected zero poses across the entire clip!")
    out = arr.copy()
    missing = int(n - len(valid_idxs))
    if missing == 0:
        return out, 0

    all_idxs = np.arange(n, dtype=np.float64)
    flat = out.reshape(n, -1)
    for col in range(flat.shape[1]):
        flat[:, col] = np.interp(all_idxs, valid_idxs.astype(np.float64), flat[valid_idxs, col])
    return flat.reshape(out.shape), missing


def smooth_savgol(arr: np.ndarray, window: int = 7, polyorder: int = 2) -> np.ndarray:
    """Apply Savitzky-Golay filter along time axis 0, gracefully handling short clips."""
    n = arr.shape[0]
    if n < 5:
        return arr.copy()
    win = min(window, n if n % 2 == 1 else n - 1)
    if win < polyorder + 2:
        return arr.copy()
    return savgol_filter(arr, window_length=win, polyorder=polyorder, axis=0, mode="interp")


def render_source_debug_strip(
    frames_rgb: List[np.ndarray],
    lm_2d: List[Optional[np.ndarray]],
    out_png: Path,
    fps: int,
    start_sec: float,
    num_panels: int = 4,
) -> None:
    """Save a 4-frame annotated debug strip showing source video + MediaPipe 2D skeleton overlay."""
    if not frames_rgb:
        return
    n = len(frames_rgb)
    if num_panels == 1 or n == 1:
        idxs = [0]
    else:
        idxs = [int(round(i * (n - 1) / float(num_panels - 1))) for i in range(num_panels)]

    panel_w = 420
    src_h, src_w = frames_rgb[0].shape[:2]
    panel_h = int(round(panel_w * src_h / float(src_w)))
    pad = 8
    header_h = 34
    strip = Image.new("RGB", (num_panels * panel_w + (num_panels + 1) * pad, panel_h + header_h + 2 * pad), (16, 20, 28))
    sdraw = ImageDraw.Draw(strip)
    sdraw.text((pad + 4, 10), f"MEDIAPIPE SOURCE POSE EXTRACTION ({n} frames @ {fps} FPS, start={start_sec:.2f}s)", fill=(235, 242, 255))

    for pi, fi in enumerate(idxs):
        img = Image.fromarray(frames_rgb[fi]).resize((panel_w, panel_h), Image.Resampling.LANCZOS)
        draw = ImageDraw.Draw(img)
        pts = lm_2d[fi]
        if pts is not None:
            for a, b in POSE_CONNECTIONS:
                xa, ya = pts[a, 0] * panel_w, pts[a, 1] * panel_h
                xb, yb = pts[b, 0] * panel_w, pts[b, 1] * panel_h
                draw.line([(xa, ya), (xb, yb)], fill=(40, 235, 160), width=2)
            for j in range(len(pts)):
                x, y = pts[j, 0] * panel_w, pts[j, 1] * panel_h
                col = (255, 90, 90) if j in (15, 16, 27, 28) else (255, 225, 80)
                draw.ellipse([(x - 3, y - 3), (x + 3, y + 3)], fill=col)
        t_sec = start_sec + fi / float(fps)
        draw.rectangle([(0, panel_h - 22), (panel_w, panel_h)], fill=(10, 14, 22))
        draw.text((8, panel_h - 18), f"Frame {fi}/{n-1}  (t={t_sec:.2f}s)", fill=(220, 235, 255))
        strip.paste(img, (pad + pi * (panel_w + pad), header_h + pad))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    strip.save(out_png)
    print(f"[DEBUG] Saved source skeleton strip: {out_png}")


def select_tracked_pose(
    result: Any,
    subject: str,
    prev_hip_uv: Optional[np.ndarray],
    max_step_uv: float = 0.085,
) -> Optional[int]:
    """Select the target actor index from multi-pose detections with strict temporal hip tracking."""
    if not result.pose_world_landmarks:
        return None
    n_det = len(result.pose_world_landmarks)

    candidates: List[Tuple[int, np.ndarray, float]] = []
    for i in range(n_det):
        if result.pose_landmarks and i < len(result.pose_landmarks):
            nlm = result.pose_landmarks[i]
            hip_uv = np.array([0.5 * (nlm[23].x + nlm[24].x), 0.5 * (nlm[23].y + nlm[24].y)], dtype=np.float64)
            sh_uv = np.array([0.5 * (nlm[11].x + nlm[12].x), 0.5 * (nlm[11].y + nlm[12].y)], dtype=np.float64)
            size = float(np.linalg.norm(sh_uv - hip_uv))
        else:
            hip_uv = np.array([0.5, 0.5], dtype=np.float64)
            size = 0.1
        candidates.append((i, hip_uv, size))

    if prev_hip_uv is not None:
        # Filter to candidates within physically plausible single-frame hip displacement
        near = [(i, uv, sz, float(np.linalg.norm(uv - prev_hip_uv))) for (i, uv, sz) in candidates]
        near.sort(key=lambda t: t[3])
        if near[0][3] <= max_step_uv:
            # If two actors cross very closely, break near-ties using --subject spatial hint
            if len(near) > 1 and near[1][3] <= max_step_uv and (near[1][3] - near[0][3]) < 0.03:
                if subject == "right":
                    return max(near[:2], key=lambda t: t[1][0])[0]
                if subject == "left":
                    return min(near[:2], key=lambda t: t[1][0])[0]
            return near[0][0]
        return None

    # Initial frame selection based on --subject preference
    if subject == "right":
        right_cands = [c for c in candidates if c[1][0] >= 0.48]
        return max(right_cands, key=lambda c: c[1][0])[0] if right_cands else None
    if subject == "left":
        left_cands = [c for c in candidates if c[1][0] <= 0.52]
        return min(left_cands, key=lambda c: c[1][0])[0] if left_cands else None
    if subject == "center":
        return min(candidates, key=lambda c: abs(c[1][0] - 0.5))[0]
    return max(candidates, key=lambda c: c[2])[0]


def detect_in_roi_crop(
    img_landmarker: Any,
    rgb: np.ndarray,
    center_uv: np.ndarray,
    torso_px: float,
    img_w: int,
    img_h: int,
) -> Optional[Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]:
    """Run high-res cropped PoseLandmarker centered on the tracked actor to prevent opponent swaps."""
    half_h = int(max(img_h * 0.28, torso_px * 2.35))
    half_w = int(max(img_w * 0.13, torso_px * 1.45))
    cx = int(round(center_uv[0] * img_w))
    cy = int(round(center_uv[1] * img_h))
    x0 = max(0, cx - half_w)
    x1 = min(img_w, cx + half_w)
    y0 = max(0, cy - half_h)
    y1 = min(img_h, cy + half_h)
    if (x1 - x0) < 48 or (y1 - y0) < 64:
        return None

    crop = np.ascontiguousarray(rgb[y0:y1, x0:x1])
    mp_crop = mp.Image(image_format=mp.ImageFormat.SRGB, data=crop)
    res = img_landmarker.detect(mp_crop)
    if not res.pose_world_landmarks or not res.pose_landmarks:
        return None

    wlm = res.pose_world_landmarks[0]
    nlm = res.pose_landmarks[0]
    cw = float(x1 - x0)
    ch = float(y1 - y0)
    pts2 = np.array([[(x0 + lm.x * cw) / img_w, (y0 + lm.y * ch) / img_h] for lm in nlm], dtype=np.float64)
    hip_uv = 0.5 * (pts2[23] + pts2[24])
    if float(np.linalg.norm(hip_uv - center_uv)) > 0.11:
        return None

    pts3 = np.array([[lm.x, lm.y, lm.z] for lm in wlm], dtype=np.float64)
    vis = np.array([float(getattr(lm, "visibility", 1.0)) for lm in wlm], dtype=np.float64)
    pres = np.array([float(getattr(lm, "presence", 1.0)) for lm in wlm], dtype=np.float64)
    return pts3, vis, pres, pts2


def extract_pose_from_video(
    video_path: Path,
    model_path: Path,
    fps: int,
    min_det_conf: float = 0.45,
    min_track_conf: float = 0.45,
    savgol_window: int = 7,
    savgol_poly: int = 2,
    debug_strip_path: Optional[Path] = None,
    start_sec: float = 0.0,
    subject: str = "auto",
    max_poses: int = 2,
) -> Dict[str, Any]:
    """Run MediaPipe PoseLandmarker Heavy on every video frame and return structured pose dict."""
    if not model_path.exists():
        raise FileNotFoundError(f"PoseLandmarker model not found: {model_path}")

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"OpenCV failed to open video: {video_path}")

    img_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    img_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    src_fps = cap.get(cv2.CAP_PROP_FPS) or float(fps)
    eff_fps = float(fps) if fps > 0 else float(src_fps)

    options_vid = vision.PoseLandmarkerOptions(
        base_options=mp_python.BaseOptions(model_asset_path=str(model_path)),
        running_mode=vision.RunningMode.VIDEO,
        num_poses=max(1, max_poses),
        min_pose_detection_confidence=min_det_conf,
        min_pose_presence_confidence=min_det_conf,
        min_tracking_confidence=min_track_conf,
    )
    options_roi = vision.PoseLandmarkerOptions(
        base_options=mp_python.BaseOptions(model_asset_path=str(model_path)),
        running_mode=vision.RunningMode.IMAGE,
        num_poses=1,
        min_pose_detection_confidence=0.35,
        min_pose_presence_confidence=0.35,
    )

    lm3d_list: List[np.ndarray] = []
    vis_list: List[np.ndarray] = []
    pres_list: List[np.ndarray] = []
    valid_list: List[bool] = []
    hip_uv_list: List[np.ndarray] = []
    scale_samples: List[float] = []
    debug_frames: List[np.ndarray] = []
    debug_2d: List[Optional[np.ndarray]] = []
    prev_hip_uv: Optional[np.ndarray] = None
    last_torso_px: float = img_h * 0.18
    roi_recovered = 0
    max_step_seen = 0.0

    frame_idx = 0
    with vision.PoseLandmarker.create_from_options(options_vid) as landmarker, \
         vision.PoseLandmarker.create_from_options(options_roi) as roi_landmarker:
        while True:
            ok, bgr = cap.read()
            if not ok:
                break
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            ts_ms = int(round(frame_idx * 1000.0 / eff_fps))
            result = landmarker.detect_for_video(mp_img, ts_ms)

            sel_idx = select_tracked_pose(result, subject=subject, prev_hip_uv=prev_hip_uv)
            pts3 = vis = pres = pts2 = None

            if sel_idx is not None:
                wlm = result.pose_world_landmarks[sel_idx]
                pts3 = np.array([[lm.x, lm.y, lm.z] for lm in wlm], dtype=np.float64)
                vis = np.array([float(getattr(lm, "visibility", 1.0)) for lm in wlm], dtype=np.float64)
                pres = np.array([float(getattr(lm, "presence", 1.0)) for lm in wlm], dtype=np.float64)
                if result.pose_landmarks and sel_idx < len(result.pose_landmarks):
                    nlm = result.pose_landmarks[sel_idx]
                    pts2 = np.array([[lm.x, lm.y] for lm in nlm], dtype=np.float64)
            elif prev_hip_uv is not None:
                # Tight ROI re-detection around tracked actor prevents switching to opponent during clashes
                roi_hit = detect_in_roi_crop(roi_landmarker, rgb, prev_hip_uv, last_torso_px, img_w, img_h)
                if roi_hit is not None:
                    pts3, vis, pres, pts2 = roi_hit
                    roi_recovered += 1
            elif subject in ("left", "right"):
                # Initial acquisition fallback: crop requested side when detector only grabbed the other actor
                init_uv = np.array([0.68 if subject == "right" else 0.32, 0.54], dtype=np.float64)
                roi_hit = detect_in_roi_crop(roi_landmarker, rgb, init_uv, img_h * 0.22, img_w, img_h)
                if roi_hit is not None:
                    pts3, vis, pres, pts2 = roi_hit
                    roi_recovered += 1

            if pts3 is not None:
                lm3d_list.append(pts3)
                vis_list.append(vis)
                pres_list.append(pres)
                valid_list.append(True)
                if pts2 is not None:
                    hip_uv = 0.5 * (pts2[23] + pts2[24])
                    sh_uv = 0.5 * (pts2[11] + pts2[12])
                    if prev_hip_uv is not None:
                        max_step_seen = max(max_step_seen, float(np.linalg.norm(hip_uv - prev_hip_uv)))
                    hip_uv_list.append(hip_uv)
                    prev_hip_uv = hip_uv.copy()
                    torso_px = math.hypot((sh_uv[0] - hip_uv[0]) * img_w, (sh_uv[1] - hip_uv[1]) * img_h)
                    if torso_px > 20.0:
                        last_torso_px = 0.8 * last_torso_px + 0.2 * torso_px
                    mid_sh3 = 0.5 * (pts3[11] + pts3[12])
                    mid_hp3 = 0.5 * (pts3[23] + pts3[24])
                    torso_m = float(np.linalg.norm(mid_sh3 - mid_hp3))
                    if torso_px > 20.0 and torso_m > 0.25:
                        scale_samples.append(torso_px / torso_m)
                    if debug_strip_path is not None:
                        debug_2d.append(pts2)
                else:
                    hip_uv_list.append(prev_hip_uv.copy() if prev_hip_uv is not None else np.array([0.5, 0.5], dtype=np.float64))
                    if debug_strip_path is not None:
                        debug_2d.append(None)
            else:
                lm3d_list.append(np.zeros((33, 3), dtype=np.float64))
                vis_list.append(np.zeros((33,), dtype=np.float64))
                pres_list.append(np.zeros((33,), dtype=np.float64))
                hip_uv_list.append(np.zeros((2,), dtype=np.float64))
                valid_list.append(False)
                if debug_strip_path is not None:
                    debug_2d.append(None)

            if debug_strip_path is not None:
                debug_frames.append(rgb)
            frame_idx += 1

    cap.release()
    if frame_idx == 0:
        raise RuntimeError(f"Video had 0 readable frames: {video_path}")

    if debug_strip_path is not None:
        render_source_debug_strip(debug_frames, debug_2d, debug_strip_path, int(round(eff_fps)), start_sec)

    valid_mask = np.array(valid_list, dtype=bool)
    lm3d_raw = np.stack(lm3d_list, axis=0)
    vis_raw = np.stack(vis_list, axis=0)
    pres_raw = np.stack(pres_list, axis=0)
    hip_uv_raw = np.stack(hip_uv_list, axis=0)

    lm3d_interp, missing_frames = interpolate_dropouts(lm3d_raw, valid_mask)
    vis_interp, _ = interpolate_dropouts(vis_raw, valid_mask)
    pres_interp, _ = interpolate_dropouts(pres_raw, valid_mask)
    hip_uv_interp, _ = interpolate_dropouts(hip_uv_raw, valid_mask)

    # Also interpolate per-landmark extreme low-visibility glitches (< 0.12) if valid frames exist
    for j in range(33):
        j_valid = valid_mask & (vis_raw[:, j] >= 0.12)
        if np.any(j_valid) and not np.all(j_valid):
            lm3d_interp[:, j, :], _ = interpolate_dropouts(lm3d_interp[:, j, :], j_valid)

    # Savitzky-Golay smoothing (window=7, polyorder=2) eliminates monocular Z-jitter while keeping sharp swings
    lm3d_smooth = smooth_savgol(lm3d_interp, window=savgol_window, polyorder=savgol_poly)
    hip_uv_smooth = smooth_savgol(hip_uv_interp, window=savgol_window, polyorder=savgol_poly)

    # Estimate metric root locomotion in camera plane (relative to median hip center)
    px_per_m = float(np.median(scale_samples)) if scale_samples else (img_h * 0.45)
    u0 = float(np.median(hip_uv_smooth[:, 0]))
    v0 = float(np.median(hip_uv_smooth[:, 1]))
    root_x_m = ((hip_uv_smooth[:, 0] - u0) * img_w) / max(1.0, px_per_m)
    root_y_up_m = (-(hip_uv_smooth[:, 1] - v0) * img_h) / max(1.0, px_per_m)

    detected_frames = int(np.sum(valid_mask))
    mean_vis = float(np.mean(vis_interp))
    print(
        f"[MEDIAPIPE] Extracted {frame_idx} frames @ {eff_fps:.1f} FPS "
        f"(detected={detected_frames}, roi_recovered={roi_recovered}, interpolated={missing_frames}, "
        f"max_hip_step={max_step_seen:.4f}, mean_vis={mean_vis:.3f}, px_per_m={px_per_m:.1f})"
    )

    return {
        "schema_version": 1,
        "fps": int(round(eff_fps)),
        "frame_count": frame_idx,
        "detected_frames": detected_frames,
        "interpolated_frames": missing_frames,
        "mean_visibility": round(mean_vis, 4),
        "image_size": [img_w, img_h],
        "landmark_names": LANDMARK_NAMES,
        "landmarks_3d": np.round(lm3d_smooth, 5).tolist(),
        "visibility": np.round(vis_interp, 4).tolist(),
        "presence": np.round(pres_interp, 4).tolist(),
        "root_2d": {
            "hip_uv": np.round(hip_uv_smooth, 5).tolist(),
            "root_x_m": np.round(root_x_m, 5).tolist(),
            "root_y_up_m": np.round(root_y_up_m, 5).tolist(),
            "px_per_m": round(px_per_m, 2),
        },
    }


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Extract 3D MediaPipe pose JSON from YouTube or local video.")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--url", type=str, help="YouTube (or yt-dlp supported) video URL")
    src.add_argument("--video", type=str, help="Local video file path")
    ap.add_argument("--start", type=float, default=0.0, help="Start time in seconds (default: 0.0)")
    ap.add_argument("--duration", type=float, default=4.5, help="Clip duration in seconds (default: 4.5)")
    ap.add_argument("--fps", type=int, default=30, help="Target CFR extraction FPS (default: 30)")
    ap.add_argument("--out", type=str, required=True, help="Output JSON path (e.g. order66_pose.json)")
    ap.add_argument("--model", type=str, default=str(DEFAULT_MODEL), help="Path to pose_landmarker_heavy.task")
    ap.add_argument("--ffmpeg-dir", type=str, default=str(DEFAULT_FFMPEG_DIR), help="Directory containing ffmpeg.exe")
    ap.add_argument("--keep-video", action="store_true", help="Keep downloaded/trimmed clip next to output JSON")
    ap.add_argument("--debug-strip", type=str, default="", help="Optional path to save 4-frame skeleton debug PNG")
    ap.add_argument("--savgol-window", type=int, default=7, help="Savitzky-Golay filter window (odd, default: 7)")
    ap.add_argument(
        "--subject",
        choices=("auto", "left", "right", "center", "largest"),
        default="auto",
        help="Target actor selector for multi-person duel footage (default: auto)",
    )
    ap.add_argument("--max-poses", type=int, default=2, help="Max simultaneous people to track (default: 2)")
    return ap.parse_args()


def main() -> None:
    args = parse_args()
    out_path = Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    model_path = Path(args.model)
    ffmpeg_dir = Path(args.ffmpeg_dir)
    debug_strip = Path(args.debug_strip) if args.debug_strip else None

    work_dir = Path(tempfile.mkdtemp(prefix="order66_yt_mocap_"))
    try:
        if args.url:
            source_desc = args.url
            cfr_mp4 = download_and_trim_youtube(
                args.url, args.start, args.duration, args.fps, ffmpeg_dir, work_dir
            )
        else:
            src_vid = Path(args.video).resolve()
            if not src_vid.exists():
                raise FileNotFoundError(f"Local video not found: {src_vid}")
            source_desc = str(src_vid)
            ffmpeg_exe = find_ffmpeg_exe(ffmpeg_dir)
            cfr_mp4 = trim_video_to_cfr(
                src_vid, args.start, args.duration, args.fps, ffmpeg_exe, work_dir / "clip_cfr.mp4"
            )

        data = extract_pose_from_video(
            video_path=cfr_mp4,
            model_path=model_path,
            fps=args.fps,
            savgol_window=args.savgol_window,
            debug_strip_path=debug_strip,
            start_sec=args.start,
            subject=args.subject,
            max_poses=args.max_poses,
        )
        data["source"] = source_desc
        data["start_sec"] = args.start
        data["duration_sec"] = args.duration

        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(data, f, separators=(",", ":"))
        size_kb = out_path.stat().st_size / 1024.0
        print(f"[OUT] Wrote {out_path} ({size_kb:.1f} KB)")

        if args.keep_video:
            kept_mp4 = out_path.with_suffix(".mp4")
            shutil.copy2(cfr_mp4, kept_mp4)
            print(f"[KEEP] Saved normalized clip to {kept_mp4}")
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
