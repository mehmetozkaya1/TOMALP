import threading
import time

from PySide6.QtCore import QObject, Signal, Slot

from assistant.core import Reply
from assistant.errors import LLMError


class AssistantWorker(QObject):
    ready = Signal(float)    
    warm_failed = Signal(str)       
    replied = Signal(object, float)        
    approval_requested = Signal(str, object, str)  
    # Ses (🎤 düğmesi)
    listen_state = Signal(str)      # "loading", "calibrating", "waiting", "speaking", "done"
    heard = Signal(str)             # duyulan metin ("" = hiçbir şey duyulmadı / iptal)
    voice_failed = Signal(str)      # mikrofon / Whisper / ses hatası
    level = Signal(float)           # mikrofon seviyesi (çekirdek animasyonu için; saniyede en çok ~30)
    speaking = Signal(bool)         # sesli okuma başladı / bitti
    LEVEL_INTERVAL = 1 / 30

    def __init__(self, assistant_factory, voice_factory=None):
        """voice_factory() -> (recorder, transcriber, speaker). İlk 🎤 tıklamasında bir kez çağrılır
        (Whisper yüklemesi birkaç saniye sürdüğü için açılışta değil)."""
        super().__init__()
        self._factory = assistant_factory
        self._voice_factory = voice_factory
        self.voice = None
        self._listen_cancelled = False
        self._last_level = 0.0
        self.assistant = None
        self._approval_event = threading.Event()
        self._approval_answer = False
        self._closing = False

    def approver(self, tool_name, args, reason):
        if self._closing:
            return False
        self._approval_answer = False
        self._approval_event.clear()
        self.approval_requested.emit(tool_name, args, reason)
        self._approval_event.wait()
        return self._approval_answer is True and not self._closing

    def answer_approval(self, approved):
        self._approval_answer = approved
        self._approval_event.set()

    def close(self):
        self._closing = True
        self._approval_event.set()
        self.cancel_listen()
        self.stop_speaking()

    # ---- ses: bu iki metot ANA thread'den çağrılır (worker meşgulken de çalışmalı) ----
    def prepare_listen(self):
        self._listen_cancelled = False

    def cancel_listen(self):
        # Model hâlâ yükleniyorsa kayıt henüz başlamadı; bayrak, başlamadan iptal edilmesini sağlar.
        self._listen_cancelled = True
        if self.voice is not None:
            self.voice[0].cancel()

    def stop_speaking(self):
        if self.voice is not None:
            self.voice[2].stop()

    @Slot()
    def listen(self):
        try:
            if self.voice is None:
                if self._voice_factory is None:
                    raise RuntimeError("Ses desteği yapılandırılmamış.")
                self.listen_state.emit("loading")
                self.voice = self._voice_factory()
            recorder, transcriber, _ = self.voice
            if self._listen_cancelled:
                self.heard.emit("")
                return
            self._last_level = 0.0
            audio = recorder.record(on_state=self.listen_state.emit, on_level=self._emit_level)
            if self._listen_cancelled:
                audio = None
            text = transcriber.transcribe(audio) if audio is not None else ""
        except Exception as e:     # VoiceError ya da beklenmeyen hata: pencere kilitli kalmasın
            self.voice_failed.emit(str(e))
            return
        self.heard.emit(text)

    def _emit_level(self, value):
        now = time.perf_counter()
        if now - self._last_level >= self.LEVEL_INTERVAL:     # arayüzü sinyale boğmamak için seyrelt
            self._last_level = now
            self.level.emit(float(value))

    @Slot(str)
    def speak(self, text):
        if self.voice is None or self._closing:
            return
        self.speaking.emit(True)
        try:
            self.voice[2].speak(text)
        except Exception as e:
            self.voice_failed.emit(f"Sesli okunamadı: {e}")
        finally:
            self.speaking.emit(False)

    @Slot()
    def warm_up(self):
        start = time.perf_counter()
        try:
            if self.assistant is None:
                self.assistant = self._factory(self.approver)
            self.assistant.warm_up()
        except LLMError as e:
            self.warm_failed.emit(str(e))
            return
        except Exception as e:
            self.warm_failed.emit(f"{type(e).__name__}: {e}")
            return
        self.ready.emit(time.perf_counter() - start)

    @Slot(str)
    def handle(self, text):
        start = time.perf_counter()
        try:
            reply = self.assistant.handle(text)
        except Exception as e:
            reply = Reply(kind="error", message=f"Beklenmeyen hata: {type(e).__name__}: {e}")
        self.replied.emit(reply, time.perf_counter() - start)
