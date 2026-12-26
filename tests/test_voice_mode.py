"""Sesli mod testleri. Mikrofon, Whisper ve hoparlör SAHTE; gerçek araçlar conftest'te engelli."""
import numpy as np
import pytest

from assistant import cli_ui
from assistant.core import Assistant, Reply
from assistant.errors import LLMError, VoiceError
from assistant.voice import voice_mode
from assistant.voice.voice_mode import VoiceSession, is_exit, is_yes, spoken_preview

AUDIO = np.ones(1600, dtype="float32")


class FakeRecorder:
    """Her record() çağrısında sıradaki sonucu döndürür: ses dizisi, None (sessizlik) ya da hata."""

    def __init__(self, *results):
        self.results = list(results)
        self.calls = 0

    def record(self, on_state=None, on_level=None):
        self.calls += 1
        if on_state:
            on_state("waiting")
        result = self.results.pop(0) if self.results else None
        if isinstance(result, BaseException):
            raise result
        return result


class FakeTranscriber:
    device = "cuda"

    def __init__(self, *texts):
        self.texts = list(texts)

    def transcribe(self, audio):
        return self.texts.pop(0)


class FakeSpeaker:
    name = "sahte"

    def __init__(self, error=None):
        self.spoken = []
        self.error = error

    def speak(self, text):
        self.spoken.append(text)
        if self.error:
            raise self.error


class FakeAssistant:
    def __init__(self, replies=None):
        self.handled = []
        self.replies = replies or {}
        self.approver = None

    def handle(self, text):
        self.handled.append(text)
        return self.replies.get(text, Reply("done", f"Tamam: {text}"))


def feed_keys(monkeypatch, keys):
    keys = iter(keys)

    def fake_input(prompt=""):
        key = next(keys)
        if isinstance(key, BaseException):
            raise key
        return key
    monkeypatch.setattr("builtins.input", fake_input)


def session(texts=(), recorder_results=None, speaker=None):
    recorder = FakeRecorder(*(recorder_results if recorder_results is not None else [AUDIO] * len(texts)))
    return VoiceSession(recorder, FakeTranscriber(*texts), speaker or FakeSpeaker())


# ---------- kurallar ----------

@pytest.mark.parametrize("text", ["Evet", "evet.", "Evet, onaylıyorum.", "Onaylıyorum", "EVET"])
def test_is_yes_accepts_clear_yes(text):
    assert is_yes(text)


@pytest.mark.parametrize("text", ["", "Hayır", "Evet, hayır", "Onaylamıyorum", "Bilmiyorum", "Tamam",
                                  "evet değil", "Vazgeçtim", "Hmm", "Evetle hayır arasında kaldım belki"])
def test_is_yes_rejects_everything_else(text):
    # Güvenlik: açık bir 'evet' değilse HAYIR. 'Tamam' bile onay sayılmaz (yanlış anlaşılmaya açık).
    assert not is_yes(text)


@pytest.mark.parametrize("text, expected", [("Çık", True), ("çık.", True), ("Sesli moddan çık", True),
                                            ("Chrome'u kapat", False), ("Çıkış klasörünü aç", False), ("", False)])
def test_is_exit(text, expected):
    assert is_exit(text) is expected


def test_spoken_preview_shortens_file_lists_and_paths():
    files = ", ".join(f"dosya_{i}.pdf" for i in range(40))
    reason = f"Riskli araç.\nC:\\Users\\mehme\\Downloads klasöründeki 40 dosya Geri Dönüşüm Kutusu'na gönderilecek: {files}"
    spoken = spoken_preview(reason)
    assert spoken == "Downloads klasöründeki 40 dosya Geri Dönüşüm Kutusu'na gönderilecek"


def test_spoken_preview_short_text_kept():
    assert spoken_preview("Riskli.\nBilgisayar 60 saniye sonra kapatılacak.") == "Bilgisayar 60 saniye sonra kapatılacak."


# ---------- ana döngü ----------

