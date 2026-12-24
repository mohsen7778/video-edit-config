import os
import re
import json
import math
import html
import shutil
import subprocess
import cv2
import numpy as np

# ==============================================================================
# EDIT CONTROLS (Tweak these directly on GitHub whenever you want a new cut)
# ==============================================================================
WORK_DIR = "/kaggle/working/tallyman_demo"
REC_DIR = os.path.join(WORK_DIR, "raw_recording_v2")
AUDIO_DIR = os.path.join(WORK_DIR, "audio")
BUILD_DIR = os.path.join(WORK_DIR, "build_v2")

# Output settings (YouTube-optimized H.264 + BT.709 color, single-pass final encode)
OUT_W = 1920
OUT_H = 1080
FPS = 30
CRF = "16"                      # Crisp UI text + clean dark gradients for YouTube
PRESET = "medium"
AUDIO_BITRATE = "256k"
FINAL_FILENAME = "tallyman_demo_1080p.mp4"
EXPORT_SRT = True               # Also save .srt sidecar for native YouTube CC upload
EXPORT_CHAPTERS = True          # Save & print YouTube chapter timestamps
EXPORT_POSTER = True            # Save poster_1080p.png preview frame from scene 1

# Pacing & transitions
HOOK_LEAD_IN_SEC = 0.15         # Tiny visual settle before the first word on intro
SCENE_LEAD_IN_SEC = 0.0         # Continuous flow between scenes (no frozen pause at cuts)
PAD_BETWEEN_SCENES = 0.32       # Natural breath after each content scene's narration
OUTRO_TAIL = 1.40               # Hold end card cleanly so viewers can read the URL
XFADE_SEC = 0.32                # Smooth cross-dissolve inside the floating screen
INTRO_FADE_SEC = 0.45           # Smooth cold-open fade & gentle scale settle on 01_hook

# Camera & Zoom settings
ZOOM_ENABLED = True
ZOOM_RAMP_SEC = 0.85            # Smooth ease-in / ease-out duration
ZOOM_STRENGTH_MULTIPLIER = 1.0  # >1.0 for tighter zoom, <1.0 for subtler zoom
MAX_ZOOM = 1.32                 # Cap zoom so text stays sharp and UI keeps context
ZOOM_MERGE_GAP_SEC = 1.25       # Bridge back-to-back zooms instead of bouncing out/in
CURSOR_TRACKING = False         # Use rock-solid zoom_plan.json coordinates (no click-ripple shake)
MAX_PAN_SPEED_PER_SEC = 0.45    # Hard cap on camera pan speed (fraction of screen/sec)
SHARPEN_STRENGTH = 0.0          # Keep 0.0 to prevent 1px UI line shimmer during zooms
ZOOM_VIGNETTE_STRENGTH = 0.12   # Gentle edge darkening inside stage during zoom-ins (0 to disable)

# Optional: override recorded zoom_plan.json for any specific scene
# Times are in final-video seconds, relative to the scene start
# Example: "01_hook": [{"t_start": 1.4, "t_end": 4.9, "zoom": 1.25, "cx": 0.5, "cy": 0.45}]
SCENE_ZOOM_OVERRIDES = {}

# Studio Stage: recording floats in a rounded glass-bezel window (exact 16:9)
# Persistent across all content scenes so the video feels like one continuous shot
STAGE_W, STAGE_H = 1600, 900
STAGE_X, STAGE_Y = (OUT_W - STAGE_W) // 2, 66
STAGE_RADIUS = 18
SHOW_BG_GRID = True             # Subtle architectural grid matching the outro card
SHOW_AMBIENT_GLOW = True        # Soft top-center brand spotlight behind floating window
SHOW_GLASS_RIM = True           # Crisp 1.5px top-lit rim around the floating window
DITHER_STRENGTH = 0.75          # Prevents 8-bit gradient banding on YouTube compression

# Persistent Chrome (rendered in dedicated top strip & bottom edge, never covering app UI)
SHOW_BRAND_HEADER = True        # Persistent Tallyman mark on top-left across all scenes
CHAPTER_PILLS_ENABLED = True    # Frosted chapter badge on top-right (cross-dissolves in place)
PROGRESS_BAR_ENABLED = True     # Continuous 4px gradient timeline bar along bottom edge
PROGRESS_BAR_HEIGHT = 4

# Clean, editable chapter titles (empty string hides pill for that scene)
SCENE_LABELS = {
    "01_hook": "",
    "02_batch": "Bulk Stock Updates",
    "03_ledger": "Audit History Ledger",
    "04_planner": "Reorder Forecasting",
    "05_filters": "Filters & Quick Search",
    "06_outro": "",
}
CHAPTER_TITLES_FOR_YOUTUBE = {
    "01_hook": "Intro",
    "02_batch": "Bulk Stock Updates",
    "03_ledger": "Audit History Ledger",
    "04_planner": "Reorder Forecasting",
    "05_filters": "Filters & Quick Search",
    "06_outro": "Get Started",
}

# Brand palette (matches outro card for cohesive end-to-end art direction)
BG_COLOR_TOP = (17, 11, 7)       # BGR ~ #070b11
BG_COLOR_BOTTOM = (11, 6, 4)     # BGR ~ #04060b
ACCENT_PRIMARY_HEX = "#2563eb"
ACCENT_SECONDARY_HEX = "#0ea5e9"
ACCENT_LIGHT_HEX = "#38bdf8"

# Captions (centered cleanly inside the 114px bottom dock below the stage)
CAPTIONS_ENABLED = True
CAP_FONT_NAME = "Liberation Sans"  # Auto-falls back to DejaVu Sans if unavailable
CAP_FONT_SIZE = 37
CAP_FONT_SIZE_2LINE = 31
CAP_MAX_CHARS_PER_LINE = 56
CAP_BOLD = 1
CAP_MARGIN_LR = 140
CAP_MARGIN_V_1LINE = 42
CAP_MARGIN_V_2LINE = 24
CAP_PRIMARY_COLOR = "&H00F8FAFC"
CAP_OUTLINE_COLOR = "&H00070B11"
CAP_BACK_COLOR = "&H9904060B"
CAP_OUTLINE_WIDTH = 2
CAP_SHADOW = 1.5
CAP_FADE_MS = 85

# Broadcast Audio Mastering (YouTube target: -14 LUFS integrated, -1.5 dBTP true peak)
AUDIO_CLEANUP_ENABLED = True     # High-pass rumble cut, gentle low-pass & leveling compressor
AUDIO_MASTER_ENABLED = True      # Two-pass EBU R128 loudness normalization
TARGET_LUFS = -14.0
TARGET_TP = -1.5
TARGET_LRA = 11.0

# Optional background music bed with automatic voiceover sidechain ducking
# Leave BG_MUSIC_PATH = "" to skip, or drop bgm.mp3/bgm.wav in AUDIO_DIR
BG_MUSIC_PATH = ""
AUTO_DETECT_BGM = True
BG_MUSIC_VOLUME_DB = -22.0       # Base level before ducking under narration

# Outro card
OUTRO_SCENE_NAME = "06_outro"
OUTRO_ANIMATE = True             # Spring entrance, breathing glow, sheen sweep & gentle drift
OUTRO = {
    "brand_tag": "Built for WooCommerce",
    "title": "Tallyman",
    "subtitle": "Bulk stock updates, audit history, and local reorder forecasting right inside your WordPress admin.",
    "features": [
        "Free on WordPress.org",
        "HPOS Compatible",
        "Zero Tracking",
    ],
    "cta_text": "Try the Live Preview in your browser",
    "cta_url": "wordpress.org/plugins/tallyman",
    "fade_in_sec": 0.45,
    "fade_out_sec": 0.90,
}

SCENE_ORDER = [
    "01_hook",
    "02_batch",
    "03_ledger",
    "04_planner",
    "05_filters",
    "06_outro",
]


# ==============================================================================
# UTILITY HELPERS
# ==============================================================================
def smoothstep(u):
    u = max(0.0, min(1.0, u))
    return u * u * u * (u * (6.0 * u - 15.0) + 10.0)


def ease_out_cubic(u):
    u = max(0.0, min(1.0, u))
    inv = 1.0 - u
    return 1.0 - inv * inv * inv


def hex_to_bgr(hex_color):
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return np.array([b, g, r], dtype=np.float32)


def run_ffmpeg(cmd, desc="FFmpeg"):
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if res.returncode != 0:
        tail = "\n".join(res.stderr.strip().splitlines()[-40:])
        raise RuntimeError(f"{desc} failed (exit {res.returncode}):\n{tail}")
    return res


def escape_ff_filter_path(path):
    return (
        path.replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "\\'")
        .replace("[", "\\[")
        .replace("]", "\\]")
    )


def escape_ass_text(text):
    return (
        text.replace("\\", "\u29f5")
        .replace("{", "\uff5b")
        .replace("}", "\uff5d")
    )


def wrap_caption_text(text, max_chars=CAP_MAX_CHARS_PER_LINE):
    clean = re.sub(r"\s+", " ", text.replace("\n", " ")).strip()
    if len(clean) <= max_chars or " " not in clean:
        return clean, 1

    mid = len(clean) / 2.0
    words = clean.split(" ")
    best_idx = None
    best_score = float("inf")
    cur_len = 0
    for i in range(len(words) - 1):
        cur_len += len(words[i]) + (1 if i > 0 else 0)
        rem_len = len(clean) - cur_len - 1
        overflow = max(0, cur_len - max_chars) + max(0, rem_len - max_chars)
        score = abs(cur_len - mid) + overflow * 3.0
        if score < best_score:
            best_score = score
            best_idx = i + 1

    if best_idx is None:
        return clean, 1
    line1 = " ".join(words[:best_idx])
    line2 = " ".join(words[best_idx:])
    return f"{line1}\\N{line2}", 2


