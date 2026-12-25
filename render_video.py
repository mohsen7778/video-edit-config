import json
import math
import os
import subprocess
import cv2
import numpy as np
from playwright.sync_api import sync_playwright

WORK_DIR = "/kaggle/working/tallyman_demo"
REC_DIR = os.path.join(WORK_DIR, "raw_recording_v2")
AUDIO_DIR = os.path.join(WORK_DIR, "audio")
BUILD_DIR = os.path.join(WORK_DIR, "build_v2")

RAW_VIDEO = os.path.join(REC_DIR, "demo_raw_1440p.webm")
SCENE_MARKS_PATH = os.path.join(REC_DIR, "scene_marks.json")
EVENTS_PATH = os.path.join(REC_DIR, "events.json")
TIMINGS_PATH = os.path.join(AUDIO_DIR, "timings.json")

FINAL_MP4 = os.path.join(WORK_DIR, "tallyman_demo_1080p.mp4")
FINAL_SRT = os.path.join(WORK_DIR, "tallyman_demo_1080p.srt")

OUT_W = 1920
OUT_H = 1080
FPS = 30
XFADE_DUR = 0.35

LIVE_SCENES = [
    "01_hook",
    "02_inline",
    "03_batch",
    "04_ledger",
    "05_planner",
    "06_filters",
]
OUTRO_SCENE = "07_outro"


class Spring1D:
    """Critically damped spring for smooth, overshoot-free camera motion."""

    def __init__(self, value, omega=5.2):
        self.x = float(value)
        self.v = 0.0
        self.omega = float(omega)

    def step(self, target, dt):
        f = self.omega
        x0 = self.x - float(target)
        v0 = self.v
        exp_term = math.exp(-f * dt)
        self.x = float(target) + (x0 + (v0 + f * x0) * dt) * exp_term
        self.v = (v0 - f * (v0 + f * x0) * dt) * exp_term
        return self.x


def render_outro_png(out_path):
    html = """<!doctype html>
<html>
<head>
<meta charset="utf-8">
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    width: 1920px; height: 1080px; overflow: hidden;
    background: radial-gradient(circle at 20% 20%, #172554 0%, #090d16 55%, #02040a 100%);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
    color: #f8fafc; display: flex; align-items: center; justify-content: center;
  }
  .card {
    width: 1240px; padding: 84px 96px; border-radius: 36px;
    background: rgba(15, 23, 42, 0.72);
    border: 1px solid rgba(148, 163, 184, 0.22);
    box-shadow: 0 32px 90px rgba(0, 0, 0, 0.65);
    text-align: center;
  }
  .badge {
    display: inline-block; padding: 10px 24px; border-radius: 999px;
    background: rgba(37, 99, 235, 0.2); border: 1px solid rgba(96, 165, 250, 0.45);
    color: #93c5fd; font-size: 22px; font-weight: 600; letter-spacing: 0.04em;
    margin-bottom: 32px;
  }
  h1 {
    font-size: 86px; font-weight: 800; letter-spacing: -0.03em; line-height: 1.05;
    margin-bottom: 24px; color: #ffffff;
  }
  p {
    font-size: 32px; color: #cbd5e1; line-height: 1.45; max-width: 900px;
    margin: 0 auto 48px auto;
  }
  .pills {
    display: flex; gap: 20px; justify-content: center; flex-wrap: wrap;
  }
  .pill {
    padding: 16px 30px; border-radius: 16px;
    background: rgba(30, 41, 59, 0.85); border: 1px solid rgba(148, 163, 184, 0.2);
    font-size: 24px; font-weight: 600; color: #e2e8f0;
  }
</style>
</head>
<body>
  <div class="card">
    <div class="badge">WOOCOMMERCE INVENTORY MANAGER</div>
    <h1>Tallyman</h1>
    <p>Bulk stock editing, audit history ledger, and local reorder forecasting right inside WordPress admin.</p>
    <div class="pills">
      <div class="pill">Free on WordPress.org</div>
      <div class="pill">HPOS Compatible</div>
      <div class="pill">Zero External Tracking</div>
    </div>
  </div>
</body>
</html>"""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": OUT_W, "height": OUT_H})
        page.set_content(html, wait_until="load")
        page.screenshot(path=out_path)
        browser.close()


