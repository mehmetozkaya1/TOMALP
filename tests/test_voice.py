"""Ses tarafı testleri: konuşma algılama, kayıt, Whisper sarmalayıcısı.
Gerçek mikrofon ve gerçek Whisper modeli KULLANILMAZ (conftest'teki guard engeller)."""
import threading

import numpy as np
import pytest

from assistant.errors import VoiceError
from assistant.voice import recorder, stt
from assistant.voice.recorder import BLOCK_SEC, SAMPLE_RATE, Recorder, SpeechDetector

BLOCK = int(SAMPLE_RATE * BLOCK_SEC)


def blocks(level, seconds):
    """Verilen ses seviyesinde (RMS) sabit parçalar."""
    return [np.full(BLOCK, level, dtype="float32") for _ in range(round(seconds / BLOCK_SEC))]


def utterance(noise=0.002, speech=0.2, before=0.6, talk=1.0, after=1.0):
    return blocks(noise, before) + blocks(speech, talk) + blocks(noise, after)


def run_detector(detector, parts):
    states = []
    for block in parts:
        states.append(detector.feed(block))
        if states[-1] in ("done", "timeout"):
            break
    return states


# ---------- SpeechDetector ----------

def test_detector_full_cycle():
    d = SpeechDetector(silence_sec=0.6)
    states = run_detector(d, utterance())
    assert states[0] == "calibrating"
    assert "waiting" in states and "speaking" in states
    assert states[-1] == "done"
    assert d.threshold == pytest.approx(0.01)            # sessiz oda: en düşük eşik kullanılır


def test_detector_adapts_to_noisy_room():
    # Kütüphane gibi gürültülü ortamda eşik yükselir; gürültü konuşma sanılmaz.
    d = SpeechDetector()
    run_detector(d, blocks(0.02, 0.3))
    assert d.threshold == pytest.approx(0.06)
    assert run_detector(d, blocks(0.03, 1.0))[-1] == "waiting"


def test_detector_ignores_short_click():
    d = SpeechDetector(no_speech_timeout_sec=2)
    parts = blocks(0.002, 0.3) + blocks(0.5, BLOCK_SEC * 2) + blocks(0.002, 3)   # 2 parçalık tık
    assert "speaking" not in run_detector(d, parts)


def test_detector_timeout_when_nobody_speaks():
    d = SpeechDetector(no_speech_timeout_sec=1.0)
    states = run_detector(d, blocks(0.002, 3))
    assert states[-1] == "timeout"
    assert len(states) == round(1.0 / BLOCK_SEC)


def test_detector_stops_at_max_duration():
    d = SpeechDetector(max_sec=2.0)
    states = run_detector(d, blocks(0.002, 0.3) + blocks(0.3, 10))
    assert states[-1] == "done"
    assert d.blocks - d.speech_start == round(2.0 / BLOCK_SEC)


def test_detector_short_pause_does_not_end_speech():
    d = SpeechDetector(silence_sec=0.8)
    parts = blocks(0.002, 0.3) + blocks(0.2, 0.5) + blocks(0.002, 0.4) + blocks(0.2, 0.5)
    assert run_detector(d, parts)[-1] == "speaking"     # 0.4 sn ara cümleyi bitirmez


# ---------- Recorder (sahte mikrofon) ----------

class FakeStream:
    """Sahte mikrofon: verilen parçaları callback'e gönderir (gerçek akış gibi ayrı thread'den)."""

    def __init__(self, callback, parts):
        self.callback, self.parts = callback, parts

    def __enter__(self):
        def feed():
            for p in self.parts:
                self.callback(p.reshape(-1, 1), len(p), None, None)
        self.thread = threading.Thread(target=feed, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *exc):
        return False


def fake_mic(monkeypatch, parts):
    monkeypatch.setattr(recorder, "_open_stream", lambda callback: FakeStream(callback, parts))


def test_record_returns_trimmed_speech(monkeypatch):
    fake_mic(monkeypatch, utterance(before=1.0, talk=1.0, after=2.0))
    states = []
    audio = Recorder(silence_sec=0.8).record(on_state=states.append)
    assert states == ["calibrating", "waiting", "speaking", "done"]
    seconds = len(audio) / SAMPLE_RATE
    # 1 sn konuşma + 0.3 sn öncesi + ~0.2 sn sonrası; baştaki/sondaki uzun sessizlik atıldı.
    assert 1.3 <= seconds <= 1.7
    assert audio.dtype == np.float32


def test_record_returns_none_on_silence(monkeypatch):
    fake_mic(monkeypatch, blocks(0.002, 3))
    assert Recorder(no_speech_timeout_sec=1.0).record() is None


