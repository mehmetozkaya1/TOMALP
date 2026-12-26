"""Whisper ölçümü için ses kaydı alır: ekrana cümleleri tek tek gösterir, sen okursun.

Çalıştırma (proje klasöründe):  python tests/voice/record_samples.py
Her cümlede: Enter = kaydı başlat, konuş, Enter = durdur. Sonra Enter = kaydet, 't' = tekrar kaydet.
Kayıtlar tests/voice/recordings/ içine gider (git'e eklenmez: senin sesin, kişisel veri)."""
import csv
import sys
import threading
from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf
from rich.console import Console
from rich.panel import Panel

HERE = Path(__file__).resolve().parent
EVAL_CSV = HERE.parent / "eval" / "command_tests.csv"
OUT_DIR = HERE / "recordings"
SAMPLE_RATE = 16000          # Whisper 16 kHz mono bekler
# command_tests.csv'deki satır numaraları (0'dan): çeşitli araçlar, İngilizce sözcükler, riskli ve çok adımlı istekler.
ROWS = [1, 8, 10, 13, 16, 20, 23, 25, 28, 35, 41, 44, 62, 78, 98]

console = Console()


def record():
    """Enter'a basılana kadar mikrofondan kaydeder; 16 kHz mono float32 dizi döndürür."""
    chunks = []
    stop = threading.Event()

    def callback(indata, frames, time_info, status):
        chunks.append(indata.copy())

    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", callback=callback):
        console.print("[bold red]● Kaydediliyor...[/] [dim](bitince Enter)[/]")
        threading.Thread(target=lambda: (input(), stop.set()), daemon=True).start()
        stop.wait()
    return np.concatenate(chunks)[:, 0] if chunks else np.zeros(0, dtype="float32")


def main():
    rows = list(csv.DictReader(EVAL_CSV.open(encoding="utf-8-sig")))
    OUT_DIR.mkdir(exist_ok=True)
    manifest = []
    console.print(Panel.fit(
        "Ekrana gelen cümleyi [bold]normal konuşma hızınla[/] oku.\n"
        "Enter → kayıt başlar, cümleyi oku, Enter → kayıt biter.\n"
        f"Toplam {len(ROWS)} cümle. Mikrofon: {sd.query_devices(kind='input')['name']}",
        title="TOMALP ses kaydı", border_style="cyan"))

    for number, row_index in enumerate(ROWS, start=1):
        row = rows[row_index]
        while True:
            console.print(f"\n[dim]{number}/{len(ROWS)}[/]  [bold cyan]{row['istek']}[/]")
            input("Hazır olunca Enter... ")
            audio = record()
            seconds = len(audio) / SAMPLE_RATE
            peak = float(np.abs(audio).max()) if len(audio) else 0.0
            if seconds < 0.5:
                console.print("[yellow]Kayıt çok kısa, tekrar deneyelim.[/]")
                continue
            console.print(f"[green]✓[/] {seconds:.1f} sn kaydedildi (ses seviyesi {peak:.2f})")
            if peak < 0.02:
                console.print("[yellow]Ses oldukça kısık; mümkünse biraz daha yakından/yüksek sesle tekrar kaydet.[/]")
            if input("Enter = kaydet, t = tekrar kaydet: ").strip().lower() != "t":
                break
        path = OUT_DIR / f"{number:02d}.wav"
        sf.write(path, audio, SAMPLE_RATE)
        manifest.append({"dosya": path.name, "satir": row_index, "istek": row["istek"],
                         "beklenen_arac": row["beklenen_arac"], "beklenen_argumanlar": row["beklenen_argumanlar"]})

    with (OUT_DIR / "manifest.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(manifest[0].keys()))
        writer.writeheader()
        writer.writerows(manifest)
    console.print(f"\n[bold green]Bitti![/] {len(manifest)} kayıt: {OUT_DIR}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        console.print("\n[yellow]Yarıda bırakıldı; kaydedilenler klasörde duruyor ama manifest yazılmadı.[/]")
        sys.exit(1)