def apply_camera(frame, cx_norm, cy_norm, zoom):
    h, w = frame.shape[:2]
    z = max(1.0, float(zoom))

    # Scale so the base frame fills OUT_W x OUT_H edge-to-edge with zero black bars
    base_scale = max(OUT_W / float(w), OUT_H / float(h))
    scale = base_scale * z

    # Clamp focus center so the cropped viewport never leaves the source frame
    half_vw = (OUT_W / 2.0) / scale
    half_vh = (OUT_H / 2.0) / scale

    cx = max(half_vw, min(w - half_vw, cx_norm * w))
    cy = max(half_vh, min(h - half_vh, cy_norm * h))

    tx = (OUT_W / 2.0) - cx * scale
    ty = (OUT_H / 2.0) - cy * scale

    mat = np.array([[scale, 0.0, tx], [0.0, scale, ty]], dtype=np.float32)
    return cv2.warpAffine(
        frame,
        mat,
        (OUT_W, OUT_H),
        flags=cv2.INTER_LANCZOS4,
        borderMode=cv2.BORDER_REPLICATE,
    )


def get_target_for_time(events, t_raw, lookahead=0.18):
    t_query = t_raw + lookahead
    chosen = None
    for ev in events:
        if ev["t"] <= t_query:
            chosen = ev
        else:
            break
    if chosen is None:
        return 0.5, 0.5, 1.0
    return float(chosen["nx"]), float(chosen["ny"]), float(chosen["zoom"])


def render_live_scene(scene_name, mark, timing, events, out_clip):
    wav_path = os.path.join(AUDIO_DIR, f"{scene_name}.wav")
    audio_dur = float(timing["duration"])
    target_dur = audio_dur + 0.40
    total_frames = max(1, int(round(target_dur * FPS)))

    start_s = float(mark["start"])
    rec_dur = max(0.5, float(mark["recorded_dur"]))

    # Extract only the raw frames needed for this scene
    cap = cv2.VideoCapture(RAW_VIDEO)
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    cap.set(cv2.CAP_PROP_POS_MSEC, start_s * 1000.0)

    raw_frames = []
    raw_times = []
    end_s = start_s + rec_dur + 0.25
    while True:
        ret, frm = cap.read()
        if not ret:
            break
        cur_t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
        if cur_t <= 0 and raw_times:
            cur_t = raw_times[-1] + (1.0 / src_fps)
        raw_frames.append(frm)
        raw_times.append(cur_t)
        if cur_t >= end_s:
            break
    cap.release()

    if not raw_frames:
        raise RuntimeError(f"No video frames decoded for scene {scene_name} at {start_s}s")

    scene_events = [e for e in events if e.get("scene") == scene_name]
    sx = Spring1D(0.5, omega=5.0)
    sy = Spring1D(0.5, omega=5.0)
    sz = Spring1D(1.0, omega=4.6)

    vid_only = out_clip.replace(".mp4", "_v.mp4")
    ff_cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-pix_fmt", "bgr24",
        "-s", f"{OUT_W}x{OUT_H}", "-r", str(FPS),
        "-i", "pipe:0",
        "-c:v", "libx264", "-preset", "fast", "-crf", "10",
        "-pix_fmt", "yuv420p",
        vid_only,
    ]
    proc = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)

    dt = 1.0 / FPS
    peak_zoom = 1.0
    for i in range(total_frames):
        progress = i / float(max(1, total_frames - 1))
        t_raw = start_s + progress * rec_dur
        idx = min(len(raw_frames) - 1, int(progress * (len(raw_frames) - 1)))

        tx, ty, tz = get_target_for_time(scene_events, t_raw)
        cx = sx.step(tx, dt)
        cy = sy.step(ty, dt)
        cz = sz.step(tz, dt)
        if cz > peak_zoom:
            peak_zoom = cz

        out_frm = apply_camera(raw_frames[idx], cx, cy, cz)
        proc.stdin.write(out_frm.tobytes())

    proc.stdin.close()
    proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg failed encoding {scene_name}")

    # Mux video with audio (padded with silence to match exact scene duration)
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-i", vid_only,
            "-i", wav_path,
            "-filter_complex", f"[1:a]apad=whole_dur={target_dur:.3f}[aout]",
            "-map", "0:v:0", "-map", "[aout]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
            "-shortest",
            out_clip,
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    os.remove(vid_only)
    print(f"[{scene_name}] {target_dur:.2f}s | peak zoom: {peak_zoom:.2f}x", flush=True)
    return target_dur


