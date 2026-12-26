"""Whisper modellerini senin ses kayıtlarınla karşılaştırır.

Ölçülenler (her model/cihaz için):
  - WER: kelime hata oranı (yazıya çevirme ne kadar yanlış; düşük = iyi)
  - komut doğruluğu: yazıya çevrilen cümle Qwen'e verildiğinde DOĞRU araç + argüman seçiliyor mu
    (araçlar ÇALIŞTIRILMAZ; sadece brain.think çağrılır, değerlendirme setindeki kurallarla puanlanır)
  - süre: bir cümleyi yazıya çevirme süresi
  - işlemci: yazıya çevirirken ortalama kaç çekirdek meşgul (16 mantıksal çekirdekten)
  - ekran kartı: Qwen yüklüyken Whisper'ın eklediği bellek

Kullanım (proje klasöründe, önce record_samples.py ile kayıt al):
    python tests/voice/measure_whisper.py
    python tests/voice/measure_whisper.py --configs cpu:small,cpu:large-v3-turbo --threads 4
"""
import argparse
import csv
import gc
import re
import statistics
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "eval"))


def add_cuda_dll_dirs():
    """pip ile kurulan cuBLAS/cuDNN DLL'leri (site-packages/nvidia/*/bin) Windows'ta kendiliğinden bulunmaz."""
    import os
    import site
    for base in site.getsitepackages():
        for bin_dir in Path(base).glob("nvidia/*/bin"):
            os.add_dll_directory(str(bin_dir))
            os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ["PATH"]


add_cuda_dll_dirs()

from faster_whisper import WhisperModel  # noqa: E402

from assistant.brain import think  # noqa: E402
from assistant.errors import LLMError  # noqa: E402
from assistant.llm import OllamaClient, load_config  # noqa: E402
from run_eval import TEST_SET, evaluate_row  # noqa: E402

REC_DIR = ROOT / "tests" / "voice" / "recordings"
DEFAULT_CONFIGS = "cpu:small,cpu:medium,cpu:large-v3-turbo,cuda:small"
# Whisper'a "bu sözcükler geçebilir" ipucu: uygulama/klasör adları ve İngilizce terimler.
VOCAB_PROMPT = ("Masaüstü, İndirilenler, Belgeler, Resimler, Müzik, Videolar, klasör, PDF, Chrome, Edge, Word, "
                "Not Defteri, Hesap Makinesi, Paint, Wi-Fi, Bluetooth, RAM, disk, şarj, pil, bilgisayarı kapat, "
                "kilitle, Tomalp.")


def normalize_words(text):
    """WER için: Türkçe küçük harf, noktalama ve kesme işareti yok ('PDF'leri' -> 'pdfleri')."""
    text = text.replace("İ", "i").replace("I", "ı").lower()
    text = text.replace("'", "").replace("’", "")
    text = re.sub(r"[^\w\s]", " ", text)
    return text.split()


def wer(reference, hypothesis):
    """Kelime hata oranı: (ekleme + silme + değiştirme) / referans kelime sayısı."""
    ref, hyp = normalize_words(reference), normalize_words(hypothesis)
    dist = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, start=1):
        prev, dist[0] = dist[0], i
        for j, h in enumerate(hyp, start=1):
            prev, dist[j] = dist[j], min(dist[j] + 1, dist[j - 1] + 1, prev + (r != h))
    return dist[-1] / max(len(ref), 1)


def gpu_used_mib():
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10).stdout
        return int(out.strip().splitlines()[0])
    except Exception:
        return None


OPTIONS = {"beam_size": 1, "initial_prompt": None}


def transcribe(model, path):
    segments, _info = model.transcribe(str(path), language="tr", beam_size=OPTIONS["beam_size"],
                                       initial_prompt=OPTIONS["initial_prompt"],
                                       vad_filter=False, condition_on_previous_text=False)
    return " ".join(s.text.strip() for s in segments).strip()   # segments tembel: burada çalışır


