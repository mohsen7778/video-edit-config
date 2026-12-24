import os
import json
import html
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

# Output settings
OUT_W = 1920
OUT_H = 1080
FPS = 30
CRF = "18"
PRESET = "medium"
FINAL_FILENAME = "tallyman_demo_1080p.mp4"

# Pacing
PAD_BETWEEN_SCENES = 0.35
OUTRO_TAIL = 1.20
XFADE_SEC = 0.40                # Smooth cross-dissolve between scenes

# Camera & Zoom settings
ZOOM_ENABLED = True
ZOOM_RAMP_SEC = 0.85            # Smooth ease-in / ease-out duration
ZOOM_STRENGTH_MULTIPLIER = 1.0  # >1.0 for tighter zoom, <1.0 for subtler zoom
MAX_ZOOM = 1.32                 # Cap zoom so text stays sharp and UI keeps context
ZOOM_MERGE_GAP_SEC = 1.20       # Bridge back-to-back zooms instead of bouncing out/in
CURSOR_TRACKING = True          # Track real cursor in footage so it never leaves frame

# Optional: override recorded zoom_plan.json for any specific scene
# Times are in final-video seconds, relative to the scene start
# Example: "01_hook": [{"t_start": 1.4, "t_end": 4.9, "zoom": 1.25, "cx": 0.5, "cy": 0.45}]
SCENE_ZOOM_OVERRIDES = {}

# Captions
CAPTIONS_ENABLED = True
CAP_FONT_NAME = "DejaVu Sans"
CAP_FONT_SIZE = 40
CAP_BOLD = 1
CAP_MARGIN_LR = 120
CAP_MARGIN_V = 34
CAP_PRIMARY_COLOR = "&H00FFFFFF"
CAP_OUTLINE_COLOR = "&H0007090F"
CAP_BACK_COLOR = "&H8C07090F"
CAP_OUTLINE_WIDTH = 2

# Stage: the recording floats in a rounded window, captions sit below it
STAGE_W, STAGE_H = 1664, 936
STAGE_X, STAGE_Y = (OUT_W - STAGE_W) // 2, 36
STAGE_RADIUS = 18

# Outro card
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
    "fade_out_sec": 0.85,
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
# HELPER FUNCTIONS
# ==============================================================================
def smoothstep(u):
    u = max(0.0, min(1.0, u))
    return u * u * u * (u * (6.0 * u - 15.0) + 10.0)


def fmt_ass_time(sec):
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def detect_active_box(raw_video, sample_sec):
    cap = cv2.VideoCapture(raw_video)
    cap.set(cv2.CAP_PROP_POS_MSEC, int(sample_sec * 1000))
    ret, sample = cap.read()
    cap.release()
    if not ret:
        raise RuntimeError(f"Could not read sample frame from {raw_video}")

    pad_color = sample[-10, -10].astype(np.int16)
    diff = np.abs(sample.astype(np.int16) - pad_color).sum(axis=2)
    ys, xs = np.where(diff > 12)
    active_w = int(xs.max()) + 1
    active_h = int(ys.max()) + 1

    # Snap to clean 1280x720 if within a few pixels
    if abs(active_w - 1280) <= 8:
        active_w = 1280
    if abs(active_h - 720) <= 8:
        active_h = 720

    print(f"Detected active content box: {active_w}x{active_h} (out of {sample.shape[1]}x{sample.shape[0]})", flush=True)
    return active_w, active_h


