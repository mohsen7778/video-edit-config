import json
import os
import wave
import numpy as np
import torch
from chatterbox.tts import ChatterboxTTS

WORK_DIR = "/kaggle/working/tallyman_demo"
AUDIO_DIR = os.path.join(WORK_DIR, "audio")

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


def save_wav_pcm16(wav_tensor, sample_rate, out_path):
    audio = wav_tensor.detach().cpu().float().numpy()
    if audio.ndim > 1:
        audio = audio.squeeze()
    audio = np.clip(audio, -1.0, 1.0)
    pcm16 = (audio * 32767.0).astype(np.int16)

    with wave.open(out_path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(pcm16.tobytes())

    return len(pcm16) / float(sample_rate)


def build_captions(text, duration, max_words=9):
    words = text.split()
    if not words:
        return []
    chunks = [" ".join(words[i : i + max_words]) for i in range(0, len(words), max_words)]
    total_chars = sum(len(c) for c in chunks) or 1
    captions = []
    cursor = 0.0
    for idx, chunk in enumerate(chunks):
        share = (len(chunk) / float(total_chars)) * duration
        end = duration if idx == len(chunks) - 1 else cursor + share
        captions.append({
            "start": round(cursor, 3),
            "end": round(end, 3),
            "text": chunk,
        })
        cursor = end
    return captions


def main():
    os.makedirs(AUDIO_DIR, exist_ok=True)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Loading ChatterboxTTS on {device}...", flush=True)
    model = ChatterboxTTS.from_pretrained(device=device)

    timings = {}
    total_dur = 0.0
    for name, text in SCENES:
        wav_path = os.path.join(AUDIO_DIR, f"{name}.wav")
        print(f"Synthesizing {name}...", flush=True)
        wav = model.generate(text, exaggeration=0.45, cfg_weight=0.5)
        dur = save_wav_pcm16(wav, model.sr, wav_path)
        total_dur += dur
        timings[name] = {
            "duration": round(dur, 3),
            "wav": wav_path,
            "captions": build_captions(text, dur),
        }
        print(f"  -> {name}.wav ({dur:.2f}s)", flush=True)

    timings_path = os.path.join(AUDIO_DIR, "timings.json")
    with open(timings_path, "w", encoding="utf-8") as f:
        json.dump(timings, f, indent=2)

    print(f"All {len(SCENES)} scenes generated ({total_dur:.2f}s total).", flush=True)


if __name__ == "__main__":
    main()