def measure(config, samples, rows, client, threads):
    # "cihaz:model" ya da "cihaz:model:hesap_tipi" (örneğin cuda:small:float16)
    parts = config.split(":")
    device, name = parts[0], parts[1]
    compute_type = parts[2] if len(parts) > 2 else ("int8" if device == "cpu" else "int8_float16")
    before = gpu_used_mib()
    load_start = time.perf_counter()
    try:
        model = WhisperModel(name, device=device, compute_type=compute_type, cpu_threads=threads)
        transcribe(model, REC_DIR / samples[0]["dosya"])        # ısınma (ilk çağrı hep yavaş)
    except Exception as e:
        print(f"  ✗ {config} yüklenemedi: {type(e).__name__}: {str(e)[:160]}")
        return None, []
    load_sec = time.perf_counter() - load_start
    gpu_added = (gpu_used_mib() - before) if (before is not None and device == "cuda") else 0

    process = psutil.Process()
    cores = psutil.cpu_count(logical=True)
    details = []
    for sample in samples:
        path = REC_DIR / sample["dosya"]
        cpu_before = sum(process.cpu_times()[:2])
        start = time.perf_counter()
        text = transcribe(model, path)
        seconds = time.perf_counter() - start
        busy_cores = (sum(process.cpu_times()[:2]) - cpu_before) / max(seconds, 1e-6)

        row = rows[int(sample["satir"])]
        command_ok = None
        if client is not None:
            try:
                command_ok = evaluate_row(row, think(client, text))["full_ok"] if text else False
            except LLMError:
                command_ok = False
        details.append({"config": config, "dosya": sample["dosya"], "istek": sample["istek"], "duyulan": text,
                        "wer": round(wer(sample["istek"], text), 3), "sure_sn": round(seconds, 2),
                        "cekirdek": round(busy_cores, 1), "komut_dogru": command_ok})
        mark = "" if command_ok is None else ("✓" if command_ok else "✗")
        print(f"  {mark} {seconds:4.1f} sn  {sample['istek']!r} → {text!r}")

    del model
    gc.collect()
    commands = [d["komut_dogru"] for d in details if d["komut_dogru"] is not None]
    summary = {
        "config": config,
        "wer_ort": round(statistics.mean(d["wer"] for d in details), 3),
        "tam_dogru_cumle": sum(d["wer"] == 0 for d in details),
        "komut_dogru": f"{sum(commands)}/{len(commands)}" if commands else "-",
        "sure_ort_sn": round(statistics.mean(d["sure_sn"] for d in details), 2),
        "sure_max_sn": round(max(d["sure_sn"] for d in details), 2),
        "cekirdek_ort": round(statistics.mean(d["cekirdek"] for d in details), 1),
        "islemci_yuzde": round(100 * statistics.mean(d["cekirdek"] for d in details) / cores, 0),
        "gpu_ek_mib": gpu_added,
        "yukleme_sn": round(load_sec, 1),
    }
    return summary, details


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--configs", default=DEFAULT_CONFIGS)
    parser.add_argument("--threads", type=int, default=4, help="Whisper'ın kullanacağı en fazla işlemci çekirdeği")
    parser.add_argument("--no-llm", action="store_true", help="komut doğruluğunu ölçme (Qwen'i yükleme)")
    parser.add_argument("--beam", type=int, default=1, help="arama genişliği (1 = en hızlı)")
    parser.add_argument("--vocab", action="store_true", help="Whisper'a sözlük ipucu ver")
    args = parser.parse_args()
    OPTIONS["beam_size"] = args.beam
    OPTIONS["initial_prompt"] = VOCAB_PROMPT if args.vocab else None
    print(f"Ayarlar: beam={args.beam}, sözlük ipucu={'açık' if args.vocab else 'kapalı'}")

    samples = list(csv.DictReader((REC_DIR / "manifest.csv").open(encoding="utf-8-sig")))
    rows = list(csv.DictReader(TEST_SET.open(encoding="utf-8-sig")))
    client = None
    if not args.no_llm:
        client = OllamaClient(load_config()["llm"])
        think(client, "Not defterini aç")     # Qwen ekran kartına yüklensin: ölçüm gerçek koşulda olsun
        print(f"Qwen yüklü; ekran kartı: {gpu_used_mib()} MiB dolu")

    summaries, all_details = [], []
    for config in args.configs.split(","):
        print(f"\n=== {config} ===")
        summary, details = measure(config.strip(), samples, rows, client, args.threads)
        if summary:
            summaries.append(summary)
            all_details += details

    stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    if all_details:
        with (REC_DIR / f"whisper_{stamp}.csv").open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(all_details[0].keys()))
            writer.writeheader()
            writer.writerows(all_details)

    print("\n" + "=" * 100)
    header = ["config", "wer_ort", "tam_dogru_cumle", "komut_dogru", "sure_ort_sn", "sure_max_sn",
              "cekirdek_ort", "islemci_yuzde", "gpu_ek_mib", "yukleme_sn"]
    print(" | ".join(f"{h:>14}" for h in header))
    for s in summaries:
        print(" | ".join(f"{str(s[h]):>14}" for h in header))

    if client is not None:   # GPU'yu boşalt
        import requests
        cfg = load_config()["llm"]
        requests.post(cfg["base_url"] + "/api/generate", json={"model": cfg["model"], "keep_alive": 0})


if __name__ == "__main__":
    main()