def render_outro_card(build_dir):
    outro_html_path = os.path.join(build_dir, "outro.html")
    outro_img_path = os.path.join(build_dir, "outro_1080p.png")

    features_html = "\n".join(
        f'''      <div class="feat">
        <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"></polyline></svg>
        {html.escape(str(feat))}
      </div>'''
        for feat in OUTRO["features"]
    )

    outro_html = f"""<!doctype html>
<html>
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: {OUT_W}px; height: {OUT_H}px; overflow: hidden;
    background: #07090f; color: #f8fafc;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "DejaVu Sans", sans-serif;
    display: flex; align-items: center; justify-content: center; position: relative;
  }}
  .bg-grid {{
    position: absolute; inset: 0;
    background-image:
      linear-gradient(rgba(255,255,255,0.03) 1px, transparent 1px),
      linear-gradient(90deg, rgba(255,255,255,0.03) 1px, transparent 1px);
    background-size: 64px 64px;
    mask-image: radial-gradient(circle at 50% 45%, black 25%, transparent 78%);
  }}
  .glow {{
    position: absolute; width: 50%; height: 48%; top: 13%; left: 25%;
    background: radial-gradient(ellipse at center, rgba(37, 99, 235, 0.22), rgba(14, 165, 233, 0.06) 45%, transparent 72%);
    filter: blur(24px);
  }}
  .card {{
    position: relative; z-index: 2; width: 1320px; padding: 84px 96px;
    background: linear-gradient(180deg, rgba(17, 24, 39, 0.86) 0%, rgba(10, 14, 24, 0.92) 100%);
    border: 1px solid rgba(255, 255, 255, 0.09); border-radius: 32px;
    box-shadow: 0 40px 100px rgba(0, 0, 0, 0.65), inset 0 1px 0 rgba(255, 255, 255, 0.08);
    display: flex; flex-direction: column; align-items: center; text-align: center;
  }}
  .brand-row {{
    display: inline-flex; align-items: center; gap: 16px; padding: 10px 22px 10px 14px;
    background: rgba(255, 255, 255, 0.04); border: 1px solid rgba(255, 255, 255, 0.09);
    border-radius: 999px; margin-bottom: 34px;
  }}
  .logo-box {{
    width: 36px; height: 36px; border-radius: 10px;
    background: linear-gradient(135deg, #2563eb 0%, #0ea5e9 100%);
    display: flex; align-items: center; justify-content: center;
    box-shadow: 0 6px 18px rgba(37, 99, 235, 0.4);
  }}
  .brand-tag {{ font-size: 20px; font-weight: 600; letter-spacing: 0.02em; color: #cbd5e1; }}
  h1 {{
    font-size: 92px; font-weight: 800; letter-spacing: -0.035em; line-height: 1.05;
    background: linear-gradient(180deg, #ffffff 0%, #cbd5e1 100%);
    -webkit-background-clip: text; -webkit-text-fill-color: transparent; margin-bottom: 22px;
  }}
  .subtitle {{ font-size: 30px; font-weight: 400; color: #94a3b8; line-height: 1.45; max-width: 820px; margin-bottom: 48px; }}
  .features {{ display: flex; align-items: center; justify-content: center; gap: 36px; margin-bottom: 54px; }}
  .feat {{ display: inline-flex; align-items: center; gap: 12px; font-size: 23px; font-weight: 500; color: #e2e8f0; }}
  .feat svg {{ color: #38bdf8; flex-shrink: 0; }}
  .cta-wrap {{
    display: inline-flex; align-items: center; gap: 18px; padding: 22px 42px;
    background: #ffffff; color: #090d16; border-radius: 16px;
    font-size: 26px; font-weight: 700; letter-spacing: -0.01em;
    box-shadow: 0 18px 44px rgba(255, 255, 255, 0.14);
  }}
  .cta-url {{ margin-top: 24px; font-size: 21px; font-weight: 500; color: #64748b; letter-spacing: 0.01em; }}
</style>
</head>
<body>
  <div class="bg-grid"></div>
  <div class="glow"></div>
  <div class="card">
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
      <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><line x1="5" y1="12" x2="19" y2="12"></line><polyline points="12 5 19 12 12 19"></polyline></svg>
    </div>
    <div class="cta-url">{html.escape(OUTRO["cta_url"])}</div>
  </div>
</body>
</html>
"""
    with open(outro_html_path, "w", encoding="utf-8") as f:
        f.write(outro_html)

    render_py = os.path.join(build_dir, "render_outro.py")
    with open(render_py, "w", encoding="utf-8") as f:
        f.write(f"""
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(headless=True)
    page = b.new_page(viewport={{"width": {OUT_W}, "height": {OUT_H}}})
    page.goto("file://{outro_html_path}", wait_until="load")
    page.screenshot(path="{outro_img_path}", full_page=False)
    b.close()
""")
    subprocess.run(["python3", render_py], check=True)
    print(f"Rendered SaaS outro card: {outro_img_path}", flush=True)
    return outro_img_path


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