def test_run_listens_handles_and_speaks(monkeypatch, capsys):
    s = session(["Not defterini aç", "Çık"])
    a = FakeAssistant()
    feed_keys(monkeypatch, ["", ""])                 # iki kez Enter
    s.run(a)
    assert a.handled == ["Not defterini aç"]         # 'Çık' asistana gitmedi
    assert s.speaker.spoken == ["Tamam: Not defterini aç"]
    out = capsys.readouterr().out
    assert "(sesli)" in out and "Not defterini aç" in out


def test_run_q_and_ctrl_c_exit(monkeypatch):
    s = session()
    feed_keys(monkeypatch, ["q"])
    s.run(FakeAssistant())
    feed_keys(monkeypatch, [KeyboardInterrupt()])
    s.run(FakeAssistant())                           # hata vermeden çıkar


def test_run_typed_text_skips_microphone(monkeypatch):
    s = session(recorder_results=[])
    a = FakeAssistant()
    feed_keys(monkeypatch, ["RAM durumu", "q"])
    s.run(a)
    assert a.handled == ["RAM durumu"] and s.recorder.calls == 0


def test_run_silence_is_not_sent(monkeypatch, capsys):
    s = session(recorder_results=[None])
    a = FakeAssistant()
    feed_keys(monkeypatch, ["", "q"])
    s.run(a)
    assert a.handled == []
    assert "Bir şey duyamadım" in capsys.readouterr().out


def test_run_microphone_error_keeps_going(monkeypatch, capsys):
    s = VoiceSession(FakeRecorder(VoiceError("Mikrofon açılamadı: yok"), AUDIO), FakeTranscriber("Saat kaç"),
                     FakeSpeaker())
    a = FakeAssistant()
    feed_keys(monkeypatch, ["", "", "q"])
    s.run(a)
    assert "Mikrofon açılamadı" in capsys.readouterr().out
    assert a.handled == ["Saat kaç"]                 # hatadan sonra devam etti


def test_run_speaker_error_does_not_stop(monkeypatch, capsys):
    s = session(["Pil durumu"], speaker=FakeSpeaker(error=VoiceError("Ses çalınamadı: hoparlör yok")))
    a = FakeAssistant()
    feed_keys(monkeypatch, ["", "q"])
    s.run(a)
    assert a.handled == ["Pil durumu"]
    assert "Sesli okunamadı" in capsys.readouterr().out


# ---------- sesli onay ----------

REASON = "Riskli.\nBilgisayar 60 saniye sonra kapatılacak."


@pytest.mark.parametrize("heard, expected", [("Evet", True), ("Hayır", False), ("evet, hayır", False)])
def test_approve_by_voice(capsys, heard, expected):
    s = session([heard])
    assert s.approve("shutdown", {"action": "shutdown", "delay_seconds": 60}, REASON) is expected
    assert s.speaker.spoken[0].startswith("Onay gerekiyor. Bilgisayar 60 saniye sonra kapatılacak.")
    assert s.speaker.spoken[-1] == ("Tamam, yapıyorum." if expected else "Tamam, iptal ettim.")
    out = capsys.readouterr().out
    assert "Onay gerekiyor" in out and ("Onaylandı" if expected else "Onaylanmadı") in out


def test_approve_silence_is_no():
    s = session(recorder_results=[None])
    assert s.approve("shutdown", {}, REASON) is False


def test_approve_microphone_error_is_no(capsys):
    s = VoiceSession(FakeRecorder(VoiceError("Mikrofon açılamadı")), FakeTranscriber(), FakeSpeaker())
    assert s.approve("shutdown", {}, REASON) is False
    assert "Cevap dinlenemedi" in capsys.readouterr().out


def test_approve_uses_short_approval_recorder():
    main_rec, short_rec = FakeRecorder(), FakeRecorder(AUDIO)
    s = VoiceSession(main_rec, FakeTranscriber("evet"), FakeSpeaker(), approval_recorder=short_rec)
    assert s.approve("shutdown", {}, REASON) is True
    assert short_rec.calls == 1 and main_rec.calls == 0


def test_approve_pauses_and_restarts_thinking_spinner():
    s = session(["hayır"])
    cli_ui.start_thinking()
    try:
        s.approve("shutdown", {}, REASON)
        assert cli_ui.current_status is not None     # çok adımlı görev için yeniden başladı
    finally:
        cli_ui.stop_thinking()


