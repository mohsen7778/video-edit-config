import shutil
import subprocess
import sys


def run(cmd):
    print(f"$ {' '.join(cmd)}", flush=True)
    subprocess.run(cmd, check=True)


def main():
    # Install Python dependencies
    run([
        sys.executable, "-m", "pip", "install", "-q", "--upgrade",
        "playwright", "edge-tts", "opencv-python-headless", "numpy",
    ])

    # Install Chromium and system libraries for headless recording & outro rendering
    run([sys.executable, "-m", "playwright", "install", "chromium"])
    try:
        run([sys.executable, "-m", "playwright", "install-deps", "chromium"])
    except subprocess.CalledProcessError:
        print("Warning: install-deps failed (usually already satisfied on Kaggle). Continuing...", flush=True)

    # Verify FFmpeg is available
    if shutil.which("ffmpeg") is None:
        run(["apt-get", "update", "-qq"])
        run(["apt-get", "install", "-y", "-qq", "ffmpeg"])

    print("Environment setup complete.", flush=True)


if __name__ == "__main__":
    main()