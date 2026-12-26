"""Konuşmayı yazıya çevirir (faster-whisper).

Varsayılan: small model, ekran kartında, float16. Ölçüm sonucu (tests/voice/measure_whisper.py):
cümle başına ~0.2 sn, işlemciyi yormuyor ve Qwen'i yavaşlatmıyor. Ekran kartı açılamazsa
(sürücü/kütüphane sorunu) işlemciye düşer; hangi cihazda çalıştığı self.device'ta yazar."""
import os
import site
import sys
from pathlib import Path

from assistant.errors import VoiceError

SAMPLE_RATE = 16000   # Whisper 16 kHz mono float32 bekler

# Whisper'a "bu sözcükler geçebilir" ipucu: uygulama/klasör adları ve İngilizce terimler.
VOCAB_PROMPT = ("Masaüstü, İndirilenler, Belgeler, Resimler, Müzik, Videolar, klasör, PDF, Chrome, Edge, Word, "
                "Not Defteri, Hesap Makinesi, Paint, Wi-Fi, Bluetooth, RAM, disk, şarj, pil, bilgisayarı kapat, "
                "kilitle, Tomalp.")

_dll_dirs_added = False


def add_cuda_dll_dirs():
    """pip ile kurulan cuBLAS/cuDNN DLL'leri (site-packages/nvidia/*/bin) Windows'ta kendiliğinden
    bulunmaz; ekran kartında Whisper çalışsın diye arama yoluna eklenir. Bir kez yapılır."""
    global _dll_dirs_added
    if _dll_dirs_added or sys.platform != "win32":
        return
    bases = set(site.getsitepackages()) | {str(Path(sys.prefix) / "Lib" / "site-packages")}
    for base in bases:
        for bin_dir in Path(base).glob("nvidia/*/bin"):
            os.add_dll_directory(str(bin_dir))
            os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")
    _dll_dirs_added = True


def _load_whisper(model, device, compute_type):
    # faster-whisper içe aktarımı yavaş (~1 sn); sadece gerçekten gerektiğinde yüklensin.
    from faster_whisper import WhisperModel
    return WhisperModel(model, device=device, compute_type=compute_type, cpu_threads=4)


class Transcriber:
    def __init__(self, model="small", device="cuda", compute_type="float16"):
        self.model_name = model
        if device == "cuda":
            add_cuda_dll_dirs()
            try:
                self.model = _load_whisper(model, "cuda", compute_type)
                self.device = "cuda"
                return
            except Exception as e:   # sürücü / cuDNN yok / bellek yetmedi
                self.gpu_error = f"{type(e).__name__}: {e}"
        # İşlemci yedeği: int8 en hafif seçenek; en fazla 4 çekirdek kullanır.
        try:
            self.model = _load_whisper(model, "cpu", "int8")
        except Exception as e:
            raise VoiceError(f"Whisper modeli yüklenemedi: {type(e).__name__}: {e}") from e
        self.device = "cpu"

    @classmethod
    def from_config(cls, voice_config):
        return cls(voice_config.get("stt_model", "small"), voice_config.get("stt_device", "cuda"),
                   voice_config.get("stt_compute_type", "float16"))

    def transcribe(self, audio):
        """audio: 16 kHz mono float32 numpy dizisi. Duyulan metni döndürür (sessizse "")."""
        if audio is None or len(audio) == 0:
            return ""
        try:
            segments, _info = self.model.transcribe(
                audio, language="tr", beam_size=5, initial_prompt=VOCAB_PROMPT,
                condition_on_previous_text=False)
            # segments tembel bir üretici: yazıya çevirme ancak döngüde gezinirken gerçekten yapılır.
            return " ".join(segment.text.strip() for segment in segments).strip()
        except Exception as e:
            raise VoiceError(f"Ses yazıya çevrilemedi: {type(e).__name__}: {e}") from e
