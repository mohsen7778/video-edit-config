import inspect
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
        "Managing WooCommerce stock one product page at a time is slow and repetitive. Meet Tallyman. Check your total units and retail value at a glance right inside your WordPress admin!",
    ),
    (
        "02_inline",
        "Skip opening dozens of product pages. Update stock inline using quick plus or minus math and see every staged change highlighted live before anything goes live!",
    ),
    (
        "03_batch",
        "Every edit stages automatically in the bottom batch bar. Pick a reason like Restock or discard anytime then click Update Stock to commit your entire batch in one click with zero page reloads!",
    ),
    (
        "04_ledger",
        "Never guess why an inventory number changed. The Audit Ledger logs every edit with exact before and after counts plus user details and batch IDs so you can search any SKU or filter by source instantly!",
    ),
    (
        "05_planner",
        "Stay ahead of stockouts with Smart Planner. Spot critical risk SKUs and daily sales velocity or test promo and peak demand multipliers and export your reorder CSV in seconds!",
    ),
    (
        "06_filters",
        "Finding any product takes milliseconds. Filter by stock health or sort by risk export your grid to CSV or type any product name or SKU into the instant search bar!",
    ),
    (
        "07_outro",
        "Tallyman is free on WordPress.org and fully HPOS compatible with zero external tracking. Install it today and take full control of your WooCommerce inventory!",
    ),
]


def fade_edges(audio, sample_rate, fade_ms=12):
    out = audio.copy()
    fade = min(int(sample_rate * fade_ms / 1000), len(out) // 4)
    if fade > 0:
        out[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
        out[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
    return out


def save_wav_pcm16(wav_tensor, sample_rate, out_path):
    audio = wav_tensor.detach().cpu().float().numpy()
    if audio.ndim > 1:
        audio = audio.squeeze()
    audio = fade_edges(np.clip(audio, -1.0, 1.0), sample_rate)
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

    gen_params = inspect.signature(model.generate).parameters
    gen_kwargs = {"exaggeration": 0.65, "cfg_weight": 0.50}
    if "temperature" in gen_params:
        gen_kwargs["temperature"] = 0.80
    if "min_p" in gen_params:
        gen_kwargs["min_p"] = 0.05
    if "top_p" in gen_params:
        gen_kwargs["top_p"] = 1.0

    timings = {}
    total_dur = 0.0
    for name, text in SCENES:
        wav_path = os.path.join(AUDIO_DIR, f"{name}.wav")
        print(f"Synthesizing {name}...", flush=True)
        wav = model.generate(text, **gen_kwargs)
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
