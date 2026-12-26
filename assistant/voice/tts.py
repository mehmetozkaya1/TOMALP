"""Yazıyı sesli okur. İki seçenek var (config.yaml → voice.tts_engine):

  "piper"   : Piper, Türkçe erkek sesi (dfki). 63 MB model, okurken kısa süre işlemci kullanır. Lisans: CC BY-NC-SA 4.0 (ticari kullanım yok).
  "windows" : Windows'un kendi Türkçe sesi (Microsoft Tolga, erkek). Kurulum yok, anında, işlemciyi yormaz.

İkisi de ekran kartı kullanmaz. Denemek için:
    python -m assistant.voice.tts --engine piper  "Hesap makinesini açtım."
    python -m assistant.voice.tts --engine windows "Hesap makinesini açtım."
"""
import argparse
import asyncio
import io
import re
import wave
from pathlib import Path

import numpy as np

from assistant.errors import VoiceError

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PIPER_VOICE = ROOT / "models" / "piper" / "tr_TR-dfki-medium.onnx"


def clean_for_speech(text):
    """Ekranda iyi duran ama okununca garip olan şeyleri düzeltir."""
    text = re.sub(r"%\s?(\d+(?:[.,]\d+)?)", r"yüzde \1", text)        # %73 → yüzde 73 (Türkçede önce 'yüzde')
    text = re.sub(r"(\d)\.(\d)", r"\1,\2", text)                         # 15.7 → 15,7 (on beş virgül yedi)
    text = re.sub(r"[*_`#>\[\]{}]", " ", text)                           # markdown / JSON işaretleri
    text = text.replace("\\", " ").replace("/", " ")                    # yollar: C:\Users\... harf harf okunmasın
    return re.sub(r"\s+", " ", text).strip()


def _play(audio, sample_rate):
    import sounddevice as sd   # sadece gerçekten çalınırken yüklensin
    sd.play(audio, sample_rate)
    sd.wait()


def _stop_playback():
    import sounddevice as sd
    sd.stop()


class Speaker:
    """Ortak arayüz: synthesize(metin) -> (ses, örnekleme hızı); speak(metin) okur ve bitene kadar bekler."""
    name = "?"

    def synthesize(self, text):
        raise NotImplementedError

    def speak(self, text):
        text = clean_for_speech(text or "")
        if not text:
            return
        audio, sample_rate = self.synthesize(text)
        try:
            _play(audio, sample_rate)
        except Exception as e:
            raise VoiceError(f"Ses çalınamadı: {type(e).__name__}: {e}") from e

    def stop(self):
        """Okumayı yarıda keser (başka bir thread'den çağrılabilir)."""
        try:
            _stop_playback()
        except Exception:
            pass


def _load_piper(path):
    from piper_tts import PiperVoice   # ~1 sn; sadece Piper seçilirse yüklensin
    return PiperVoice.load(str(path))


class PiperSpeaker(Speaker):
    name = "piper"

    def __init__(self, voice_path=DEFAULT_PIPER_VOICE, length_scale=1.0):
        voice_path = Path(voice_path)
        if not voice_path.exists():
            raise VoiceError(f"Piper ses dosyası bulunamadı: {voice_path}")
        try:
            self.voice = _load_piper(voice_path)
        except Exception as e:
            raise VoiceError(f"Piper yüklenemedi: {type(e).__name__}: {e}") from e
        self.length_scale = length_scale    # 1.0 normal; küçük = hızlı (0.85 ≈ %15 hızlı)

    def synthesize(self, text):
        from piper_tts import SynthesisConfig
        try:
            chunks = list(self.voice.synthesize(text, syn_config=SynthesisConfig(length_scale=self.length_scale)))
        except Exception as e:
            raise VoiceError(f"Piper seslendiremedi: {type(e).__name__}: {e}") from e
        if not chunks:
            return np.zeros(0, dtype="float32"), 22050
        return np.concatenate([c.audio_float_array for c in chunks]).astype("float32"), chunks[0].sample_rate


def _windows_synthesize_wav(text, language, rate):
    """Windows OneCore sesiyle WAV baytları üretir (Microsoft Tolga)."""
    from winrt.windows.media.speechsynthesis import SpeechSynthesizer
    from winrt.windows.storage.streams import DataReader

    async def run():
        synth = SpeechSynthesizer()
        voices = [v for v in SpeechSynthesizer.all_voices if v.language == language]
        if not voices:
            raise VoiceError(f"Windows'ta {language} sesi kurulu değil (Ayarlar > Zaman ve dil > Konuşma).")
        synth.voice = voices[0]
        synth.options.speaking_rate = rate
        stream = await synth.synthesize_text_to_stream_async(text)
        reader = DataReader(stream.get_input_stream_at(0))
        await reader.load_async(stream.size)
        data = bytearray(stream.size)
        reader.read_bytes(data)
        return bytes(data)

    return asyncio.run(run())


class WindowsSpeaker(Speaker):
    name = "windows"

    def __init__(self, language="tr-TR", rate=1.0):
        self.language = language
        self.rate = rate        # 1.0 normal; 1.2 = %20 hızlı

    def synthesize(self, text):
        try:
            data = _windows_synthesize_wav(text, self.language, self.rate)
        except VoiceError:
            raise
        except Exception as e:
            raise VoiceError(f"Windows sesi seslendiremedi: {type(e).__name__}: {e}") from e
        with wave.open(io.BytesIO(data)) as w:
            sample_rate, width, channels = w.getframerate(), w.getsampwidth(), w.getnchannels()
            frames = w.readframes(w.getnframes())
        if width != 2:
            raise VoiceError(f"Beklenmeyen WAV biçimi (örnek genişliği {width} bayt)")
        audio = np.frombuffer(frames, dtype="<i2").astype("float32") / 32768.0
        if channels > 1:
            audio = audio.reshape(-1, channels).mean(axis=1)
        return audio, sample_rate


def make_speaker(voice_config):
    """config.yaml'daki voice bölümüne göre konuşucuyu oluşturur."""
    engine = voice_config.get("tts_engine", "piper")
    if engine == "piper":
        return PiperSpeaker(ROOT / voice_config.get("piper_voice", "models/piper/tr_TR-dfki-medium.onnx"),
                            voice_config.get("piper_length_scale", 1.0))
    if engine == "windows":
        return WindowsSpeaker(voice_config.get("windows_language", "tr-TR"), voice_config.get("windows_rate", 1.0))
    raise VoiceError(f"Bilinmeyen ses motoru: {engine!r} (seçenekler: piper, windows)")


def main():
    parser = argparse.ArgumentParser(description="Metni sesli okur (iki sesi karşılaştırmak için).")
    parser.add_argument("text", nargs="?", default="Hesap makinesini açtım. İndirilenler klasöründe 26 PDF dosyası var. "
                                                    "RAM'inin %73'ü dolu. Bilgisayar 10 dakika sonra kapatılacak, onaylıyor musun?")
    parser.add_argument("--engine", choices=["piper", "windows", "both"], default="both")
    parser.add_argument("--speed", type=float, default=1.0, help="1.0 normal, 1.2 = %%20 hızlı, 0.9 = yavaş")
    args = parser.parse_args()
    engines = ["piper", "windows"] if args.engine == "both" else [args.engine]
    for engine in engines:
        print(f"▶ {engine}: {args.text}")
        if engine == "piper":
            speaker = PiperSpeaker(length_scale=1.0 / args.speed)
        else:
            speaker = WindowsSpeaker(rate=args.speed)
        speaker.speak(args.text)


if __name__ == "__main__":
    main()