def test_record_cancel(monkeypatch):
    rec = Recorder()
    parts = blocks(0.002, 0.3) + blocks(0.2, 5)
    # Konuşma sırasında iptal: seviye geri çağrısının içinden cancel çağrılır (arayüzdeki düğme gibi).
    calls = []

    def on_level(level):
        calls.append(level)
        if len(calls) == 20:
            rec.cancel()

    fake_mic(monkeypatch, parts)
    assert rec.record(on_level=on_level) is None


def test_record_microphone_error(monkeypatch):
    def broken(callback):
        raise OSError("cihaz yok")
    monkeypatch.setattr(recorder, "_open_stream", broken)
    with pytest.raises(VoiceError, match="Mikrofon açılamadı"):
        Recorder().record()


def test_recorder_from_config():
    r = Recorder.from_config({"silence_sec": 1.2, "max_record_sec": 10, "no_speech_timeout_sec": 4})
    assert (r.silence_sec, r.max_sec, r.no_speech_timeout_sec) == (1.2, 10, 4)


# ---------- Transcriber (sahte Whisper) ----------

class Segment:
    def __init__(self, text):
        self.text = text


class FakeWhisper:
    def __init__(self, texts=(" Hesap makinesini", " aç. "), error=None):
        self.texts, self.error, self.calls = texts, error, []

    def transcribe(self, audio, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return (Segment(t) for t in self.texts), None   # gerçek Whisper gibi tembel üretici


def fake_loader(monkeypatch, fail_on=(), model=None):
    loads = []

    def load(name, device, compute_type):
        loads.append((name, device, compute_type))
        if device in fail_on:
            raise RuntimeError(f"{device} yok")
        return model or FakeWhisper()
    monkeypatch.setattr(stt, "_load_whisper", load)
    monkeypatch.setattr(stt, "add_cuda_dll_dirs", lambda: None)
    return loads


def test_transcriber_uses_gpu(monkeypatch):
    loads = fake_loader(monkeypatch)
    t = stt.Transcriber()
    assert t.device == "cuda"
    assert loads == [("small", "cuda", "float16")]


def test_transcriber_falls_back_to_cpu(monkeypatch):
    loads = fake_loader(monkeypatch, fail_on=("cuda",))
    t = stt.Transcriber()
    assert t.device == "cpu" and "cuda yok" in t.gpu_error
    assert loads[-1] == ("small", "cpu", "int8")


def test_transcriber_raises_when_nothing_loads(monkeypatch):
    fake_loader(monkeypatch, fail_on=("cuda", "cpu"))
    with pytest.raises(VoiceError, match="Whisper modeli yüklenemedi"):
        stt.Transcriber()


def test_transcribe_joins_segments_with_turkish_settings(monkeypatch):
    whisper = FakeWhisper()
    fake_loader(monkeypatch, model=whisper)
    text = stt.Transcriber().transcribe(np.zeros(SAMPLE_RATE, dtype="float32"))
    assert text == "Hesap makinesini aç."
    kwargs = whisper.calls[0]
    assert kwargs["language"] == "tr" and kwargs["beam_size"] == 5
    assert kwargs["initial_prompt"] == stt.VOCAB_PROMPT and "Chrome" in stt.VOCAB_PROMPT


@pytest.mark.parametrize("audio", [None, np.zeros(0, dtype="float32")])
def test_transcribe_empty_audio_skips_model(monkeypatch, audio):
    whisper = FakeWhisper()
    fake_loader(monkeypatch, model=whisper)
    assert stt.Transcriber().transcribe(audio) == ""
    assert whisper.calls == []


def test_transcribe_error_becomes_voice_error(monkeypatch):
    fake_loader(monkeypatch, model=FakeWhisper(error=RuntimeError("CUDA out of memory")))
    with pytest.raises(VoiceError, match="yazıya çevrilemedi"):
        stt.Transcriber().transcribe(np.ones(100, dtype="float32"))


def test_transcriber_from_config(monkeypatch):
    loads = fake_loader(monkeypatch)
    stt.Transcriber.from_config({"stt_model": "base", "stt_device": "cpu"})
    assert loads == [("base", "cpu", "int8")]


def test_guard_blocks_real_microphone_and_model():
    # conftest'teki guard: testlerde gerçek mikrofon ve gerçek Whisper asla açılmaz.
    with pytest.raises(VoiceError, match="Mikrofon açılamadı"):
        Recorder().record()
    with pytest.raises(VoiceError, match="GÜVENLİK"):
        stt.Transcriber(device="cpu")


# ---------- TTS (sahte ses motorları, hoparlör yok) ----------

import io
import wave
from types import SimpleNamespace

from assistant.voice import tts


@pytest.mark.parametrize("text, expected", [
    ("RAM'inin %73'ü dolu", "RAM'inin yüzde 73'ü dolu"),
    ("Toplam 15.7 GB", "Toplam 15,7 GB"),
    ("Dosya: C:\\Users\\x\\a.pdf", "Dosya: C: Users x a.pdf"),
    ("**Tamam** `kod`", "Tamam kod"),
    ("  ", ""),
])
def test_clean_for_speech(text, expected):
    assert tts.clean_for_speech(text) == expected


class RecordingSpeaker(tts.Speaker):
    def __init__(self):
        self.synthesized = []

    def synthesize(self, text):
        self.synthesized.append(text)
        return np.zeros(10, dtype="float32"), 16000


def test_speak_cleans_text_and_plays(monkeypatch):
    played = []
    monkeypatch.setattr(tts, "_play", lambda audio, sr: played.append((len(audio), sr)))
    s = RecordingSpeaker()
    s.speak("Pil %41")
    assert s.synthesized == ["Pil yüzde 41"] and played == [(10, 16000)]


@pytest.mark.parametrize("text", ["", "   ", None])
def test_speak_skips_empty_text(monkeypatch, text):
    s = RecordingSpeaker()
    s.speak(text)                       # guard _play'i engelliyor: çağrılsaydı hata verirdi
    assert s.synthesized == []


def test_speak_playback_error_becomes_voice_error(monkeypatch):
    def broken(audio, sr):
        raise OSError("hoparlör yok")
    monkeypatch.setattr(tts, "_play", broken)
    with pytest.raises(VoiceError, match="Ses çalınamadı"):
        RecordingSpeaker().speak("Merhaba")


# Piper

class FakePiperVoice:
    def __init__(self):
        self.configs = []

    def synthesize(self, text, syn_config=None):
        self.configs.append(syn_config)
        for part in (np.ones(5, dtype="float32"), np.zeros(3, dtype="float32")):
            yield SimpleNamespace(audio_float_array=part, sample_rate=22050)


def test_piper_concatenates_chunks(monkeypatch, tmp_path):
    voice_file = tmp_path / "ses.onnx"
    voice_file.write_bytes(b"x")
    fake = FakePiperVoice()
    monkeypatch.setattr(tts, "_load_piper", lambda path: fake)
    audio, sr = tts.PiperSpeaker(voice_file, length_scale=0.85).synthesize("Merhaba")
    assert sr == 22050 and len(audio) == 8 and audio.dtype == np.float32
    assert fake.configs[0].length_scale == 0.85


def test_piper_missing_voice_file(tmp_path):
    with pytest.raises(VoiceError, match="bulunamadı"):
        tts.PiperSpeaker(tmp_path / "yok.onnx")


# Windows

def wav_bytes(samples, rate=22050, channels=1):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.asarray(samples, dtype="<i2").tobytes())
    return buf.getvalue()


