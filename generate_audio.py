import asyncio
import json
import os
import subprocess
import edge_tts

WORK_DIR = "/kaggle/working/tallyman_demo"
AUDIO_DIR = os.path.join(WORK_DIR, "audio")

VOICE = "en-US-AndrewMultilingualNeural"
RATE = "+2%"

SCENES = [
    (
        "01_hook",
        "Managing WooCommerce stock one product page at a time is slow, repetitive, and easy to mess up. Meet Tallyman, a fast, native inventory manager built right inside your WordPress admin.",
    ),
    (
        "02_inline",
        "Instead of clicking into dozens of individual products, edit stock quantities, regular prices, and statuses directly in one clean spreadsheet view. Every cell responds immediately, highlighting modified rows so you always know what is staged before anything goes live on your store.",
    ),
    (
        "03_batch",
        "Need to update a whole collection at once? Select multiple products, open the bulk adjustment bar, and increase or decrease stock by a fixed amount or percentage. Tallyman lets you preview every single change side by side, then commit the entire batch in one click with zero page reloads.",
    ),
    (
        "04_ledger",
        "Never wonder why a stock count changed. Every manual edit, bulk update, and order deduction is recorded automatically in the audit history ledger. Inspect exactly who changed what, the before and after quantities, and the exact timestamp with complete accountability.",
    ),
    (
        "05_planner",
        "Stay ahead of stockouts with built-in local reorder forecasting. Tallyman analyzes your store's order history to calculate daily sales velocity and estimated days of stock left, flagging low-stock products early so you can restock before you lose sales.",
    ),
    (
        "06_filters",
        "When your catalog grows, finding the right item takes milliseconds. Filter by stock status, category, or low-stock threshold, or type any SKU or product name into the instant search bar.",
    ),
    (
        "07_outro",
        "Tallyman is free on WordPress.org, fully HPOS compatible, and built with zero external tracking. Install it today and take control of your WooCommerce inventory.",
    ),
]


def probe_duration(path):
    res = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            path,
        ],
        capture_output=True, text=True, check=True,
    )
    return float(res.stdout.strip())


def group_words_into_captions(words, max_words=8, max_chars=52):
    if not words:
        return []

    captions = []
    buf = []
    buf_chars = 0

    for w in words:
        txt = w["text"].strip()
        if not txt:
            continue
        add_len = len(txt) + (1 if buf else 0)
        if buf and (len(buf) >= max_words or buf_chars + add_len > max_chars):
            captions.append({
                "start": round(buf[0]["start"], 3),
                "end": round(buf[-1]["end"], 3),
                "text": " ".join(x["text"] for x in buf),
            })
            buf = []
            buf_chars = 0

        buf.append({"start": w["start"], "end": w["end"], "text": txt})
        buf_chars += len(txt) + (1 if len(buf) > 1 else 0)

        if txt.endswith((".", "!", "?", ",")) and len(buf) >= 4:
            captions.append({
                "start": round(buf[0]["start"], 3),
                "end": round(buf[-1]["end"], 3),
                "text": " ".join(x["text"] for x in buf),
            })
            buf = []
            buf_chars = 0

    if buf:
        captions.append({
            "start": round(buf[0]["start"], 3),
            "end": round(buf[-1]["end"], 3),
            "text": " ".join(x["text"] for x in buf),
        })

    return captions


async def synth_scene(name, text):
    mp3_path = os.path.join(AUDIO_DIR, f"{name}.mp3")
    wav_path = os.path.join(AUDIO_DIR, f"{name}.wav")

    communicate = edge_tts.Communicate(text, VOICE, rate=RATE)
    words = []

    with open(mp3_path, "wb") as f:
        async for chunk in communicate.stream():
            ctype = chunk.get("type")
            if ctype == "audio":
                f.write(chunk["data"])
            elif ctype == "WordBoundary":
                start_s = chunk["offset"] / 10_000_000.0
                dur_s = chunk["duration"] / 10_000_000.0
                words.append({
                    "start": start_s,
                    "end": start_s + dur_s,
                    "text": chunk["text"],
                })

    subprocess.run(
        [
            "ffmpeg", "-y", "-i", mp3_path,
            "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le",
            wav_path,
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    os.remove(mp3_path)

    dur = probe_duration(wav_path)
    captions = group_words_into_captions(words)
    if not captions:
        captions = [{"start": 0.0, "end": round(dur, 3), "text": text}]

    print(f"Generated {name}.wav ({dur:.2f}s, {len(captions)} captions)", flush=True)
    return {"duration": round(dur, 3), "captions": captions}


async def main():
    os.makedirs(AUDIO_DIR, exist_ok=True)
    timings = {}
    for name, text in SCENES:
        timings[name] = await synth_scene(name, text)

    timings_path = os.path.join(AUDIO_DIR, "timings.json")
    with open(timings_path, "w", encoding="utf-8") as f:
        json.dump(timings, f, indent=2)

    print(f"Saved timings to {timings_path}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())