def track_cursor_in_clip(src_clip, total_frames, active_w, active_h):
    if not CURSOR_TRACKING:
        return None, 0.0

    tpl, mask, tip_x, tip_y = build_cursor_template()
    th, tw = tpl.shape
    cap = cv2.VideoCapture(src_clip)

    raw_pos = [None] * total_frames
    prev_gray = None
    last_xy = None
    first_lock_idx = None
    kernel = np.ones((15, 15), np.uint8)

    for idx in range(total_frames):
        ret, frame = cap.read()
        if not ret:
            if idx > 0:
                raw_pos[idx] = raw_pos[idx - 1]
            continue

        gray = cv2.cvtColor(frame[0:active_h, 0:active_w], cv2.COLOR_BGR2GRAY)
        motion = None
        if prev_gray is not None:
            diff = (cv2.absdiff(gray, prev_gray) > 16).astype(np.uint8)
            if np.any(diff):
                motion = cv2.dilate(diff, kernel)

        found = None
        if last_xy is not None:
            lx, ly = last_xy
            bx0, by0 = max(0, int(lx) - 4), max(0, int(ly) - 4)
            bx1, by1 = min(active_w, int(lx) + tw + 4), min(active_h, int(ly) + th + 4)
            box_static = (motion is None) or (not np.any(motion[by0:by1, bx0:bx1]))
            if box_static and prev_gray is not None:
                found = (1.0, lx, ly)
            else:
                local = _match_cursor(gray, tpl, mask, lx - 220, ly - 220, lx + tw + 220, ly + th + 220)
                if local and local[0] >= 0.70:
                    found = local

        if found is None and motion is not None:
            glob = _match_cursor(gray, tpl, mask, motion=motion)
            if glob and glob[0] >= 0.76:
                found = glob

        if found is not None:
            _, fx, fy = found
            last_xy = (fx, fy)
            raw_pos[idx] = ((fx + tip_x) / active_w, (fy + tip_y) / active_h)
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
            early_grays.append(cv2.cvtColor(frame[0:active_h, 0:active_w], cv2.COLOR_BGR2GRAY))
        cap.release()

        lx = raw_pos[first_lock_idx][0] * active_w - tip_x
        ly = raw_pos[first_lock_idx][1] * active_h - tip_y
        for idx in range(len(early_grays) - 1, -1, -1):
            local = _match_cursor(early_grays[idx], tpl, mask, lx - 160, ly - 160, lx + tw + 160, ly + th + 160)
            if local and local[0] >= 0.70:
                _, lx, ly = local
                raw_pos[idx] = ((lx + tip_x) / active_w, (ly + tip_y) / active_h)

    valid_idx = [i for i, p in enumerate(raw_pos) if p is not None]
    coverage = len(valid_idx) / max(1, total_frames)
    if coverage < 0.20:
        return None, coverage

    # Reject impossible single-frame teleports (false-positive UI icon matches)
    clean_idx = [valid_idx[0]]
    for idx in valid_idx[1:]:
        prev_i = clean_idx[-1]
        dt_frames = max(1, idx - prev_i)
        dist = float(np.hypot(
            raw_pos[idx][0] - raw_pos[prev_i][0],
            raw_pos[idx][1] - raw_pos[prev_i][1],
        ))
        if dist <= min(0.45, 0.08 * dt_frames + 0.06):
            clean_idx.append(idx)

    if len(clean_idx) < 2:
        return None, coverage

    xs = np.interp(np.arange(total_frames), clean_idx, [raw_pos[i][0] for i in clean_idx])
    ys = np.interp(np.arange(total_frames), clean_idx, [raw_pos[i][1] for i in clean_idx])

    # 5-frame median filter removes any remaining 1-2 frame spikes
    if total_frames >= 5:
        xs = cv2.medianBlur(xs.astype(np.float32).reshape(-1, 1), 5).reshape(-1)
        ys = cv2.medianBlur(ys.astype(np.float32).reshape(-1, 1), 5).reshape(-1)

    return np.stack([xs, ys], axis=1).astype(np.float32), coverage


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