def test_windows_speaker_decodes_wav(monkeypatch):
    calls = []

    def fake(text, language, rate):
        calls.append((text, language, rate))
        return wav_bytes([0, 16384, -32768])
    monkeypatch.setattr(tts, "_windows_synthesize_wav", fake)
    audio, sr = tts.WindowsSpeaker(rate=1.2).synthesize("Merhaba")
    assert sr == 22050
    assert audio.tolist() == pytest.approx([0.0, 0.5, -1.0])
    assert calls == [("Merhaba", "tr-TR", 1.2)]


def test_windows_speaker_stereo_to_mono(monkeypatch):
    monkeypatch.setattr(tts, "_windows_synthesize_wav", lambda *a: wav_bytes([16384, 0, 16384, 0], channels=2))
    audio, _ = tts.WindowsSpeaker().synthesize("x")
    assert audio.tolist() == pytest.approx([0.25, 0.25])


def test_windows_speaker_error(monkeypatch):
    def broken(*a):
        raise OSError("WinRT yok")
    monkeypatch.setattr(tts, "_windows_synthesize_wav", broken)
    with pytest.raises(VoiceError, match="Windows sesi seslendiremedi"):
        tts.WindowsSpeaker().synthesize("x")


# Seçim

def test_make_speaker_by_config(monkeypatch):
    monkeypatch.setattr(tts, "_load_piper", lambda path: FakePiperVoice())
    assert isinstance(tts.make_speaker({"tts_engine": "windows", "windows_rate": 1.1}), tts.WindowsSpeaker)
    piper = tts.make_speaker({"tts_engine": "piper", "piper_length_scale": 0.9})   # gerçek dosya: models/piper/...
    assert isinstance(piper, tts.PiperSpeaker) and piper.length_scale == 0.9
    with pytest.raises(VoiceError, match="Bilinmeyen ses motoru"):
        tts.make_speaker({"tts_engine": "bilinmeyen"})


def test_guard_blocks_real_speakers():
    with pytest.raises(VoiceError, match="GÜVENLİK"):
        tts.WindowsSpeaker().synthesize("x")