# ---------- uçtan uca: gerçek Assistant + gerçek yürütücü (araçlar sahte) ----------

class FakeClient:
    def __init__(self, *answers):
        self.answers = list(answers)

    def chat(self, messages, schema=None):
        return self.answers.pop(0)


SHUTDOWN = [{"action": "shutdown", "message": "", "more": False}, {"action": "shutdown", "delay_seconds": 600}]


def test_voice_no_means_shutdown_never_runs(monkeypatch, fake_run):
    s = session(["Bilgisayarı 10 dakika sonra kapat", "Hayır", "Çık"])
    a = Assistant(FakeClient(*SHUTDOWN), s.approve)
    feed_keys(monkeypatch, ["", ""])
    s.run(a)
    assert fake_run.calls == []                      # kapatma komutu ÇALIŞMADI
    assert any("İptal edildi" in t for t in s.speaker.spoken)


def test_voice_yes_runs_shutdown(monkeypatch, fake_run):
    s = session(["Bilgisayarı 10 dakika sonra kapat", "Evet", "Çık"])
    a = Assistant(FakeClient(*SHUTDOWN, "Bilgisayar 10 dakika sonra kapanacak."), s.approve)
    feed_keys(monkeypatch, ["", ""])
    s.run(a)
    assert fake_run.commands == [["shutdown", "/s", "/t", "600"]]
    assert s.speaker.spoken[-1] == "Bilgisayar 10 dakika sonra kapanacak."


# ---------- run_voice ----------

def test_run_voice_from_cli_swaps_and_restores_approver(monkeypatch, capsys):
    fake_session = session(recorder_results=[])
    monkeypatch.setattr(voice_mode, "build_session", lambda cfg: fake_session)
    feed_keys(monkeypatch, ["q"])
    a = FakeAssistant()
    original = object()
    a.approver = original
    seen = []
    monkeypatch.setattr(VoiceSession, "run", lambda self, assistant: seen.append(assistant.approver))
    voice_mode.run_voice(a)
    assert seen == [fake_session.approve]            # sesli modda sesli onay
    assert a.approver is original                    # çıkınca klavyeden onaya dönüldü
    assert "Yazılı moda dönüldü" in capsys.readouterr().out


def test_run_voice_reports_voice_error(monkeypatch, capsys):
    def broken(cfg):
        raise VoiceError("Whisper modeli yüklenemedi: yok")
    monkeypatch.setattr(voice_mode, "build_session", broken)
    voice_mode.run_voice(FakeAssistant())
    assert "Sesli mod başlatılamadı: Whisper modeli yüklenemedi" in capsys.readouterr().out


def test_wait_for_turn_discards_buffered_keys(monkeypatch):
    # Dinlerken basılan Enter arabellekte kalırsa sonraki tur kendiliğinden başlamamalı.
    import msvcrt
    buffered = ["\r", "a"]
    monkeypatch.setattr(msvcrt, "kbhit", lambda: bool(buffered))
    monkeypatch.setattr(msvcrt, "getwch", lambda: buffered.pop(0))
    feed_keys(monkeypatch, ["q"])
    assert cli_ui.wait_for_turn() == "q"
    assert buffered == []                            # eski tuşlar atıldı, yeni giriş beklendi


@pytest.mark.parametrize("engine", ["windows", "piper", None])
def test_run_voice_tts_choice_overrides_config(monkeypatch, engine):
    seen = []

    def fake_build(cfg):
        seen.append(cfg.get("tts_engine"))
        return session(recorder_results=[])
    monkeypatch.setattr(voice_mode, "build_session", fake_build)
    monkeypatch.setattr(VoiceSession, "run", lambda self, assistant: None)
    voice_mode.run_voice(FakeAssistant(), tts_engine=engine)
    from assistant.llm import load_config
    assert seen == [engine or load_config()["voice"]["tts_engine"]]


def test_run_voice_unknown_tts_engine(monkeypatch, capsys):
    monkeypatch.setattr(voice_mode, "build_session", lambda cfg: pytest.fail("kurulmamalıydı"))
    voice_mode.run_voice(FakeAssistant(), tts_engine="robot")
    assert "Bilinmeyen ses: 'robot' (seçenekler: piper, windows)" in capsys.readouterr().out