def build_camera_path(total_frames, events, cursor_track):
    if not ZOOM_ENABLED or not events or total_frames <= 0:
        return (
            np.ones(total_frames, dtype=np.float32),
            np.full(total_frames, 0.5, dtype=np.float32),
            np.full(total_frames, 0.5, dtype=np.float32),
        )

    scene_dur = total_frames / float(FPS)
    sorted_ev = sorted(events, key=lambda e: float(e["t_start"]))

    # Finish zooming out to 1.0x before the cross-dissolve into the next scene
    safe_end = max(0.5, scene_dur - XFADE_SEC - 0.15)

    # Bridge back-to-back events so the camera glides instead of zooming out and back in
    groups = []
    for ev in sorted_ev:
        ts = max(0.0, float(ev["t_start"]))
        te = min(safe_end, float(ev["t_end"]))
        if te - ts < 0.25:
            continue
        z_target = 1.0 + (float(ev["zoom"]) - 1.0) * ZOOM_STRENGTH_MULTIPLIER
        z_target = max(1.0, min(MAX_ZOOM, z_target))
        item = {
            "ts": ts,
            "te": te,
            "zoom": z_target,
            "cx": float(ev["cx"]),
            "cy": float(ev["cy"]),
        }
        if groups and (ts - groups[-1][-1]["te"]) <= ZOOM_MERGE_GAP_SEC:
            groups[-1].append(item)
        else:
            groups.append([item])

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
            i0 = max(0, int((ev["ts"] - 0.6) * FPS))
            i1 = min(total_frames, int(ev["te"] * FPS) + 1)
            ev_use_cursor.append(bool(np.any(diffs[i0:i1] > 0.0025)))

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
                fx_arr[idx] = float(cursor_track[idx, 0])
                fy_arr[idx] = float(cursor_track[idx, 1])
            else:
                fx_arr[idx] = ev["cx"]
                fy_arr[idx] = ev["cy"]

    # Pre-aim focus during wide 1.0x gaps so zoom-ins never curve sideways
    if groups:
        g0_i = max(0, int(groups[0][0]["ts"] * FPS))
        if g0_i < total_frames:
            fx_arr[:g0_i] = fx_arr[g0_i]
            fy_arr[:g0_i] = fy_arr[g0_i]
        gl_i = min(total_frames, int(np.ceil(groups[-1][-1]["te"] * FPS)))
        if 0 < gl_i < total_frames:
            fx_arr[gl_i:] = fx_arr[gl_i - 1]
            fy_arr[gl_i:] = fy_arr[gl_i - 1]
        for gi in range(len(groups) - 1):
            e_i = min(total_frames, int(np.ceil(groups[gi][-1]["te"] * FPS)))
            s_i = max(0, int(groups[gi + 1][0]["ts"] * FPS))
            if e_i < s_i and e_i > 0 and s_i < total_frames:
                mid = (e_i + s_i) // 2
                fx_arr[e_i:mid] = fx_arr[e_i - 1]
                fy_arr[e_i:mid] = fy_arr[e_i - 1]
                fx_arr[mid:s_i] = fx_arr[s_i]
                fy_arr[mid:s_i] = fy_arr[s_i]

    # Deadzone filter so small cursor jitters never wobble the frame
    dz_x, dz_y = 0.05, 0.06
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

    # Zero-phase Gaussian smoothing for lag-free, flicker-free cinematic glides
    cx_sm = smooth_1d(cx_dz, sigma_frames=0.55 * FPS)
    cy_sm = smooth_1d(cy_dz, sigma_frames=0.55 * FPS)
    z_sm = np.clip(smooth_1d(z_arr, sigma_frames=0.28 * FPS), 1.0, MAX_ZOOM)

    # Soft framing guardrail: keep active cursor inside the inner 62% of zoomed frame
    if has_cursor:
        for grp in groups:
            for ev in grp:
                i0 = max(0, int(ev["ts"] * FPS))
                i1 = min(total_frames, int(ev["te"] * FPS))
                if not np.any(diffs[max(0, i0 - int(0.6 * FPS)):i1 + 1] > 0.0025):
                    continue
                for i in range(i0, i1):
                    z = float(z_sm[i])
                    if z <= 1.02:
                        continue
                    max_off = (0.5 / z) * 0.62
                    mx, my = float(cursor_track[i, 0]), float(cursor_track[i, 1])
                    cx_sm[i] = float(np.clip(cx_sm[i], mx - max_off, mx + max_off))
                    cy_sm[i] = float(np.clip(cy_sm[i], my - max_off, my + max_off))

        cx_sm = smooth_1d(cx_sm, sigma_frames=0.24 * FPS)
        cy_sm = smooth_1d(cy_sm, sigma_frames=0.24 * FPS)

    return z_sm, cx_sm, cy_sm