def render_outro_scene(timing, out_clip):
    wav_path = os.path.join(AUDIO_DIR, f"{OUTRO_SCENE}.wav")
    outro_png = os.path.join(BUILD_DIR, "outro_1080p.png")
    render_outro_png(outro_png)

    audio_dur = float(timing["duration"])
    target_dur = audio_dur + 0.80
    total_frames = max(1, int(round(target_dur * FPS)))

    img = cv2.imread(outro_png)
    vid_only = out_clip.replace(".mp4", "_v.mp4")
    ff_cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-pix_fmt", "bgr24",
        "-s", f"{OUT_W}x{OUT_H}", "-r", str(FPS),
        "-i", "pipe:0",
        "-c:v", "libx264", "-preset", "fast", "-crf", "10",
        "-pix_fmt", "yuv420p",
        vid_only,
    ]
    proc = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)

    for i in range(total_frames):
        progress = i / float(max(1, total_frames - 1))
        zoom = 1.0 + 0.04 * progress
        out_frm = apply_camera(img, 0.5, 0.5, zoom)
        proc.stdin.write(out_frm.tobytes())

    proc.stdin.close()
    proc.wait()

    subprocess.run(
        [
            "ffmpeg", "-y",
            "-i", vid_only,
            "-i", wav_path,
            "-filter_complex", f"[1:a]apad=whole_dur={target_dur:.3f}[aout]",
            "-map", "0:v:0", "-map", "[aout]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
            "-shortest",
            out_clip,
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    os.remove(vid_only)
    print(f"[{OUTRO_SCENE}] {target_dur:.2f}s (edge-to-edge outro)", flush=True)
    return target_dur


def fmt_srt_time(sec):
    ms = int(round(max(0.0, sec) * 1000))
    hrs, rem = divmod(ms, 3600000)
    mins, rem = divmod(rem, 60000)
    secs, ms = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def write_srt(scene_order, scene_durs, timings):
    lines = []
    idx = 1
    offset = 0.0
    for i, name in enumerate(scene_order):
        for cap in timings.get(name, {}).get("captions", []):
            s = offset + float(cap["start"])
            e = offset + float(cap["end"])
            lines.append(f"{idx}\n{fmt_srt_time(s)} --> {fmt_srt_time(e)}\n{cap['text']}\n")
            idx += 1
        offset += scene_durs[i] - (XFADE_DUR if i < len(scene_order) - 1 else 0.0)

    with open(FINAL_SRT, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def concat_with_xfade(clips, durs):
    inputs = []
    for c in clips:
        inputs.extend(["-i", c])

    v_filters = []
    a_filters = []
    prev_v = "0:v"
    prev_a = "0:a"
    cum = durs[0]

    for i in range(1, len(clips)):
        offset = max(0.0, cum - XFADE_DUR)
        out_v = f"v{i}"
        out_a = f"a{i}"
        v_filters.append(f"[{prev_v}][{i}:v]xfade=transition=fade:duration={XFADE_DUR:.3f}:offset={offset:.3f}[{out_v}]")
        a_filters.append(f"[{prev_a}][{i}:a]acrossfade=d={XFADE_DUR:.3f}:c1=tri:c2=tri[{out_a}]")
        prev_v = out_v
        prev_a = out_a
        cum = offset + durs[i]

    v_filters.append(f"[{prev_v}]unsharp=3:3:0.35:3:3:0.0[vfinal]")
    a_filters.append(f"[{prev_a}]loudnorm=I=-14:TP=-1.5:LRA=11[afinal]")
    filter_complex = ";".join(v_filters + a_filters)

    subprocess.run(
        [
            "ffmpeg", "-y",
            *inputs,
            "-filter_complex", filter_complex,
            "-map", "[vfinal]", "-map", "[afinal]",
            "-c:v", "libx264", "-preset", "slow", "-crf", "12",
            "-profile:v", "high", "-level", "4.2",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
            FINAL_MP4,
        ],
        check=True,
    )


def main():
    os.makedirs(BUILD_DIR, exist_ok=True)
    with open(SCENE_MARKS_PATH, "r", encoding="utf-8") as f:
        marks = json.load(f)
    with open(TIMINGS_PATH, "r", encoding="utf-8") as f:
        timings = json.load(f)
    events = []
    if os.path.isfile(EVENTS_PATH):
        with open(EVENTS_PATH, "r", encoding="utf-8") as f:
            events = json.load(f)

    clips = []
    durs = []
    scene_order = []

    for name in LIVE_SCENES:
        if name not in marks or name not in timings:
            raise RuntimeError(f"Missing scene '{name}' in scene_marks.json or timings.json. Re-run with --force-audio --force-record.")
        clip_path = os.path.join(BUILD_DIR, f"{name}.mp4")
        dur = render_live_scene(name, marks[name], timings[name], events, clip_path)
        clips.append(clip_path)
        durs.append(dur)
        scene_order.append(name)

    outro_clip = os.path.join(BUILD_DIR, f"{OUTRO_SCENE}.mp4")
    outro_dur = render_outro_scene(timings[OUTRO_SCENE], outro_clip)
    clips.append(outro_clip)
    durs.append(outro_dur)
    scene_order.append(OUTRO_SCENE)

    concat_with_xfade(clips, durs)
    write_srt(scene_order, durs, timings)

    size_mb = os.path.getsize(FINAL_MP4) / (1024 * 1024)
    print(f"\nDONE! Edge-to-edge 1080p video: {FINAL_MP4} ({size_mb:.2f} MB)", flush=True)
    print(f"Subtitles: {FINAL_SRT}", flush=True)


if __name__ == "__main__":
    main()