def fmt_ass_time(sec):
    sec = max(0.0, float(sec))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def fmt_srt_time(sec):
    sec = max(0.0, float(sec))
    ms_total = int(round(sec * 1000))
    h = ms_total // 3600000
    m = (ms_total % 3600000) // 60000
    s = (ms_total % 60000) // 1000
    ms = ms_total % 1000
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def fmt_yt_time(sec):
    sec = max(0, int(round(sec)))
    m, s = divmod(sec, 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def resolve_caption_font():
    preferred = [CAP_FONT_NAME, "Inter", "Liberation Sans", "Roboto", "DejaVu Sans"]
    if shutil.which("fc-list") is None:
        return CAP_FONT_NAME
    try:
        out = subprocess.run(
            ["fc-list", ":", "family"],
            capture_output=True, text=True, check=False,
        ).stdout
        installed = {
            line.split(",")[0].strip().lower(): line.split(",")[0].strip()
            for line in out.splitlines() if line.strip()
        }
        for name in preferred:
            if name.lower() in installed:
                return installed[name.lower()]
    except Exception:
        pass
    return "DejaVu Sans"


def probe_duration(path):
    res = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", path],
        capture_output=True, text=True, check=True,
    )
    return float(res.stdout.strip())


def find_bgm_path():
    if BG_MUSIC_PATH and os.path.isfile(BG_MUSIC_PATH):
        return BG_MUSIC_PATH
    if AUTO_DETECT_BGM:
        for base in (AUDIO_DIR, WORK_DIR):
            for fname in ("bgm.wav", "bgm.mp3", "bgm.m4a", "bgm.ogg", "music.mp3", "music.wav"):
                cand = os.path.join(base, fname)
                if os.path.isfile(cand):
                    return cand
    return None