def build_stage():
    top = np.array([34, 22, 16], np.float32)     # BGR
    bottom = np.array([15, 9, 7], np.float32)
    ramp = np.linspace(0, 1, OUT_H, dtype=np.float32)[:, None, None]
    bg = np.repeat(top * (1 - ramp) + bottom * ramp, OUT_W, axis=1)

    x, y, w, h, r = STAGE_X, STAGE_Y, STAGE_W, STAGE_H, STAGE_RADIUS
    mask = np.zeros((OUT_H, OUT_W), np.uint8)
    cv2.rectangle(mask, (x + r, y), (x + w - r - 1, y + h - 1), 255, -1)
    cv2.rectangle(mask, (x, y + r), (x + w - 1, y + h - r - 1), 255, -1)
    for px in (x + r, x + w - r - 1):
        for py in (y + r, y + h - r - 1):
            cv2.circle(mask, (px, py), r, 255, -1, cv2.LINE_AA)

    shadow = cv2.GaussianBlur(np.roll(mask, 18, axis=0), (0, 0), 28)
    bg *= 1.0 - 0.6 * (shadow.astype(np.float32) / 255.0)[..., None]
    alpha = mask[y:y + h, x:x + w].astype(np.uint16)[..., None]
    return bg.astype(np.uint8), alpha


