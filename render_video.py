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

# Camera & Zoom settings
ZOOM_ENABLED = True
ZOOM_RAMP_SEC = 0.80            # Smooth ease-in / ease-out duration
ZOOM_STRENGTH_MULTIPLIER = 1.0  # >1.0 for tighter zoom, <1.0 for subtler zoom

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
    return u * u * (3.0 - 2.0 * u)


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


def camera_at(t, events):
    if not ZOOM_ENABLED or not events:
        return 1.0, 0.5, 0.5

    z, cx, cy = 1.0, 0.5, 0.5
    for ev in sorted(events, key=lambda e: float(e["t_start"])):
        ts, te = float(ev["t_start"]), float(ev["t_end"])
        if t < ts - ZOOM_RAMP_SEC or t > te + ZOOM_RAMP_SEC:
            continue
        if t < ts:
            w = smoothstep((t - (ts - ZOOM_RAMP_SEC)) / max(0.01, ZOOM_RAMP_SEC))
        elif t <= te:
            w = 1.0
        else:
            w = 1.0 - smoothstep((t - te) / max(0.01, ZOOM_RAMP_SEC))

        # Blend from the current camera position so back-to-back zooms never jump
        target_z = 1.0 + (float(ev["zoom"]) - 1.0) * ZOOM_STRENGTH_MULTIPLIER
        z += (target_z - z) * w
        cx += (float(ev["cx"]) - cx) * w
        cy += (float(ev["cy"]) - cy) * w

    return max(1.0, z), cx, cy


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


def render_zoomed_scene(src_clip, wav_path, out_clip, events, target_dur, active_w, active_h):
    bg, alpha = build_stage()
    cap = cv2.VideoCapture(src_clip)
    total_frames = int(round(target_dur * FPS))

    cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-pix_fmt", "bgr24", "-s", f"{OUT_W}x{OUT_H}", "-r", str(FPS),
        "-i", "-",
        "-i", wav_path,
        "-map", "0:v:0", "-map", "1:a:0",
        "-af", f"apad=pad_dur={PAD_BETWEEN_SCENES},atrim=0:{target_dur:.3f}",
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
        t = idx / FPS
        z, cx, cy = camera_at(t, events)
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
    ass_events = []
    cursor = 0.0

    for name in SCENE_ORDER:
        wav_path = os.path.join(AUDIO_DIR, f"{name}.wav")
        audio_dur = float(timings[name]["duration"])
        clip_out = os.path.join(BUILD_DIR, f"clip_{name}.mp4")

        for cap in timings[name]["captions"]:
            t0 = cursor + float(cap["start"])
            t1 = cursor + float(cap["end"])
            ass_events.append((t0, t1, cap["text"].replace("\n", " ").strip()))

        if name != "06_outro":
            target_dur = audio_dur + PAD_BETWEEN_SCENES
            m = marks[name]
            rec_dur = float(m["recorded_dur"])
            # Never slow footage by more than 10%; hold the last frame instead
            pts_factor = min(1.10, target_dur / rec_dur)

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
                events = [
                    dict(ev, t_start=float(ev["t_start"]) * pts_factor, t_end=float(ev["t_end"]) * pts_factor)
                    for ev in zoom_plan.get(name, [])
                ]
            render_zoomed_scene(conformed, wav_path, clip_out, events, target_dur, active_w, active_h)
        else:
            target_dur = audio_dur + OUTRO_TAIL
            fade_in = float(OUTRO["fade_in_sec"])
            fade_out = float(OUTRO["fade_out_sec"])
            fade_start = max(0.0, target_dur - fade_out)
            vf = (
                f"scale={OUT_W}:{OUT_H},fps={FPS},format=yuv420p,"
                f"fade=t=in:st=0:d={fade_in:.3f},fade=t=out:st={fade_start:.3f}:d={fade_out:.3f}"
            )
            af = f"apad=pad_dur={OUTRO_TAIL},atrim=0:{target_dur:.3f}"
            subprocess.run([
                "ffmpeg", "-y",
                "-loop", "1", "-t", f"{target_dur:.3f}", "-i", outro_img_path,
                "-i", wav_path,
                "-map", "0:v:0", "-map", "1:a:0",
                "-vf", vf, "-af", af,
                "-t", f"{target_dur:.3f}",
                "-c:v", "libx264", "-preset", PRESET, "-crf", CRF,
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                clip_out,
            ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        clip_paths.append(clip_out)
        cursor += target_dur
        print(f"Built {name}: {target_dur:.2f}s (cumulative: {cursor:.2f}s)", flush=True)

    concat_list = os.path.join(BUILD_DIR, "concat.txt")
    with open(concat_list, "w", encoding="utf-8") as f:
        for p in clip_paths:
            f.write(f"file '{p}'\n")

    joined_path = os.path.join(BUILD_DIR, "joined_1080p_nocap.mp4")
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
