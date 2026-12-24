import argparse
import importlib.util
import os
import shutil
import subprocess
import sys

REPO_DIR = os.path.dirname(os.path.abspath(__file__))
WORK_DIR = "/kaggle/working/tallyman_demo"
AUDIO_TIMINGS = os.path.join(WORK_DIR, "audio", "timings.json")
RAW_VIDEO = os.path.join(WORK_DIR, "raw_recording_v2", "demo_raw_1440p.webm")
SCENE_MARKS = os.path.join(WORK_DIR, "raw_recording_v2", "scene_marks.json")
ZOOM_PLAN = os.path.join(WORK_DIR, "raw_recording_v2", "zoom_plan.json")


def run_step(script_name):
    script_path = os.path.join(REPO_DIR, script_name)
    print(f"\n=== Running {script_name} ===", flush=True)
    subprocess.run([sys.executable, script_path], check=True)


def deps_installed():
    for mod in ("playwright", "chatterbox", "cv2", "numpy"):
        if importlib.util.find_spec(mod) is None:
            return False
    if shutil.which("php") is None or shutil.which("ffmpeg") is None:
        return False
    return True


def main():
    parser = argparse.ArgumentParser(description="Run the Tallyman demo video pipeline.")
    parser.add_argument("--force-setup", action="store_true", help="Re-run setup.py")
    parser.add_argument("--force-audio", action="store_true", help="Re-run generate_audio.py")
    parser.add_argument("--force-record", action="store_true", help="Re-run record_demo.py")
    args = parser.parse_args()

    os.makedirs(WORK_DIR, exist_ok=True)

    if args.force_setup or not deps_installed():
        run_step("setup.py")
    else:
        print("Skipping setup.py (dependencies already installed).", flush=True)

    if args.force_audio or not os.path.isfile(AUDIO_TIMINGS):
        run_step("generate_audio.py")
    else:
        print("Skipping generate_audio.py (audio already exists).", flush=True)

    rec_ready = (
        os.path.isfile(RAW_VIDEO)
        and os.path.isfile(SCENE_MARKS)
        and os.path.isfile(ZOOM_PLAN)
    )
    if args.force_record or not rec_ready:
        run_step("record_demo.py")
    else:
        print("Skipping record_demo.py (raw recording already exists).", flush=True)

    run_step("render_video.py")


if __name__ == "__main__":
    main()