def render_zoomed_scene(src_clip, wav_path, out_clip, events, target_dur, active_w, active_h, scene_name=""):
    bg, alpha = build_stage()
    total_frames = int(round(target_dur * FPS))
    cursor_track, coverage = track_cursor_in_clip(src_clip, total_frames, active_w, active_h)
    if CURSOR_TRACKING:
        status = f"{coverage * 100:.0f}% tracked" if cursor_track is not None else f"fallback ({coverage * 100:.0f}%)"
        print(f"  [{scene_name}] cursor tracking: {status}", flush=True)
    z_path, cx_path, cy_path = build_camera_path(total_frames, events, cursor_track)

    cap = cv2.VideoCapture(src_clip)

    cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-pix_fmt", "bgr24", "-s", f"{OUT_W}x{OUT_H}", "-r", str(FPS),
        "-i", "-",
        "-i", wav_path,
        "-map", "0:v:0", "-map", "1:a:0",
        "-af", f"apad=pad_dur={PAD_BETWEEN_SCENES + XFADE_SEC},atrim=0:{target_dur:.3f}",
        "-t", f"{target_dur:.3f}",
        "-c:v", "libx264", "-preset", PRESET, "-crf", "12", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        out_clip,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    last_frame = None
    for idx in range(total_frames):
        ret, frame = cap.read()
        if ret:
            last_frame = frame[0:active_h, 0:active_w]
        elif last_frame is None:
            break

        src = last_frame
        z = float(z_path[idx])
        cx = float(cx_path[idx])
        cy = float(cy_path[idx])
        crop_w = active_w / z
        crop_h = active_h / z
        x0 = max(0.0, min(active_w - crop_w, cx * active_w - crop_w / 2.0))
        y0 = max(0.0, min(active_h - crop_h, cy * active_h - crop_h / 2.0))

        # Sub-pixel crop and scale (integer cropping makes zooms shake)
        sx, sy = STAGE_W / crop_w, STAGE_H / crop_h
        matrix = np.float32([[sx, 0, -x0 * sx], [0, sy, -y0 * sy]])
        view = cv2.warpAffine(src, matrix, (STAGE_W, STAGE_H),
                              flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)

        out = bg.copy()
        roi = out[STAGE_Y:STAGE_Y + STAGE_H, STAGE_X:STAGE_X + STAGE_W]
        roi[:] = ((view.astype(np.uint16) * alpha + roi.astype(np.uint16) * (255 - alpha)) // 255).astype(np.uint8)
        proc.stdin.write(out.tobytes())

    cap.release()
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError(f"FFmpeg failed on {out_clip}")


# ==============================================================================
# MAIN PIPELINE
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

    active_w, active_h = detect_active_box(raw_video, marks["01_hook"]["start"] + 0.5)
    outro_img_path = render_outro_card(BUILD_DIR)

    clip_paths = []
    clip_durs = []
    ass_events = []
    cursor = 0.0

    for idx, name in enumerate(SCENE_ORDER):
        is_last = (idx == len(SCENE_ORDER) - 1)
        wav_path = os.path.join(AUDIO_DIR, f"{name}.wav")
        audio_dur = float(timings[name]["duration"])
        clip_out = os.path.join(BUILD_DIR, f"clip_{name}.mp4")

        for cap in timings[name]["captions"]:
            t0 = cursor + float(cap["start"])
            t1 = cursor + float(cap["end"])
            ass_events.append((t0, t1, cap["text"].replace("\n", " ").strip()))

        if name != "06_outro":
            slot_dur = audio_dur + PAD_BETWEEN_SCENES
            target_dur = slot_dur + (0.0 if is_last else XFADE_SEC)
            m = marks[name]
            rec_dur = float(m["recorded_dur"])
            # Never slow footage by more than 10%; hold the last frame instead
            pts_factor = min(1.10, slot_dur / rec_dur)

            conformed = os.path.join(BUILD_DIR, f"conformed_{name}.mp4")
            subprocess.run([
                "ffmpeg", "-y",
                "-ss", f"{m['start']:.3f}",
                "-t", f"{rec_dur:.3f}",
                "-i", raw_video,
                "-an",
                "-vf", f"setpts={pts_factor:.6f}*PTS,tpad=stop_mode=clone:stop_duration={target_dur:.3f},fps={FPS},format=yuv420p",
                "-t", f"{target_dur:.3f}",
                "-c:v", "libx264", "-preset", "fast", "-crf", "14",
                conformed,
            ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

            if name in SCENE_ZOOM_OVERRIDES:
                events = SCENE_ZOOM_OVERRIDES[name]
            else:
                events = zoom_plan.get(name, [])
            render_zoomed_scene(conformed, wav_path, clip_out, events, target_dur, active_w, active_h, scene_name=name)
        else:
            slot_dur = audio_dur + OUTRO_TAIL
            target_dur = slot_dur
            fade_out = float(OUTRO["fade_out_sec"])
            fade_start = max(0.0, target_dur - fade_out)
            vf = (
                f"scale={OUT_W}:{OUT_H},fps={FPS},format=yuv420p,"
                f"fade=t=out:st={fade_start:.3f}:d={fade_out:.3f}"
            )
            af = f"apad=pad_dur={OUTRO_TAIL},atrim=0:{target_dur:.3f}"
            subprocess.run([
                "ffmpeg", "-y",
                "-loop", "1", "-t", f"{target_dur:.3f}", "-i", outro_img_path,
                "-i", wav_path,
                "-map", "0:v:0", "-map", "1:a:0",
                "-vf", vf, "-af", af,
                "-t", f"{target_dur:.3f}",
                "-c:v", "libx264", "-preset", PRESET, "-crf", "12",
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                clip_out,
            ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        clip_paths.append(clip_out)
        clip_durs.append(target_dur)
        cursor += slot_dur
        print(f"Built {name}: {slot_dur:.2f}s (cumulative: {cursor:.2f}s)", flush=True)

    joined_path = os.path.join(BUILD_DIR, "joined_1080p_nocap.mp4")
    if XFADE_SEC > 0 and len(clip_paths) > 1:
        ff_cmd = ["ffmpeg", "-y"]
        for p in clip_paths:
            ff_cmd.extend(["-i", p])

        v_filters = [f"[{i}:v]settb=AVTB,fps={FPS},format=yuv420p[v{i}]" for i in range(len(clip_paths))]
        a_filters = []
        v_cur = "[v0]"
        a_cur = "[0:a]"
        offset = clip_durs[0] - XFADE_SEC

        for i in range(1, len(clip_paths)):
            v_out = "[vout]" if i == len(clip_paths) - 1 else f"[vx{i}]"
            a_out = "[aout]" if i == len(clip_paths) - 1 else f"[ax{i}]"
            v_filters.append(f"{v_cur}[v{i}]xfade=transition=fade:duration={XFADE_SEC:.3f}:offset={offset:.3f}{v_out}")
            a_filters.append(f"{a_cur}[{i}:a]acrossfade=d={XFADE_SEC:.3f}:c1=tri:c2=tri{a_out}")
            v_cur, a_cur = v_out, a_out
            offset += clip_durs[i] - XFADE_SEC

        filter_complex = ";".join(v_filters + a_filters)
        ff_cmd.extend([
            "-filter_complex", filter_complex,
            "-map", "[vout]", "-map", "[aout]",
            "-c:v", "libx264", "-preset", PRESET, "-crf", "14", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            joined_path,
        ])
        subprocess.run(ff_cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        concat_list = os.path.join(BUILD_DIR, "concat.txt")
        with open(concat_list, "w", encoding="utf-8") as f:
            for p in clip_paths:
                f.write(f"file '{p}'\n")
        subprocess.run([
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_list,
            "-c", "copy", joined_path,
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    final_path = os.path.join(WORK_DIR, FINAL_FILENAME)
    if CAPTIONS_ENABLED:
        ass_path = os.path.join(BUILD_DIR, "captions_1080p.ass")
        ass_header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {OUT_W}
PlayResY: {OUT_H}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{CAP_FONT_NAME},{CAP_FONT_SIZE},{CAP_PRIMARY_COLOR},&H000000FF,{CAP_OUTLINE_COLOR},{CAP_BACK_COLOR},{CAP_BOLD},0,0,0,100,100,0,0,1,{CAP_OUTLINE_WIDTH},0,2,{CAP_MARGIN_LR},{CAP_MARGIN_LR},{CAP_MARGIN_V},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
        with open(ass_path, "w", encoding="utf-8") as f:
            f.write(ass_header)
            for t0, t1, txt in ass_events:
                f.write(f"Dialogue: 0,{fmt_ass_time(t0)},{fmt_ass_time(t1)},Default,,0,0,0,,{txt}\n")

        subprocess.run([
            "ffmpeg", "-y", "-i", joined_path,
            "-vf", f"ass={ass_path}",
            "-c:v", "libx264", "-preset", PRESET, "-crf", CRF, "-pix_fmt", "yuv420p",
            "-c:a", "copy", "-movflags", "+faststart",
            final_path,
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        subprocess.run([
            "ffmpeg", "-y", "-i", joined_path,
            "-c", "copy", "-movflags", "+faststart",
            final_path,
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height:format=duration", "-of", "default=noprint_wrappers=1", final_path],
        capture_output=True, text=True,
    )
    size_mb = os.path.getsize(final_path) / (1024 * 1024)
    print(f"\nDONE! Final video: {final_path}")
    print(probe.stdout.strip())
    print(f"Size: {size_mb:.2f} MB")


if __name__ == "__main__":
    main()
