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
        "playwright", "chatterbox-tts", "opencv-python-headless", "numpy<2.2",
    ])
    # Remove mismatched pre-installed torchvision so transformers/chatterbox imports cleanly
    run([sys.executable, "-m", "pip", "uninstall", "-y", "torchvision"])

    # Install Chromium and system libraries for headless recording & outro rendering
    run([sys.executable, "-m", "playwright", "install", "chromium"])
    try:
        run([sys.executable, "-m", "playwright", "install-deps", "chromium"])
    except subprocess.CalledProcessError:
        print("Warning: install-deps failed (usually already satisfied on Kaggle). Continuing...", flush=True)

    # Verify FFmpeg and PHP (for local WordPress + SQLite) are available
    apt_pkgs = []
    if shutil.which("ffmpeg") is None:
        apt_pkgs.append("ffmpeg")
    if shutil.which("php") is None:
        apt_pkgs.extend([
            "php-cli", "php-sqlite3", "php-xml", "php-mbstring",
            "php-zip", "php-curl", "php-gd", "php-intl", "unzip",
        ])
    if apt_pkgs:
        run(["apt-get", "update", "-qq"])
        run(["apt-get", "install", "-y", "-qq"] + apt_pkgs)

    print("Environment setup complete.", flush=True)


if __name__ == "__main__":
    main()