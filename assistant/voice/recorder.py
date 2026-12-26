"""Mikrofondan kayıt: konuşma başlayınca kaydeder, susunca kendiliğinden durur.

Konuşma algılama sadece ses seviyesine (RMS) bakar: işlemciye yük bindirmez. İlk ~0.3 sn'de
ortam gürültüsü ölçülür ve eşik ona göre ayarlanır (sessiz oda ile kütüphane farklı)."""
import queue
import threading

import numpy as np

from assistant.errors import VoiceError

SAMPLE_RATE = 16000
BLOCK_SEC = 0.03          # 30 ms'lik parçalar halinde okunur


class SpeechDetector:
    """Gelen ses parçalarına bakıp kaydın durumunu söyler (mikrofondan bağımsız; test edilebilir).
    Durumlar: 'calibrating', 'waiting' (konuşma bekleniyor), 'speaking', 'done' (konuşma bitti),
    'timeout' (hiç konuşulmadı)."""

    def __init__(self, silence_sec=0.8, max_sec=15.0, no_speech_timeout_sec=6.0,
                 block_sec=BLOCK_SEC, calibration_sec=0.3, min_threshold=0.01, factor=3.0,
                 start_blocks=3):
        self.block_sec = block_sec
        self.silence_blocks = max(1, round(silence_sec / block_sec))
        self.max_blocks = round(max_sec / block_sec)
        self.timeout_blocks = round(no_speech_timeout_sec / block_sec)
        self.calibration_blocks = max(1, round(calibration_sec / block_sec))
        self.min_threshold = min_threshold
        self.factor = factor
        self.start_blocks = start_blocks      # bu kadar ardışık yüksek parça = konuşma başladı (tık sesi sayılmaz)
        self.noise = []
        self.threshold = None
        self.blocks = 0
        self.loud_run = 0
        self.speech_start = None              # konuşmanın başladığı parça numarası
        self.silent_run = 0
        self.state = "calibrating"

    @staticmethod
    def rms(block):
        return float(np.sqrt(np.mean(np.square(block, dtype=np.float64)))) if len(block) else 0.0

    def feed(self, block):
        level = self.rms(block)
        self.blocks += 1
        if self.state == "calibrating":
            self.noise.append(level)
            if len(self.noise) >= self.calibration_blocks:
                self.threshold = max(self.min_threshold, float(np.median(self.noise)) * self.factor)
                self.state = "waiting"
            return self.state

        loud = level > self.threshold
        if self.state == "waiting":
            self.loud_run = self.loud_run + 1 if loud else 0
            if self.loud_run >= self.start_blocks:
                self.state = "speaking"
                self.speech_start = self.blocks - self.start_blocks
            elif self.blocks >= self.timeout_blocks:
                self.state = "timeout"
        elif self.state == "speaking":
            self.silent_run = 0 if loud else self.silent_run + 1
            if self.silent_run >= self.silence_blocks or self.blocks - self.speech_start >= self.max_blocks:
                self.state = "done"
        return self.state


def _open_stream(callback):
    import sounddevice as sd   # ses kütüphanesi sadece kayıt gerçekten yapılırken yüklensin
    return sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                          blocksize=int(SAMPLE_RATE * BLOCK_SEC), callback=callback)


class Recorder:
    def __init__(self, silence_sec=0.8, max_sec=15.0, no_speech_timeout_sec=6.0):
        self.silence_sec = silence_sec
        self.max_sec = max_sec
        self.no_speech_timeout_sec = no_speech_timeout_sec
        self._cancel = threading.Event()

    @classmethod
    def from_config(cls, voice_config):
        return cls(voice_config.get("silence_sec", 0.8), voice_config.get("max_record_sec", 15),
                   voice_config.get("no_speech_timeout_sec", 6))

    def cancel(self):
        """Başka bir thread'den (örneğin arayüzdeki mikrofon düğmesi) kaydı durdurur."""
        self._cancel.set()

    def record(self, on_state=None, on_level=None):
        """Konuşmayı kaydeder. 16 kHz mono float32 dizi döndürür; hiç konuşulmadıysa veya
        iptal edildiyse None. on_state(durum) ve on_level(seviye) arayüz/animasyon içindir."""
        self._cancel.clear()
        detector = SpeechDetector(self.silence_sec, self.max_sec, self.no_speech_timeout_sec)
        blocks = queue.Queue()

        def callback(indata, frames, time_info, status):
            blocks.put(indata[:, 0].copy())

        try:
            stream = _open_stream(callback)
        except Exception as e:
            raise VoiceError(f"Mikrofon açılamadı: {type(e).__name__}: {e}") from e

        audio, state = [], None
        with stream:
            while not self._cancel.is_set():
                try:
                    block = blocks.get(timeout=1.0)
                except queue.Empty:
                    raise VoiceError("Mikrofondan ses gelmiyor (bağlantı kesilmiş olabilir).")
                audio.append(block)
                new_state = detector.feed(block)
                if on_level:
                    on_level(detector.rms(block))
                if new_state != state:
                    state = new_state
                    if on_state:
                        on_state(state)
                if state in ("done", "timeout"):
                    break

        if self._cancel.is_set() or state != "done":
            return None
        # Konuşmadan 0.3 sn öncesinden başla (ilk hece kesilmesin); sondaki uzun sessizliği at.
        pre_roll = round(0.3 / BLOCK_SEC)
        start = max(0, detector.speech_start - pre_roll)
        end = len(audio) - max(0, detector.silent_run - round(0.2 / BLOCK_SEC))
        return np.concatenate(audio[start:end])