def bt709_encode_flags(crf, preset=PRESET, final=False):
    flags = [
        "-c:v", "libx264",
        "-profile:v", "high",
        "-level:v", "4.1",
        "-preset", preset,
        "-crf", str(crf),
        "-pix_fmt", "yuv420p",
        "-colorspace", "bt709",
        "-color_primaries", "bt709",
        "-color_trc", "bt709",
        "-color_range", "tv",
    ]
    if final:
        flags.extend([
            "-bf", "2",
            "-g", str(FPS),
            "-keyint_min", str(max(1, FPS // 2)),
            "-aq-mode", "3",
            "-deblock", "-1,-1",
        ])
    return flags


def detect_active_box(raw_video, start_sec, rec_dur=3.0):
    cap = cv2.VideoCapture(raw_video)
    offsets = [0.4, min(1.2, rec_dur * 0.45), min(2.2, rec_dur * 0.75)]
    boxes = []
    frame_w, frame_h = 0, 0

    for off in offsets:
        t_sec = start_sec + max(0.05, min(off, max(0.1, rec_dur - 0.1)))
        cap.set(cv2.CAP_PROP_POS_MSEC, int(t_sec * 1000))
        ret, sample = cap.read()
        if not ret or sample is None:
            continue
        frame_h, frame_w = sample.shape[:2]

        # Use median of bottom-right 20x20 patch to ignore VP9 compression noise
        pad_color = np.median(sample[-20:, -20:], axis=(0, 1)).astype(np.int16)
        diff = np.abs(sample.astype(np.int16) - pad_color).sum(axis=2) > 12

        # Require >=0.5% of pixels in a row/col to differ from padding (preserves dark sidebars, ignores speckles)
        active_cols = np.where(diff.mean(axis=0) > 0.005)[0]
        active_rows = np.where(diff.mean(axis=1) > 0.005)[0]
        if active_cols.size >= 32 and active_rows.size >= 32:
            boxes.append((
                int(active_cols[0]),
                int(active_rows[0]),
                int(active_cols[-1]) + 1,
                int(active_rows[-1]) + 1,
            ))

    cap.release()
    if frame_w == 0 or frame_h == 0:
        raise RuntimeError(f"Could not read sample frame from {raw_video}")

    if boxes:
        ax0 = int(round(float(np.median([b[0] for b in boxes]))))
        ay0 = int(round(float(np.median([b[1] for b in boxes]))))
        ax1 = int(round(float(np.median([b[2] for b in boxes]))))
        ay1 = int(round(float(np.median([b[3] for b in boxes]))))
    else:
        ax0, ay0, ax1, ay1 = 0, 0, frame_w, frame_h

    if ax0 <= 12:
        ax0 = 0
    if ay0 <= 12:
        ay0 = 0
    active_w = max(64, ax1 - ax0)
    active_h = max(64, ay1 - ay0)

    for target_w, target_h in ((1280, 720), (1920, 1080), (2560, 1440)):
        if abs(active_w - target_w) <= 12 and abs(active_h - target_h) <= 12:
            active_w, active_h = target_w, target_h
            break

    active_w = min(active_w, frame_w - ax0)
    active_h = min(active_h, frame_h - ay0)
    print(f"Detected active content box: {active_w}x{active_h} at ({ax0},{ay0}) (out of {frame_w}x{frame_h})", flush=True)
    return ax0, ay0, active_w, active_h


# ==============================================================================
# PLAYWRIGHT ASSET RENDERER (Outro layers + persistent brand + chapter pills)
# ==============================================================================
def _build_outro_html(transparent_card=False):
    features_html = "\n".join(
        f'''      <div class="feat">
        <span class="feat-icon">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"></polyline></svg>
        </span>
        {html.escape(str(feat))}
      </div>'''
        for feat in OUTRO["features"]
    )

    bg_css = "background: transparent;" if transparent_card else "background: #04060b;"
    bg_layers = "" if transparent_card else """  <div class="bg-base"></div>
  <div class="bg-grid"></div>
  <div class="glow"></div>
  <div class="vignette"></div>"""

    card_html = f"""  <div class="card-shell">
    <div class="card">
      <div class="card-top-line"></div>
      <div class="brand-row">
        <div class="logo-box">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#ffffff" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">
            <rect x="3" y="3" width="7" height="7" rx="1.5"></rect>
            <rect x="14" y="3" width="7" height="7" rx="1.5"></rect>
            <rect x="3" y="14" width="7" height="7" rx="1.5"></rect>
            <path d="M14 17.5h7"></path>
            <path d="M17.5 14v7"></path>
          </svg>
        </div>
        <span class="brand-tag">{html.escape(OUTRO["brand_tag"])}</span>
      </div>
      <h1>{html.escape(OUTRO["title"])}</h1>
      <p class="subtitle">{html.escape(OUTRO["subtitle"])}</p>
      <div class="features">
{features_html}
      </div>
      <div class="cta-wrap">
        <span>{html.escape(OUTRO["cta_text"])}</span>
        <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><line x1="5" y1="12" x2="19" y2="12"></line><polyline points="12 5 19 12 12 19"></polyline></svg>
      </div>
      <div class="cta-url">{html.escape(OUTRO["cta_url"])}</div>
    </div>
  </div>"""

    return f"""<!doctype html>
<html>
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {OUT_W}px; height: {OUT_H}px; overflow: hidden;
    {bg_css} color: #f8fafc;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Inter", Roboto, "Liberation Sans", "DejaVu Sans", sans-serif;
    display: flex; align-items: center; justify-content: center; position: relative;
  }}
  .bg-base {{
    position: absolute; inset: 0;
    background: linear-gradient(180deg, #070b11 0%, #05080f 55%, #04060b 100%);
  }}
  .bg-grid {{
    position: absolute; inset: 0;
    background-image:
      linear-gradient(rgba(148,163,184,0.045) 1px, transparent 1px),
      linear-gradient(90deg, rgba(148,163,184,0.045) 1px, transparent 1px);
    background-size: 64px 64px;
    mask-image: radial-gradient(circle at 50% 44%, black 22%, transparent 76%);
  }}
  .glow {{
    position: absolute; width: 64%; height: 60%; top: 8%; left: 18%;
    background: radial-gradient(ellipse at center, rgba(37, 99, 235, 0.28), rgba(14, 165, 233, 0.09) 46%, transparent 72%);
    filter: blur(28px);
  }}
  .vignette {{
    position: absolute; inset: 0;
    background: radial-gradient(circle at 50% 45%, transparent 45%, rgba(0,0,0,0.55) 100%);
  }}
  .card-shell {{
    position: relative; z-index: 2;
    transform: translateY(-30px);
  }}
  .card {{
    position: relative; width: 1320px; padding: 76px 96px 70px;
    background: linear-gradient(180deg, rgba(17, 25, 42, 0.90) 0%, rgba(9, 13, 23, 0.94) 100%);
    border: 1px solid rgba(255, 255, 255, 0.11);
    border-radius: 34px;
    box-shadow:
      0 42px 110px rgba(0, 0, 0, 0.72),
      0 14px 36px rgba(0, 0, 0, 0.50),
      inset 0 1px 0 rgba(255, 255, 255, 0.14);
    display: flex; flex-direction: column; align-items: center; text-align: center;
    overflow: hidden;
  }}
  .card-top-line {{
    position: absolute; top: 0; left: 18%; right: 18%; height: 2px;
    background: linear-gradient(90deg, transparent 0%, rgba(56, 189, 248, 0.75) 50%, transparent 100%);
  }}
  .brand-row {{
    display: inline-flex; align-items: center; gap: 15px; padding: 9px 22px 9px 13px;
    background: rgba(255, 255, 255, 0.045); border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 999px; margin-bottom: 30px;
  }}
  .logo-box {{
    width: 36px; height: 36px; border-radius: 10px;
    background: linear-gradient(135deg, {ACCENT_PRIMARY_HEX} 0%, {ACCENT_SECONDARY_HEX} 100%);
    display: flex; align-items: center; justify-content: center;
    box-shadow: 0 8px 22px rgba(37, 99, 235, 0.45);
  }}
  .brand-tag {{ font-size: 20px; font-weight: 600; letter-spacing: 0.02em; color: #cbd5e1; }}
  h1 {{
    font-size: 94px; font-weight: 800; letter-spacing: -0.04em; line-height: 1.03;
    background: linear-gradient(180deg, #ffffff 0%, #dbeafe 60%, #94a3b8 100%);
    -webkit-background-clip: text; -webkit-text-fill-color: transparent; margin-bottom: 20px;
  }}
  .subtitle {{
    font-size: 29px; font-weight: 400; color: #94a3b8; line-height: 1.46;
    max-width: 820px; margin-bottom: 44px;
  }}
  .features {{
    display: flex; align-items: center; justify-content: center; gap: 28px;
    margin-bottom: 50px; flex-wrap: nowrap;
  }}
  .feat {{
    display: inline-flex; align-items: center; gap: 11px;
    font-size: 22px; font-weight: 500; color: #e2e8f0;
    padding: 10px 18px; border-radius: 999px;
    background: rgba(255, 255, 255, 0.035);
    border: 1px solid rgba(255, 255, 255, 0.075);
  }}
  .feat-icon {{
    width: 26px; height: 26px; border-radius: 999px;
    background: rgba(56, 189, 248, 0.14); color: {ACCENT_LIGHT_HEX};
    display: inline-flex; align-items: center; justify-content: center;
    flex-shrink: 0;
  }}
  .cta-wrap {{
    display: inline-flex; align-items: center; gap: 16px; padding: 22px 44px;
    background: linear-gradient(180deg, #ffffff 0%, #e2e8f0 100%);
    color: #090d16; border-radius: 16px;
    font-size: 26px; font-weight: 700; letter-spacing: -0.01em;
    box-shadow: 0 20px 48px rgba(37, 99, 235, 0.22), 0 8px 20px rgba(0, 0, 0, 0.35);
  }}
  .cta-url {{
    margin-top: 22px; font-size: 21px; font-weight: 500;
    color: #7dd3fc; opacity: 0.85; letter-spacing: 0.02em;
  }}
</style>
</head>
<body>
{bg_layers}
{card_html if transparent_card or not OUTRO_ANIMATE else ""}
</body>
</html>
"""


def _build_brand_bar_html():
    return f"""<!doctype html>
<html>
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {OUT_W}px; height: {STAGE_Y}px; overflow: hidden;
    background: transparent;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Inter", Roboto, "Liberation Sans", "DejaVu Sans", sans-serif;
  }}
  .brand {{
    position: absolute; left: {STAGE_X}px; top: 0; bottom: 0;
    display: inline-flex; align-items: center; gap: 10px;
  }}
  .logo-dot {{
    width: 24px; height: 24px; border-radius: 7px;
    background: linear-gradient(135deg, {ACCENT_PRIMARY_HEX} 0%, {ACCENT_SECONDARY_HEX} 100%);
    display: flex; align-items: center; justify-content: center;
    box-shadow: 0 3px 12px rgba(37, 99, 235, 0.45);
  }}
  .brand-name {{
    font-size: 18px; font-weight: 700; letter-spacing: -0.01em; color: rgba(241, 245, 249, 0.90);
  }}
</style>
</head>
<body>
  <div class="brand">
    <div class="logo-dot">
      <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="#ffffff" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round">
        <rect x="3" y="3" width="7" height="7" rx="1.5"></rect>
        <rect x="14" y="3" width="7" height="7" rx="1.5"></rect>
        <rect x="3" y="14" width="7" height="7" rx="1.5"></rect>
        <path d="M14 17.5h7"></path>
        <path d="M17.5 14v7"></path>
      </svg>
    </div>
    <span class="brand-name">{html.escape(OUTRO["title"])}</span>
  </div>
</body>
</html>
"""


def _build_pill_html(chapter_num, label):
    return f"""<!doctype html>
<html>
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {OUT_W}px; height: {STAGE_Y}px; overflow: hidden;
    background: transparent;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Inter", Roboto, "Liberation Sans", "DejaVu Sans", sans-serif;
  }}
  .wrap {{
    position: absolute; right: {OUT_W - STAGE_X - STAGE_W}px; top: 0; bottom: 0;
    display: flex; align-items: center; justify-content: flex-end;
  }}
  .pill {{
    display: inline-flex; align-items: center; gap: 10px;
    padding: 7px 17px 7px 13px;
    background: rgba(15, 23, 42, 0.78);
    border: 1px solid rgba(148, 163, 184, 0.22);
    border-radius: 999px;
    box-shadow: 0 6px 20px rgba(0, 0, 0, 0.35), inset 0 1px 0 rgba(255, 255, 255, 0.08);
  }}
  .pulse-dot {{
    width: 8px; height: 8px; border-radius: 999px;
    background: {ACCENT_LIGHT_HEX};
    box-shadow: 0 0 10px rgba(56, 189, 248, 0.85);
  }}
  .ch-num {{
    font-size: 14px; font-weight: 700; letter-spacing: 0.06em; color: {ACCENT_LIGHT_HEX};
  }}
  .sep {{ font-size: 15px; color: rgba(148, 163, 184, 0.45); }}
  .ch-label {{
    font-size: 16px; font-weight: 600; letter-spacing: 0.01em; color: rgba(248, 250, 252, 0.92);
  }}
</style>
</head>
<body>
  <div class="wrap">
    <div class="pill">
      <span class="pulse-dot"></span>
      <span class="ch-num">{chapter_num:02d}</span>
      <span class="sep">·</span>
      <span class="ch-label">{html.escape(label)}</span>
    </div>
  </div>
</body>
</html>
"""


def render_playwright_assets(build_dir, content_scenes):
    """Render outro layers + persistent brand bar + per-chapter pills in one Chromium session."""
    outro_bg_path = os.path.join(build_dir, "outro_bg.png")
    outro_card_path = os.path.join(build_dir, "outro_card.png")
    outro_preview_path = os.path.join(build_dir, "outro_1080p.png")

    jobs = []
    bg_html = os.path.join(build_dir, "outro_bg.html")
    with open(bg_html, "w", encoding="utf-8") as f:
        f.write(_build_outro_html(transparent_card=False))
    jobs.append({"html": bg_html, "png": outro_bg_path, "w": OUT_W, "h": OUT_H, "omit_bg": False})

    card_html = os.path.join(build_dir, "outro_card.html")
    with open(card_html, "w", encoding="utf-8") as f:
        f.write(_build_outro_html(transparent_card=True))
    jobs.append({"html": card_html, "png": outro_card_path, "w": OUT_W, "h": OUT_H, "omit_bg": True})

    brand_png = None
    if SHOW_BRAND_HEADER and STAGE_Y >= 42:
        b_html = os.path.join(build_dir, "brand_bar.html")
        brand_png = os.path.join(build_dir, "brand_bar.png")
        with open(b_html, "w", encoding="utf-8") as f:
            f.write(_build_brand_bar_html())
        jobs.append({"html": b_html, "png": brand_png, "w": OUT_W, "h": STAGE_Y, "omit_bg": True})

    pill_paths = {}
    if CHAPTER_PILLS_ENABLED and STAGE_Y >= 42:
        chapter_idx = 0
        for name in content_scenes:
            label = SCENE_LABELS.get(name, "").strip()
            if not label:
                continue
            chapter_idx += 1
            p_html = os.path.join(build_dir, f"pill_{name}.html")
            p_png = os.path.join(build_dir, f"pill_{name}.png")
            with open(p_html, "w", encoding="utf-8") as f:
                f.write(_build_pill_html(chapter_idx, label))
            jobs.append({"html": p_html, "png": p_png, "w": OUT_W, "h": STAGE_Y, "omit_bg": True})
            pill_paths[name] = p_png

    manifest_path = os.path.join(build_dir, "pw_jobs.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(jobs, f)

    render_py = os.path.join(build_dir, "render_assets_pw.py")
    with open(render_py, "w", encoding="utf-8") as f:
        f.write(f"""
import json
from playwright.sync_api import sync_playwright

with open({manifest_path!r}, "r", encoding="utf-8") as f:
    jobs = json.load(f)

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    for job in jobs:
        page = browser.new_page(viewport={{"width": job["w"], "height": job["h"]}})
        page.goto("file://" + job["html"], wait_until="load")
        page.screenshot(path=job["png"], full_page=False, omit_background=job["omit_bg"])
        page.close()
    browser.close()
""")
    subprocess.run(["python3", render_py], check=True)

    bg_img = cv2.imread(outro_bg_path, cv2.IMREAD_COLOR)
    card_rgba = cv2.imread(outro_card_path, cv2.IMREAD_UNCHANGED)
    if bg_img is not None and card_rgba is not None and card_rgba.shape[2] == 4:
        a = card_rgba[:, :, 3:4].astype(np.float32) / 255.0
        comp = bg_img.astype(np.float32) * (1.0 - a) + card_rgba[:, :, :3].astype(np.float32) * a
        cv2.imwrite(outro_preview_path, np.clip(comp, 0, 255).astype(np.uint8))
    elif bg_img is not None:
        cv2.imwrite(outro_preview_path, bg_img)

    print(f"Rendered outro layers, brand bar & {len(pill_paths)} chapter pills", flush=True)
    return outro_bg_path, outro_card_path, outro_preview_path, brand_png, pill_paths


# ==============================================================================
# ANTI-TELEPORT CURSOR TRACKING & CINEMATIC CAMERA
# ==============================================================================
def build_cursor_template():
    scale = 22.0 / 24.0
    pts = np.array([
        [4.0, 3.0],
        [19.0, 12.0],
        [12.2, 13.6],
        [9.4, 20.5],
    ], dtype=np.float32) * scale + 2.0
    pts_i = np.round(pts).astype(np.int32)

    size = 26
    tpl = np.full((size, size), 200, dtype=np.uint8)
    mask = np.zeros((size, size), dtype=np.uint8)

    cv2.polylines(tpl, [pts_i], True, 255, thickness=2, lineType=cv2.LINE_AA)
    cv2.fillPoly(tpl, [pts_i], 24, lineType=cv2.LINE_AA)

    cv2.polylines(mask, [pts_i], True, 255, thickness=2, lineType=cv2.LINE_8)
    cv2.fillPoly(mask, [pts_i], 255)

    tip_x, tip_y = float(pts[0, 0]), float(pts[0, 1])
    return tpl, mask, tip_x, tip_y


def _match_cursor(gray, tpl, mask, x0=0, y0=0, x1=None, y1=None, motion=None):
    h, w = gray.shape
    th, tw = tpl.shape
    x0 = max(0, int(x0))
    y0 = max(0, int(y0))
    x1 = w if x1 is None else min(w, int(x1))
    y1 = h if y1 is None else min(h, int(y1))
    if (x1 - x0) < tw + 2 or (y1 - y0) < th + 2:
        return None

    roi = gray[y0:y1, x0:x1]
    res = cv2.matchTemplate(roi, tpl, cv2.TM_SQDIFF_NORMED, mask=mask)
    score = 1.0 - np.clip(np.nan_to_num(res, nan=1.0, posinf=1.0, neginf=1.0), 0.0, 1.0)

    if motion is not None:
        oy, ox = th // 2, tw // 2
        m_roi = motion[y0 + oy:y0 + oy + score.shape[0], x0 + ox:x0 + ox + score.shape[1]]
        score = score * (m_roi > 0).astype(np.float32)

    _, max_val, _, max_loc = cv2.minMaxLoc(score)
    return float(max_val), float(x0 + max_loc[0]), float(y0 + max_loc[1])


def smooth_1d(arr, sigma_frames):
    if sigma_frames <= 0.5 or len(arr) < 3:
        return arr.copy()
    k = int(round(sigma_frames * 6)) | 1
    k = max(3, min(k, len(arr) if len(arr) % 2 == 1 else len(arr) - 1))
    if k < 3:
        return arr.copy()
    out = cv2.GaussianBlur(
        arr.astype(np.float32).reshape(-1, 1),
        (1, k),
        sigma_frames,
        sigmaY=sigma_frames,
        borderType=cv2.BORDER_REPLICATE,
    )
    return out.reshape(-1)


def track_cursor_in_clip(src_clip, total_frames, active_w, active_h):
    if not CURSOR_TRACKING or total_frames <= 0:
        return None, 0.0

    tpl, mask, tip_x, tip_y = build_cursor_template()
    th, tw = tpl.shape
    cap = cv2.VideoCapture(src_clip)

    raw_pos = [None] * total_frames
    prev_gray = None
    last_xy = None
    first_lock_idx = None
    kernel = np.ones((15, 15), np.uint8)
    cw, ch = active_w, active_h

    for idx in range(total_frames):
        ret, frame = cap.read()
        if not ret:
            if idx > 0:
                raw_pos[idx] = raw_pos[idx - 1]
            continue

        ch = min(active_h, frame.shape[0])
        cw = min(active_w, frame.shape[1])
        gray = cv2.cvtColor(frame[0:ch, 0:cw], cv2.COLOR_BGR2GRAY)
        motion = None
        motion_frac = 0.0
        if prev_gray is not None and prev_gray.shape == gray.shape:
            diff = (cv2.absdiff(gray, prev_gray) > 16).astype(np.uint8)
            if np.any(diff):
                motion_frac = float(np.count_nonzero(diff)) / float(diff.size)
                motion = cv2.dilate(diff, kernel)

        # Page navigation / scroll / modal transition: hold previous lock instead of matching UI icons
        is_page_change = motion_frac > 0.14

        found = None
        if last_xy is not None:
            lx, ly = last_xy
            bx0, by0 = max(0, int(lx) - 4), max(0, int(ly) - 4)
            bx1, by1 = min(cw, int(lx) + tw + 4), min(ch, int(ly) + th + 4)
            box_static = (motion is None) or (not np.any(motion[by0:by1, bx0:bx1]))
            if box_static and prev_gray is not None:
                found = (1.0, lx, ly)
            elif not is_page_change:
                local = _match_cursor(gray, tpl, mask, lx - 160, ly - 160, lx + tw + 160, ly + th + 160)
                if local and local[0] >= 0.74:
                    found = local

        if found is None and motion is not None and not is_page_change:
            glob = _match_cursor(gray, tpl, mask, motion=motion)
            if glob and glob[0] >= 0.80:
                found = glob

        if found is not None:
            _, fx, fy = found
            last_xy = (fx, fy)
            raw_pos[idx] = ((fx + tip_x) / cw, (fy + tip_y) / ch)
            if first_lock_idx is None:
                first_lock_idx = idx

        prev_gray = gray

    cap.release()

    if first_lock_idx is not None and first_lock_idx > 0:
        cap = cv2.VideoCapture(src_clip)
        early_grays = []
        for idx in range(first_lock_idx):
            ret, frame = cap.read()
            if not ret:
                break
            early_grays.append(cv2.cvtColor(frame[0:ch, 0:cw], cv2.COLOR_BGR2GRAY))
        cap.release()

        lx = raw_pos[first_lock_idx][0] * cw - tip_x
        ly = raw_pos[first_lock_idx][1] * ch - tip_y
        for idx in range(len(early_grays) - 1, -1, -1):
            local = _match_cursor(early_grays[idx], tpl, mask, lx - 140, ly - 140, lx + tw + 140, ly + th + 140)
            if local and local[0] >= 0.74:
                _, lx, ly = local
                raw_pos[idx] = ((lx + tip_x) / cw, (ly + tip_y) / ch)

    valid_idx = [i for i, p in enumerate(raw_pos) if p is not None]
    coverage = len(valid_idx) / max(1, total_frames)
    if coverage < 0.25:
        return None, coverage

    # Strict outlier rejection: prevent any teleport across clicks or page changes
    clean_idx = [valid_idx[0]]
    for idx in valid_idx[1:]:
        prev_i = clean_idx[-1]
        dt_frames = max(1, idx - prev_i)
        dist = float(np.hypot(
            raw_pos[idx][0] - raw_pos[prev_i][0],
            raw_pos[idx][1] - raw_pos[prev_i][1],
        ))
        if dist <= min(0.18, 0.035 * dt_frames + 0.025):
            clean_idx.append(idx)

    if len(clean_idx) < 3:
        return None, coverage

    xs = np.interp(np.arange(total_frames), clean_idx, [raw_pos[i][0] for i in clean_idx]).astype(np.float32)
    ys = np.interp(np.arange(total_frames), clean_idx, [raw_pos[i][1] for i in clean_idx]).astype(np.float32)

    if total_frames >= 7:
        pad_x = np.pad(xs, (3, 3), mode="edge")
        pad_y = np.pad(ys, (3, 3), mode="edge")
        xs = np.median(np.lib.stride_tricks.sliding_window_view(pad_x, 7), axis=1).astype(np.float32)
        ys = np.median(np.lib.stride_tricks.sliding_window_view(pad_y, 7), axis=1).astype(np.float32)

    # Pre-smooth cursor path to eliminate 1-2px template-match quantization jitter
    xs = smooth_1d(xs, sigma_frames=0.22 * FPS)
    ys = smooth_1d(ys, sigma_frames=0.22 * FPS)

    return np.stack([xs, ys], axis=1).astype(np.float32), coverage


def build_camera_path(total_frames, events, cursor_track, lead_in_sec=0.0):
    if not ZOOM_ENABLED or not events or total_frames <= 0:
        return (
            np.ones(total_frames, dtype=np.float32),
            np.full(total_frames, 0.5, dtype=np.float32),
            np.full(total_frames, 0.5, dtype=np.float32),
        )

    scene_dur = total_frames / float(FPS)
    sorted_ev = sorted(events, key=lambda e: float(e["t_start"]))

    # Finish zooming out to 1.0x cleanly before the cross-dissolve into the next scene
    safe_end = max(0.5, scene_dur - XFADE_SEC - 0.15)

    groups = []
    for ev in sorted_ev:
        ts = max(0.0, float(ev["t_start"]) + lead_in_sec)
        te = min(safe_end, float(ev["t_end"]) + lead_in_sec)
        if te - ts < 0.35:
            continue
        z_target = 1.0 + (float(ev["zoom"]) - 1.0) * ZOOM_STRENGTH_MULTIPLIER
        z_target = max(1.0, min(MAX_ZOOM, z_target))
        item = {
            "ts": ts,
            "te": te,
            "zoom": z_target,
            "cx": float(np.clip(ev["cx"], 0.0, 1.0)),
            "cy": float(np.clip(ev["cy"], 0.0, 1.0)),
        }
        if groups and (ts - groups[-1][-1]["te"]) <= ZOOM_MERGE_GAP_SEC:
            groups[-1].append(item)
        else:
            groups.append([item])

    if not groups:
        return (
            np.ones(total_frames, dtype=np.float32),
            np.full(total_frames, 0.5, dtype=np.float32),
            np.full(total_frames, 0.5, dtype=np.float32),
        )

    z_arr = np.ones(total_frames, dtype=np.float32)
    fx_arr = np.full(total_frames, 0.5, dtype=np.float32)
    fy_arr = np.full(total_frames, 0.5, dtype=np.float32)

    has_cursor = cursor_track is not None and len(cursor_track) == total_frames
    if has_cursor:
        diffs = np.zeros(total_frames, dtype=np.float32)
        diffs[1:] = np.hypot(
            cursor_track[1:, 0] - cursor_track[:-1, 0],
            cursor_track[1:, 1] - cursor_track[:-1, 1],
        )

    for grp in groups:
        g_start = grp[0]["ts"]
        g_end = grp[-1]["te"]
        g_span = max(0.01, g_end - g_start)
        ramp_in = min(ZOOM_RAMP_SEC, g_span * 0.35)
        ramp_out = min(ZOOM_RAMP_SEC, g_span * 0.35)

        ev_use_cursor = []
        for ev in grp:
            if not has_cursor:
                ev_use_cursor.append(False)
                continue
            i0 = max(0, int((ev["ts"] - 0.5) * FPS))
            i1 = min(total_frames, int(ev["te"] * FPS) + 1)
            ev_use_cursor.append(bool(np.any(diffs[i0:i1] > 0.0022)))

        i_start = max(0, int(g_start * FPS))
        i_end = min(total_frames, int(np.ceil(g_end * FPS)))
        for idx in range(i_start, i_end):
            t = idx / float(FPS)
            if t < g_start + ramp_in:
                env = smoothstep((t - g_start) / max(0.01, ramp_in))
            elif t > g_end - ramp_out:
                env = 1.0 - smoothstep((t - (g_end - ramp_out)) / max(0.01, ramp_out))
            else:
                env = 1.0

            active_k = 0
            for k, ev in enumerate(grp):
                if t >= ev["ts"]:
                    active_k = k
            ev = grp[active_k]
            z_arr[idx] = max(z_arr[idx], 1.0 + (ev["zoom"] - 1.0) * env)

            if ev_use_cursor[active_k]:
                # Blend authored focal point with smooth cursor position so framing stays anchored
                fx_arr[idx] = 0.35 * ev["cx"] + 0.65 * float(cursor_track[idx, 0])
                fy_arr[idx] = 0.35 * ev["cy"] + 0.65 * float(cursor_track[idx, 1])
            else:
                fx_arr[idx] = ev["cx"]
                fy_arr[idx] = ev["cy"]

    # Pre-aim focus during 1.0x gaps with linear interpolation (no sudden step jumps)
    g0_i = max(0, min(total_frames - 1, int(groups[0][0]["ts"] * FPS)))
    fx_arr[:g0_i] = fx_arr[g0_i]
    fy_arr[:g0_i] = fy_arr[g0_i]
    gl_i = max(1, min(total_frames, int(np.ceil(groups[-1][-1]["te"] * FPS))))
    if gl_i < total_frames:
        fx_arr[gl_i:] = fx_arr[gl_i - 1]
        fy_arr[gl_i:] = fy_arr[gl_i - 1]
    for gi in range(len(groups) - 1):
        e_i = max(1, min(total_frames, int(np.ceil(groups[gi][-1]["te"] * FPS))))
        s_i = max(0, min(total_frames - 1, int(groups[gi + 1][0]["ts"] * FPS)))
        if e_i < s_i:
            fx_arr[e_i:s_i] = np.linspace(fx_arr[e_i - 1], fx_arr[s_i], s_i - e_i, dtype=np.float32)
            fy_arr[e_i:s_i] = np.linspace(fy_arr[e_i - 1], fy_arr[s_i], s_i - e_i, dtype=np.float32)

    # Deadzone filter so tiny cursor micro-movements never wobble the frame
    dz_x, dz_y = 0.055, 0.065
    cx_dz = np.empty(total_frames, dtype=np.float32)
    cy_dz = np.empty(total_frames, dtype=np.float32)
    cur_x, cur_y = float(fx_arr[0]), float(fy_arr[0])
    for i in range(total_frames):
        dx = float(fx_arr[i]) - cur_x
        dy = float(fy_arr[i]) - cur_y
        if abs(dx) > dz_x:
            cur_x += dx - np.sign(dx) * dz_x
        if abs(dy) > dz_y:
            cur_y += dy - np.sign(dy) * dz_y
        cx_dz[i] = cur_x
        cy_dz[i] = cur_y

    # Enforce hard pan speed limit so the camera can never whip or teleport
    max_step = MAX_PAN_SPEED_PER_SEC / float(FPS)
    for i in range(1, total_frames):
        dx = float(cx_dz[i] - cx_dz[i - 1])
        dy = float(cy_dz[i] - cy_dz[i - 1])
        step = math.hypot(dx, dy)
        if step > max_step and step > 1e-6:
            scale = max_step / step
            cx_dz[i] = cx_dz[i - 1] + dx * scale
            cy_dz[i] = cy_dz[i - 1] + dy * scale

    z_sm = np.clip(smooth_1d(z_arr, sigma_frames=0.34 * FPS), 1.0, MAX_ZOOM)
    cx_sm = smooth_1d(cx_dz, sigma_frames=0.60 * FPS)
    cy_sm = smooth_1d(cy_dz, sigma_frames=0.60 * FPS)

    # Pre-clamp focus inside zoom-safe bounds BEFORE final smoothing so edge stops are S-curved
    half_inv_z = 0.5 / np.maximum(1.0, z_sm)
    cx_sm = np.clip(cx_sm, half_inv_z, 1.0 - half_inv_z)
    cy_sm = np.clip(cy_sm, half_inv_z, 1.0 - half_inv_z)
    cx_sm = smooth_1d(cx_sm, sigma_frames=0.25 * FPS)
    cy_sm = smooth_1d(cy_sm, sigma_frames=0.25 * FPS)

    return z_sm, np.clip(cx_sm, 0.0, 1.0), np.clip(cy_sm, 0.0, 1.0)


# ==============================================================================
# STUDIO STAGE, EFFECTS & PERSISTENT CHROME
# ==============================================================================
def _make_rounded_mask(h, w, x, y, box_w, box_h, r):
    mask = np.zeros((h, w), np.uint8)
    r = max(1, min(r, box_w // 2, box_h // 2))
    cv2.rectangle(mask, (x + r, y), (x + box_w - r - 1, y + box_h - 1), 255, -1)
    cv2.rectangle(mask, (x, y + r), (x + box_w - 1, y + box_h - r - 1), 255, -1)
    for px in (x + r, x + box_w - r - 1):
        for py in (y + r, y + box_h - r - 1):
            cv2.circle(mask, (px, py), r, 255, -1, cv2.LINE_AA)
    return mask


def build_stage():
    """Precompute the obsidian studio backdrop, subtle grid, spotlight, dual shadow, glass rim & masks."""
    top = np.array(BG_COLOR_TOP, np.float32)
    bottom = np.array(BG_COLOR_BOTTOM, np.float32)
    ramp = np.linspace(0.0, 1.0, OUT_H, dtype=np.float32)[:, None, None]
    bg = np.repeat(top * (1.0 - ramp) + bottom * ramp, OUT_W, axis=1)

    yy, xx = np.mgrid[0:OUT_H, 0:OUT_W].astype(np.float32)

    if SHOW_AMBIENT_GLOW:
        nx = (xx - OUT_W * 0.5) / (OUT_W * 0.44)
        ny = (yy - OUT_H * 0.34) / (OUT_H * 0.46)
        r2 = nx * nx + ny * ny
        blue_glow = np.exp(-r2 * 1.45)[..., None]
        cyan_glow = np.exp(-(((xx - OUT_W * 0.5) / (OUT_W * 0.28)) ** 2 + ((yy - OUT_H * 0.14) / (OUT_H * 0.24)) ** 2) * 1.6)[..., None]
        bg += blue_glow * hex_to_bgr(ACCENT_PRIMARY_HEX) * 0.14
        bg += cyan_glow * hex_to_bgr(ACCENT_SECONDARY_HEX) * 0.08

    if SHOW_BG_GRID:
        step = 64
        gx = ((np.arange(OUT_W) % step) == 0).astype(np.float32)[None, :]
        gy = ((np.arange(OUT_H) % step) == 0).astype(np.float32)[:, None]
        grid = np.maximum(gx, gy)
        rad = np.sqrt(((xx - OUT_W * 0.5) / (OUT_W * 0.48)) ** 2 + ((yy - OUT_H * 0.44) / (OUT_H * 0.52)) ** 2)
        radial_mask = np.clip(1.0 - rad, 0.0, 1.0) ** 1.6
        bg += (grid * radial_mask * 9.0)[..., None]

    x, y, w, h, r = STAGE_X, STAGE_Y, STAGE_W, STAGE_H, STAGE_RADIUS
    mask = _make_rounded_mask(OUT_H, OUT_W, x, y, w, h, r)

    wide_shadow = cv2.GaussianBlur(np.roll(mask, 24, axis=0), (0, 0), 42).astype(np.float32) / 255.0
    wide_shadow[:24, :] = 0.0
    tight_shadow = cv2.GaussianBlur(np.roll(mask, 8, axis=0), (0, 0), 12).astype(np.float32) / 255.0
    tight_shadow[:8, :] = 0.0
    bg *= (1.0 - 0.52 * wide_shadow[..., None]) * (1.0 - 0.34 * tight_shadow[..., None])

    if SHOW_GLASS_RIM:
        outer_mask = _make_rounded_mask(OUT_H, OUT_W, x - 2, y - 2, w + 4, h + 4, r + 2)
        rim = np.clip(outer_mask.astype(np.float32) - mask.astype(np.float32), 0.0, 255.0) / 255.0
        vert = np.clip(1.0 - (yy - y) / float(h), 0.0, 1.0)
        rim_strength = 0.08 + 0.24 * (vert ** 1.8)
        rim_color = np.array([248, 224, 196], dtype=np.float32)
        rim_alpha = (rim * rim_strength)[..., None]
        bg = bg * (1.0 - rim_alpha) + rim_color * rim_alpha

    if DITHER_STRENGTH > 0:
        rng = np.random.default_rng(42)
        bg += rng.uniform(-DITHER_STRENGTH, DITHER_STRENGTH, size=bg.shape).astype(np.float32)

    bg_u8 = np.clip(bg, 0, 255).astype(np.uint8)
    alpha_full = mask[y:y + h, x:x + w]

    cs = r + 3
    corners = [
        (0, 0, cs, cs),
        (0, w - cs, cs, w),
        (h - cs, 0, h, cs),
        (h - cs, w - cs, h, w),
    ]
    corner_alphas = [alpha_full[y0:y1, x0:x1].astype(np.float32)[..., None] / 255.0 for y0, x0, y1, x1 in corners]

    sy, sx = np.mgrid[0:h, 0:w].astype(np.float32)
    vr = np.sqrt(((sx - w * 0.5) / (w * 0.55)) ** 2 + ((sy - h * 0.5) / (h * 0.55)) ** 2)
    vig_map = np.clip((vr - 0.42) / 0.95, 0.0, 1.0) ** 1.7

    return {
        "bg": bg_u8,
        "corners": list(zip(corners, corner_alphas)),
        "cs": cs,
        "vig_map": vig_map[..., None].astype(np.float32),
    }


def composite_stage_view(stage, view):
    out = stage["bg"].copy()
    x, y, w, h = STAGE_X, STAGE_Y, STAGE_W, STAGE_H
    cs = stage["cs"]
    roi = out[y:y + h, x:x + w]

    roi[cs:h - cs, :] = view[cs:h - cs, :]
    roi[:cs, cs:w - cs] = view[:cs, cs:w - cs]
    roi[h - cs:, cs:w - cs] = view[h - cs:, cs:w - cs]
    for (y0, x0, y1, x1), a in stage["corners"]:
        blended = view[y0:y1, x0:x1].astype(np.float32) * a + roi[y0:y1, x0:x1].astype(np.float32) * (1.0 - a)
        roi[y0:y1, x0:x1] = blended.astype(np.uint8)
    return out


def apply_progress_bar(frame, progress, chapter_fracs, opacity=1.0):
    if not PROGRESS_BAR_ENABLED or opacity <= 0.01:
        return
    bh = max(2, PROGRESS_BAR_HEIGHT)
    y0 = OUT_H - bh
    strip = frame[y0:OUT_H, :].astype(np.float32)

    strip = strip * (1.0 - 0.14 * opacity) + 255.0 * (0.14 * opacity)

    fill_w = max(0, min(OUT_W, int(round(OUT_W * max(0.0, min(1.0, progress))))))
    if fill_w > 0:
        xs = np.linspace(0.0, 1.0, OUT_W, dtype=np.float32)[:fill_w, None]
        c0 = hex_to_bgr(ACCENT_PRIMARY_HEX)
        c1 = hex_to_bgr(ACCENT_LIGHT_HEX)
        grad = (c0 * (1.0 - xs) + c1 * xs)[None, :, :]
        strip[:, :fill_w] = strip[:, :fill_w] * (1.0 - opacity) + grad * opacity

        tip_x0 = max(0, fill_w - 6)
        strip[:, tip_x0:fill_w] = np.clip(strip[:, tip_x0:fill_w] + 55.0 * opacity, 0, 255)

    for frac in chapter_fracs:
        tx = int(round(frac * OUT_W))
        if 2 < tx < OUT_W - 2:
            strip[:, tx - 1:tx + 1] *= (1.0 - 0.55 * opacity)

    frame[y0:OUT_H, :] = np.clip(strip, 0, 255).astype(np.uint8)


def load_rgba_overlay(path):
    if not path or not os.path.isfile(path):
        return None
    img = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    if img is None or img.ndim != 3 or img.shape[2] != 4 or img.shape[0] > OUT_H:
        return None
    return (
        img[:, :, :3].astype(np.float32),
        img[:, :, 3:4].astype(np.float32) / 255.0,
        img.shape[0],
    )


def apply_rgba_overlay(frame, overlay, opacity):
    if overlay is None or opacity <= 0.01:
        return
    rgb, alpha, hh = overlay
    a = alpha * opacity
    roi = frame[:hh, :].astype(np.float32)
    frame[:hh, :] = np.clip(roi * (1.0 - a) + rgb * a, 0, 255).astype(np.uint8)


def sample_stage_view(src, z, cx, cy, vig_map):
    """Render a flicker-free, sub-pixel accurate stage view from source frame."""
    sh, sw = src.shape[:2]
    crop_w = sw / z
    crop_h = sh / z
    x0 = max(0.0, min(sw - crop_w, cx * sw - crop_w / 2.0))
    y0 = max(0.0, min(sh - crop_h, cy * sh - crop_h / 2.0))

    sx, sy = STAGE_W / crop_w, STAGE_H / crop_h
    matrix = np.float32([[sx, 0, -x0 * sx], [0, sy, -y0 * sy]])
    # INTER_LINEAR avoids negative-lobe ringing/shimmer on 1px UI lines during slow zooms
    interp = cv2.INTER_AREA if (sx < 0.98 or sy < 0.98) else cv2.INTER_LINEAR
    view = cv2.warpAffine(
        src, matrix, (STAGE_W, STAGE_H),
        flags=interp, borderMode=cv2.BORDER_REPLICATE,
    )

    z_norm = max(0.0, min(1.0, (z - 1.0) / max(0.05, MAX_ZOOM - 1.0)))
    if SHARPEN_STRENGTH > 0.0:
        amt = SHARPEN_STRENGTH * (0.65 + 0.35 * z_norm)
        blurred = cv2.GaussianBlur(view, (0, 0), 1.0)
        view = cv2.addWeighted(view, 1.0 + amt, blurred, -amt, 0)

    if ZOOM_VIGNETTE_STRENGTH > 0.0 and z_norm > 0.02:
        v_str = ZOOM_VIGNETTE_STRENGTH * z_norm
        view = np.clip(view.astype(np.float32) * (1.0 - v_str * vig_map), 0, 255).astype(np.uint8)

    return view


# ==============================================================================
# SCENE STREAM & OUTRO FRAME GENERATORS
# ==============================================================================
class ContentSceneStream:
    """Decodes conformed scene frames lazily with precomputed anti-teleport camera path."""

    def __init__(self, src_clip, events, total_frames, active_w, active_h, lead_in_sec, scene_name):
        self.scene_name = scene_name
        self.total_frames = total_frames
        self.active_w = active_w
        self.active_h = active_h
        self.lead_in_frames = int(round(lead_in_sec * FPS))

        cursor_track, coverage = track_cursor_in_clip(src_clip, total_frames, active_w, active_h)
        if CURSOR_TRACKING:
            status = f"{coverage * 100:.0f}% tracked" if cursor_track is not None else f"fallback ({coverage * 100:.0f}%)"
            print(f"  [{scene_name}] cursor tracking: {status}", flush=True)

        self.z_path, self.cx_path, self.cy_path = build_camera_path(
            total_frames, events, cursor_track, lead_in_sec=lead_in_sec,
        )
        peak_z = float(self.z_path.max()) if len(self.z_path) else 1.0
        print(f"  [{scene_name}] peak zoom: {peak_z:.2f}x", flush=True)

        self.cap = cv2.VideoCapture(src_clip)
        self.last_frame = None
        self.pos = 0

    def next_view(self, vig_map):
        idx = min(self.pos, self.total_frames - 1)
        should_read = (idx >= self.lead_in_frames) or (self.last_frame is None)
        if should_read:
            ret, frame = self.cap.read()
            if ret and frame is not None:
                ch = min(self.active_h, frame.shape[0])
                cw = min(self.active_w, frame.shape[1])
                self.last_frame = frame[0:ch, 0:cw]
        self.pos += 1
        return sample_stage_view(
            self.last_frame,
            float(self.z_path[idx]),
            float(self.cx_path[idx]),
            float(self.cy_path[idx]),
            vig_map,
        )

    def close(self):
        if self.cap is not None:
            self.cap.release()
            self.cap = None


class OutroRenderer:
    """Renders animated studio outro frames on demand (spring settle, breathing glow & card sheen)."""

    def __init__(self, outro_bg_path, outro_card_path, total_frames, actual_dur):
        bg_raw = cv2.imread(outro_bg_path, cv2.IMREAD_COLOR)
        card_rgba = cv2.imread(outro_card_path, cv2.IMREAD_UNCHANGED)
        if bg_raw is None:
            raise RuntimeError(f"Could not read outro background: {outro_bg_path}")

        self.total_frames = total_frames
        self.actual_dur = actual_dur
        self.bg_f = bg_raw.astype(np.float32)

        yy, xx = np.mgrid[0:OUT_H, 0:OUT_W].astype(np.float32)
        self.glow_mask = np.exp(
            -(((xx - OUT_W * 0.5) / (OUT_W * 0.38)) ** 2 + ((yy - OUT_H * 0.38) / (OUT_H * 0.36)) ** 2) * 1.4
        )[..., None].astype(np.float32)
        self.glow_tint = (hex_to_bgr(ACCENT_PRIMARY_HEX) * 0.65 + hex_to_bgr(ACCENT_SECONDARY_HEX) * 0.35)[None, None, :]

        rng = np.random.default_rng(7)
        self.dither = (
            rng.uniform(-DITHER_STRENGTH, DITHER_STRENGTH, size=self.bg_f.shape).astype(np.float32)
            if DITHER_STRENGTH > 0 else 0.0
        )

        self.use_layered = (
            OUTRO_ANIMATE
            and card_rgba is not None
            and card_rgba.ndim == 3
            and card_rgba.shape[2] == 4
        )
        if self.use_layered:
            self.card_bgr = card_rgba[:, :, :3].astype(np.float32)
            self.card_a = card_rgba[:, :, 3:4].astype(np.float32) / 255.0
            self.sweep_coord = (xx / OUT_W) * 0.85 + (yy / OUT_H) * 0.35

    def render_frame(self, local_idx):
        t = local_idx / float(FPS)
        pulse = 0.08 * math.sin(2.0 * math.pi * t / 4.2)
        frame_f = self.bg_f + self.glow_mask * self.glow_tint * (0.04 + pulse * 0.5) + self.dither

        if self.use_layered:
            u_in = ease_out_cubic(min(1.0, t / 0.65))
            drift = 0.014 * (t / max(0.1, self.actual_dur))
            c_scale = 0.948 + 0.052 * u_in + drift
            c_dy = (1.0 - u_in) * 28.0
            c_alpha = min(1.0, t / 0.42)

            m = cv2.getRotationMatrix2D((OUT_W * 0.5, OUT_H * 0.47), 0.0, c_scale)
            m[1, 2] += c_dy

            c_bgr_w = cv2.warpAffine(self.card_bgr, m, (OUT_W, OUT_H), flags=cv2.INTER_LINEAR, borderValue=(0, 0, 0))
            c_a_w = cv2.warpAffine(self.card_a, m, (OUT_W, OUT_H), flags=cv2.INTER_LINEAR, borderValue=0.0)[..., None]

            sheen = 0.0
            if (0.95 <= t <= 2.20) or (self.actual_dur >= 6.5 and 4.7 <= t <= 5.95):
                if t <= 2.20:
                    s_pos = 0.05 + 1.12 * ((t - 0.95) / 1.25)
                    s_gain = 40.0
                else:
                    s_pos = 0.05 + 1.12 * ((t - 4.7) / 1.25)
                    s_gain = 30.0
                band = np.exp(-((self.sweep_coord - s_pos) / 0.075) ** 2)
                card_solid = np.clip((c_a_w - 0.55) / 0.35, 0.0, 1.0)
                sheen = (band[..., None] * s_gain) * card_solid

            eff_a = c_a_w * c_alpha
            frame_f = frame_f * (1.0 - eff_a) + c_bgr_w * eff_a + sheen

        return np.clip(frame_f, 0, 255).astype(np.uint8)


# ==============================================================================
# AUDIO TIMELINE & MASTERING (Zero-clip scene placement + -14 LUFS loudnorm)
# ==============================================================================
def build_mastered_audio(scene_plan, mastered_wav, total_dur):
    """Assemble all scene voiceovers on exact timeline, mix optional BGM with ducking & normalize."""
    ff_cmd = ["ffmpeg", "-y"]
    filters = []
    mix_labels = []

    for idx, info in enumerate(scene_plan):
        wav_path = os.path.join(AUDIO_DIR, f"{info['name']}.wav")
        ff_cmd.extend(["-i", wav_path])
        delay_ms = max(0, int(round((info["global_start"] + info["lead_in"]) * 1000)))
        parts = []
        if AUDIO_CLEANUP_ENABLED:
            parts.extend([
                "highpass=f=75",
                "lowpass=f=15500",
                "acompressor=threshold=-20dB:ratio=2.2:attack=12:release=140:makeup=2dB",
            ])
        parts.extend([
            "aresample=48000",
            "aformat=sample_fmts=fltp:channel_layouts=stereo",
            "afade=t=in:st=0:d=0.010",
            f"afade=t=out:st={max(0.0, info['audio_dur'] - 0.025):.6f}:d=0.025",
        ])
        if delay_ms > 0:
            parts.append(f"adelay={delay_ms}:all=1")
        lbl = f"[a{idx}]"
        filters.append(f"[{idx}:a]" + ",".join(parts) + lbl)
        mix_labels.append(lbl)

    joined_vo_wav = os.path.join(BUILD_DIR, "joined_vo.wav")
    if len(mix_labels) == 1:
        filters.append(f"{mix_labels[0]}apad,atrim=0:{total_dur:.6f}[vo_out]")
    else:
        filters.append(
            f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=longest:dropout_transition=0:normalize=0,"
            f"apad,atrim=0:{total_dur:.6f}[vo_out]"
        )

    ff_cmd.extend([
        "-filter_complex", ";".join(filters),
        "-map", "[vo_out]",
        "-c:a", "pcm_s24le", "-ar", "48000", "-ac", "2",
        joined_vo_wav,
    ])
    run_ffmpeg(ff_cmd, desc="Assemble voiceover timeline")

    bgm_path = find_bgm_path()
    source_for_norm = os.path.join(BUILD_DIR, "audio_pre_norm.wav")

    if bgm_path:
        print(f"Mixing background music with sidechain auto-ducking: {bgm_path}", flush=True)
        fade_out_st = max(0.0, total_dur - 2.0)
        fc = (
            "[0:a]asplit=2[vo_main][vo_sc];"
            f"[1:a]highpass=f=90,lowpass=f=7500,volume={BG_MUSIC_VOLUME_DB:.1f}dB,"
            f"atrim=0:{total_dur:.6f},afade=t=in:st=0:d=1.2,afade=t=out:st={fade_out_st:.3f}:d=2.0[bgm_pre];"
            "[bgm_pre][vo_sc]sidechaincompress=threshold=0.02:ratio=6:attack=40:release=450[bgm_duck];"
            "[vo_main][bgm_duck]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[aout]"
        )
        run_ffmpeg([
            "ffmpeg", "-y",
            "-i", joined_vo_wav,
            "-stream_loop", "-1", "-i", bgm_path,
            "-filter_complex", fc,
            "-map", "[aout]",
            "-c:a", "pcm_s24le", "-ar", "48000", "-ac", "2",
            source_for_norm,
        ], desc="BGM mix + ducking")
    else:
        shutil.copy2(joined_vo_wav, source_for_norm)

    if not AUDIO_MASTER_ENABLED:
        shutil.copy2(source_for_norm, mastered_wav)
        return "raw (mastering disabled)"

    base_ln = f"loudnorm=I={TARGET_LUFS:.1f}:TP={TARGET_TP:.1f}:LRA={TARGET_LRA:.1f}"
    p1 = subprocess.run(
        ["ffmpeg", "-y", "-i", source_for_norm, "-af", f"{base_ln}:print_format=json", "-f", "null", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    matches = re.findall(r"\{[\s\S]*?\}", p1.stderr)
    stats = None
    if matches:
        try:
            cand = json.loads(matches[-1])
            vals = [float(cand[k]) for k in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")]
            if all(math.isfinite(v) for v in vals):
                stats = cand
        except (ValueError, KeyError, json.JSONDecodeError):
            stats = None

    if stats:
        pass2_filter = (
            f"{base_ln}:measured_I={stats['input_i']}:measured_TP={stats['input_tp']}:"
            f"measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}:"
            f"offset={stats['target_offset']}:linear=true:print_format=summary,aresample=48000"
        )
        run_ffmpeg([
            "ffmpeg", "-y", "-i", source_for_norm,
            "-af", pass2_filter,
            "-c:a", "pcm_s24le", "-ar", "48000", "-ac", "2",
            mastered_wav,
        ], desc="Two-pass loudnorm")
        return f"{stats['input_i']} LUFS -> {TARGET_LUFS:.1f} LUFS (TP {TARGET_TP:.1f} dBTP)"

    run_ffmpeg([
        "ffmpeg", "-y", "-i", source_for_norm,
        "-af", f"{base_ln},aresample=48000",
        "-c:a", "pcm_s24le", "-ar", "48000", "-ac", "2",
        mastered_wav,
    ], desc="Single-pass loudnorm")
    return f"single-pass -> {TARGET_LUFS:.1f} LUFS"


# ==============================================================================
# MAIN UNIFIED PIPELINE
# ==============================================================================
def main():
    os.makedirs(BUILD_DIR, exist_ok=True)
    raw_video = os.path.join(REC_DIR, "demo_raw_1440p.webm")

    with open(os.path.join(REC_DIR, "scene_marks.json"), "r", encoding="utf-8") as f:
        marks = json.load(f)
    with open(os.path.join(REC_DIR, "zoom_plan.json"), "r", encoding="utf-8") as f:
        zoom_plan = json.load(f)
    with open(os.path.join(AUDIO_DIR, "timings.json"), "r", encoding="utf-8") as f:
        timings = json.load(f)

    first_scene = SCENE_ORDER[0]
    ax0, ay0, active_w, active_h = detect_active_box(
        raw_video,
        float(marks[first_scene]["start"]),
        float(marks[first_scene].get("recorded_dur", 3.0)),
    )

    content_scenes = [name for name in SCENE_ORDER if name != OUTRO_SCENE_NAME]
    outro_bg_path, outro_card_path, outro_preview_path, brand_png, pill_paths = render_playwright_assets(
        BUILD_DIR, content_scenes,
    )
    stage = build_stage()
    brand_overlay = load_rgba_overlay(brand_png)
    pill_overlays = {name: load_rgba_overlay(p) for name, p in pill_paths.items()}

    # Pre-compute frame-exact global timeline
    xfade_frames = int(round(XFADE_SEC * FPS)) if XFADE_SEC > 0 else 0
    scene_plan = []
    chapter_starts = []
    cursor_frames = 0

    for idx, name in enumerate(SCENE_ORDER):
        is_first = (idx == 0)
        is_last = (idx == len(SCENE_ORDER) - 1)
        audio_dur = float(timings[name]["duration"])
        lead_in = HOOK_LEAD_IN_SEC if is_first else SCENE_LEAD_IN_SEC
        tail = OUTRO_TAIL if name == OUTRO_SCENE_NAME else PAD_BETWEEN_SCENES

        slot_frames = max(1, int(round((lead_in + audio_dur + tail) * FPS)))
        extra_tail_frames = 0 if is_last else xfade_frames
        total_scene_frames = slot_frames + extra_tail_frames

        global_start_frame = cursor_frames
        global_start = global_start_frame / float(FPS)
        slot_dur = slot_frames / float(FPS)

        chapter_starts.append((global_start, name))
        scene_plan.append({
            "name": name,
            "idx": idx,
            "is_first": is_first,
            "is_last": is_last,
            "audio_dur": audio_dur,
            "lead_in": lead_in,
            "slot_frames": slot_frames,
            "total_frames": total_scene_frames,
            "slot_dur": slot_dur,
            "actual_dur": total_scene_frames / float(FPS),
            "global_start": global_start,
            "start_frame": global_start_frame,
            "end_frame": global_start_frame + slot_frames,
        })
        cursor_frames += slot_frames

    total_frames = max(1, cursor_frames)
    total_timeline = total_frames / float(FPS)
    chapter_fracs = [start / total_timeline for start, _ in chapter_starts[1:]]

    # Collect captions & conform raw content clips to visually lossless constant-FPS intermediates
    ass_events = []
    srt_events = []
    content_streams = {}
    outro_renderer = None

    for info in scene_plan:
        name = info["name"]
        for cap in timings[name]["captions"]:
            t0 = info["global_start"] + info["lead_in"] + float(cap["start"])
            t1 = info["global_start"] + info["lead_in"] + float(cap["end"])
            raw_txt = cap["text"].replace("\n", " ").strip()
            if raw_txt:
                ass_events.append((t0, t1, raw_txt))
                srt_events.append((t0, t1, raw_txt))

        if name != OUTRO_SCENE_NAME:
            m = marks[name]
            rec_dur = float(m["recorded_dur"])
            pts_factor = min(1.08, max(0.55, (info["slot_dur"] - info["lead_in"]) / max(0.1, rec_dur)))

            conformed = os.path.join(BUILD_DIR, f"conformed_{name}.mkv")
            run_ffmpeg([
                "ffmpeg", "-y",
                "-ss", f"{float(m['start']):.3f}",
                "-t", f"{rec_dur:.3f}",
                "-i", raw_video,
                "-an",
                "-vf", (
                    f"crop={active_w}:{active_h}:{ax0}:{ay0},"
                    f"setpts={pts_factor:.6f}*PTS,"
                    f"tpad=stop_mode=clone:stop_duration={info['actual_dur'] + 0.5:.3f},"
                    f"fps={FPS},format=bgr24"
                ),
                "-t", f"{info['actual_dur']:.6f}",
                "-c:v", "libx264rgb", "-preset", "ultrafast", "-crf", "4",
                conformed,
            ], desc=f"Conform {name}")

            events = SCENE_ZOOM_OVERRIDES[name] if name in SCENE_ZOOM_OVERRIDES else zoom_plan.get(name, [])
            content_streams[name] = ContentSceneStream(
                conformed, events, info["total_frames"], active_w, active_h,
                lead_in_sec=info["lead_in"], scene_name=name,
            )
        else:
            outro_renderer = OutroRenderer(
                outro_bg_path, outro_card_path, info["total_frames"], info["actual_dur"],
            )

        print(f"Prepared {name}: {info['slot_dur']:.2f}s (cumulative: {info['global_start'] + info['slot_dur']:.2f}s)", flush=True)

    # Assemble & master complete audio track first so final encode is ONE single H.264 pass
    mastered_wav = os.path.join(BUILD_DIR, "mastered_audio.wav")
    loudness_summary = build_mastered_audio(scene_plan, mastered_wav, total_timeline)
    print(f"Audio master: {loudness_summary}", flush=True)

    # Generate ASS & SRT captions
    final_path = os.path.join(WORK_DIR, FINAL_FILENAME)
    base_stem = os.path.splitext(FINAL_FILENAME)[0]
    ass_path = None
    if CAPTIONS_ENABLED and ass_events:
        cap_font = resolve_caption_font()
        ass_path = os.path.join(BUILD_DIR, "captions_1080p.ass")
        ass_header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {OUT_W}
PlayResY: {OUT_H}
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{cap_font},{CAP_FONT_SIZE},{CAP_PRIMARY_COLOR},&H000000FF,{CAP_OUTLINE_COLOR},{CAP_BACK_COLOR},{CAP_BOLD},0,0,0,100,100,0.4,0,1,{CAP_OUTLINE_WIDTH},{CAP_SHADOW},2,{CAP_MARGIN_LR},{CAP_MARGIN_LR},{CAP_MARGIN_V_1LINE},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
        with open(ass_path, "w", encoding="utf-8") as f:
            f.write(ass_header)
            for t0, t1, txt in ass_events:
                wrapped, n_lines = wrap_caption_text(txt)
                safe_txt = escape_ass_text(wrapped.replace("\\N", "\n")).replace("\n", "\\N")
                if n_lines >= 2:
                    margin_v = CAP_MARGIN_V_2LINE
                    tags = f"{{\\fad({CAP_FADE_MS},{CAP_FADE_MS})\\fs{CAP_FONT_SIZE_2LINE}}}"
                else:
                    margin_v = CAP_MARGIN_V_1LINE
                    tags = f"{{\\fad({CAP_FADE_MS},{CAP_FADE_MS})}}"
                f.write(f"Dialogue: 0,{fmt_ass_time(t0)},{fmt_ass_time(t1)},Default,,0,0,{margin_v},,{tags}{safe_txt}\n")

    # Launch SINGLE-PASS final YouTube encode
    vf_parts = ["scale=out_color_matrix=bt709:out_range=tv"]
    if ass_path:
        vf_parts.append(f"ass={escape_ff_filter_path(ass_path)}")
    vf_parts.append("format=yuv420p")

    final_cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-pix_fmt", "bgr24", "-s", f"{OUT_W}x{OUT_H}", "-r", str(FPS),
        "-i", "-",
        "-i", mastered_wav,
        "-map", "0:v:0", "-map", "1:a:0",
        "-vf", ",".join(vf_parts),
        "-t", f"{total_timeline:.6f}",
        *bt709_encode_flags(crf=CRF, preset=PRESET, final=True),
        "-c:a", "aac", "-b:a", AUDIO_BITRATE, "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart",
        final_path,
    ]
    proc = subprocess.Popen(final_cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    obs_bg = np.array(BG_COLOR_BOTTOM, dtype=np.float32)
    poster_path = os.path.join(WORK_DIR, "poster_1080p.png") if EXPORT_POSTER else None
    poster_frame = min(total_frames - 1, int(round(0.65 * FPS))) if poster_path else -1
    outro_info = next((s for s in scene_plan if s["name"] == OUTRO_SCENE_NAME), None)
    fade_out_sec = max(0.1, float(OUTRO["fade_out_sec"]))
    fade_out_start = max(0.0, total_timeline - fade_out_sec)

    try:
        for gf in range(total_frames):
            t = gf / float(FPS)

            # Determine active primary scene and optional overlapping next scene
            cur_idx = len(scene_plan) - 1
            for s_idx, info in enumerate(scene_plan):
                if gf < info["end_frame"]:
                    cur_idx = s_idx
                    break

            cur_info = scene_plan[cur_idx]
            next_info = scene_plan[cur_idx + 1] if (cur_idx + 1 < len(scene_plan)) else None

            in_xfade = False
            xf_u = 0.0
            if next_info is not None and xfade_frames > 0:
                xf_start = cur_info["end_frame"] - xfade_frames
                if gf >= xf_start:
                    in_xfade = True
                    xf_u = smoothstep((gf - xf_start + 1) / float(xfade_frames + 1))

            # Render content or outro cleanly
            if cur_info["name"] != OUTRO_SCENE_NAME:
                cur_view = content_streams[cur_info["name"]].next_view(stage["vig_map"])

                if in_xfade and next_info["name"] != OUTRO_SCENE_NAME:
                    nxt_view = content_streams[next_info["name"]].next_view(stage["vig_map"])
                    blended_view = np.clip(
                        cur_view.astype(np.float32) * (1.0 - xf_u) + nxt_view.astype(np.float32) * xf_u,
                        0, 255,
                    ).astype(np.uint8)
                    frame = composite_stage_view(stage, blended_view)
                else:
                    frame = composite_stage_view(stage, cur_view)

                # Persistent Tallyman brand bar (fades in once on cold open, stays rock-solid until outro)
                if brand_overlay is not None:
                    b_op = smoothstep(t / INTRO_FADE_SEC) if (INTRO_FADE_SEC > 0 and t < INTRO_FADE_SEC) else 1.0
                    if in_xfade and next_info["name"] == OUTRO_SCENE_NAME:
                        b_op *= (1.0 - xf_u)
                    apply_rgba_overlay(frame, brand_overlay, b_op)

                # Chapter pill cross-dissolves directly in place without blinking out between scenes
                cur_pill = pill_overlays.get(cur_info["name"])
                if in_xfade:
                    nxt_pill = pill_overlays.get(next_info["name"])
                    if cur_pill is not None:
                        apply_rgba_overlay(frame, cur_pill, 1.0 - xf_u)
                    if nxt_pill is not None:
                        apply_rgba_overlay(frame, nxt_pill, xf_u)
                else:
                    if cur_pill is not None:
                        p_op = smoothstep(t / INTRO_FADE_SEC) if (cur_info["is_first"] and INTRO_FADE_SEC > 0 and t < INTRO_FADE_SEC) else 1.0
                        apply_rgba_overlay(frame, cur_pill, p_op)

                # Cold-open settle on frame 0..INTRO_FADE_SEC
                if INTRO_FADE_SEC > 0 and t < INTRO_FADE_SEC:
                    u = ease_out_cubic(t / INTRO_FADE_SEC)
                    s_in = 0.976 + 0.024 * u
                    m_in = cv2.getRotationMatrix2D((OUT_W * 0.5, OUT_H * 0.5), 0.0, s_in)
                    frame = cv2.warpAffine(
                        frame, m_in, (OUT_W, OUT_H), flags=cv2.INTER_LINEAR,
                        borderValue=tuple(int(c) for c in BG_COLOR_BOTTOM),
                    )
                    frame = np.clip(obs_bg * (1.0 - u) + frame.astype(np.float32) * u, 0, 255).astype(np.uint8)

                # Smoothly dissolve full stage into animated outro at the final content->outro boundary
                if in_xfade and next_info["name"] == OUTRO_SCENE_NAME and outro_renderer is not None:
                    outro_local_idx = gf - (cur_info["end_frame"] - xfade_frames)
                    outro_frame = outro_renderer.render_frame(outro_local_idx)
                    frame = np.clip(
                        frame.astype(np.float32) * (1.0 - xf_u) + outro_frame.astype(np.float32) * xf_u,
                        0, 255,
                    ).astype(np.uint8)
            else:
                outro_local_idx = gf - (outro_info["start_frame"] - xfade_frames)
                frame = outro_renderer.render_frame(outro_local_idx)

            # Continuous global progress bar + final outro fade-out
            bar_op = 1.0
            if INTRO_FADE_SEC > 0 and t < INTRO_FADE_SEC:
                bar_op = smoothstep(t / INTRO_FADE_SEC)
            elif t > fade_out_start:
                bar_op = 1.0 - smoothstep((t - fade_out_start) / fade_out_sec)

            apply_progress_bar(frame, (gf + 1) / float(total_frames), chapter_fracs, opacity=bar_op)

            if t > fade_out_start:
                out_fade = 1.0 - smoothstep((t - fade_out_start) / fade_out_sec)
                frame = np.clip(obs_bg * (1.0 - out_fade) + frame.astype(np.float32) * out_fade, 0, 255).astype(np.uint8)

            if poster_path and gf == poster_frame:
                cv2.imwrite(poster_path, frame)

            proc.stdin.write(frame.tobytes())
    finally:
        for stream in content_streams.values():
            stream.close()
        if proc.stdin:
            proc.stdin.close()

    stderr_out = proc.stderr.read().decode("utf-8", errors="replace")
    if proc.wait() != 0:
        tail = "\n".join(stderr_out.strip().splitlines()[-40:])
        raise RuntimeError(f"Final unified encode failed:\n{tail}")

    # Export sidecar .srt & YouTube chapters
    srt_path = None
    if EXPORT_SRT and srt_events:
        srt_path = os.path.join(WORK_DIR, f"{base_stem}.srt")
        with open(srt_path, "w", encoding="utf-8") as f:
            for idx, (t0, t1, txt) in enumerate(srt_events, start=1):
                wrapped, _ = wrap_caption_text(txt)
                srt_txt = wrapped.replace("\\N", "\n")
                f.write(f"{idx}\n{fmt_srt_time(t0)} --> {fmt_srt_time(t1)}\n{srt_txt}\n\n")

    chapters_lines = []
    if EXPORT_CHAPTERS:
        for start, name in chapter_starts:
            title = CHAPTER_TITLES_FOR_YOUTUBE.get(name) or SCENE_LABELS.get(name) or name
            chapters_lines.append(f"{fmt_yt_time(start)} {title}")
        chapters_path = os.path.join(WORK_DIR, f"{base_stem}_chapters.txt")
        with open(chapters_path, "w", encoding="utf-8") as f:
            f.write("\n".join(chapters_lines) + "\n")

    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,r_frame_rate,codec_name,color_space:format=duration",
         "-of", "default=noprint_wrappers=1", final_path],
        capture_output=True, text=True,
    )
    size_mb = os.path.getsize(final_path) / (1024 * 1024)
    print(f"\nDONE! Final video: {final_path}")
    print(probe.stdout.strip())
    print(f"Audio: {loudness_summary} | AAC {AUDIO_BITRATE} 48kHz stereo")
    print(f"Size: {size_mb:.2f} MB")
    if srt_path:
        print(f"Subtitles: {srt_path}")
    if poster_path and os.path.isfile(poster_path):
        print(f"Poster preview: {poster_path}")
    if os.path.isfile(outro_preview_path):
        print(f"Outro preview: {outro_preview_path}")
    if chapters_lines:
        print("\nYouTube Chapters:\n" + "\n".join(chapters_lines))


if __name__ == "__main__":
    main()
