"""Arayüz (PySide6) testleri. Pencere ekranda GÖSTERİLMEZ (offscreen); asistan sahtedir, model çağrılmaz."""
import os
import threading
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")   # PySide6 yüklenmeden önce

import pytest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from assistant.core import Reply
from assistant.errors import LLMError
from assistant.gui.widgets import ApprovalCard, assistant_bubble, breakable
from assistant.gui.window import MainWindow
from assistant.gui.worker import AssistantWorker


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def pump(app, condition, timeout=5.0):
    """Koşul sağlanana kadar Qt olaylarını işler (sinyaller thread'ler arası böyle ulaşır)."""
    end = time.time() + timeout
    while not condition():
        if time.time() > end:
            raise AssertionError("Zaman aşımı: koşul sağlanmadı")
        app.processEvents()
        time.sleep(0.005)


class FakeAssistant:
    """Sahte asistan: istekleri kaydeder; 'kapat' geçen istekte onay ister."""
    warm_error = None

    def __init__(self, approver):
        self.approver = approver
        self.handled = []
        self.approvals = []
        self.resets = 0

    def warm_up(self):
        if FakeAssistant.warm_error:
            raise FakeAssistant.warm_error

    def reset(self):
        self.resets += 1

    def handle(self, text):
        self.handled.append(text)
        if "kapat" in text:
            ok = self.approver("shutdown", {"action": "shutdown", "delay_seconds": 60},
                               "Riskli araç.\nBilgisayar 60 saniye sonra kapatılacak.")
            self.approvals.append(ok)
            return Reply("done" if ok else "error", "Kapanacak." if ok else "İptal edildi.")
        if "patla" in text:
            raise RuntimeError("beklenmeyen")
        return Reply("done", f"Yaptım: {text}", "open_app", {"name": "notepad"})


@pytest.fixture
def window(app):
    FakeAssistant.warm_error = None
    w = MainWindow(FakeAssistant, model_name="test-model")
    pump(app, lambda: w.ready_ok or w.retry_button.isVisibleTo(w))
    yield w
    w.close()


def texts(w):
    return [label.text() for label in w.findChildren(QLabel) if label.objectName() in ("bubbleText", "info")]


def visible_texts(w):
    return [label.text() for label in w.findChildren(QLabel)
            if label.objectName() in ("bubbleText", "info") and label.isVisibleTo(w)]


# ---------- pencere akışı ----------

def test_ready_enables_input(window):
    assert window.ready_ok and window.input.isEnabled()
    assert "Hazır" in window.status_label.text() and "test-model" in window.status_label.text()


def test_send_shows_user_and_assistant_bubbles(app, window):
    window.send("Not defterini aç")
    assert not window.input.isEnabled()                  # cevap beklenirken kilitli
    pump(app, lambda: not window.busy)
    assert window.worker.assistant.handled == ["Not defterini aç"]
    assert "Not defterini aç" in texts(window) and "Yaptım: Not defterini aç" in texts(window)
    assert window.input.isEnabled()


def test_empty_and_busy_sends_are_ignored(app, window):
    window.send("   ")
    window.busy = True
    window.send("ikinci")
    window.busy = False
    assert window.worker.assistant.handled == []


def test_suggestion_button_sends(app, window):
    button = next(b for b in window.findChildren(QPushButton) if b.objectName() == "suggestion")
    button.click()
    pump(app, lambda: not window.busy and window.worker.assistant.handled)
    assert window.worker.assistant.handled == [button.text()]
    assert not window.empty_state.isVisibleTo(window)


def test_slash_commands_do_not_reach_assistant(app, window):
    window.send("/yardim")
    window.send("/bilinmeyen")
    assert window.worker.assistant.handled == []
    joined = "\n".join(texts(window))
    assert "/yeni" in joined and "Bilinmeyen komut: /bilinmeyen" in joined


def test_new_chat_clears_and_resets(app, window):
    window.send("Not defterini aç")
    pump(app, lambda: not window.busy)
    window.send("/yeni")
    assert window.worker.assistant.resets == 1
    assert visible_texts(window) == []
    assert window.empty_state.isVisibleTo(window)


@pytest.mark.parametrize("approve", [True, False])
def test_approval_card_answers_assistant(app, window, approve):
    window.send("Bilgisayarı kapat")
    pump(app, lambda: window.findChildren(ApprovalCard))
    card = window.findChildren(ApprovalCard)[0]
    assert "Bilgisayar 60 saniye sonra kapatılacak." in [l.text() for l in card.findChildren(QLabel)]
    (card.approve_button if approve else card.reject_button).click()
    pump(app, lambda: not window.busy)
    assert window.worker.assistant.approvals == [approve]
    assert not card.approve_button.isEnabled()          # kart bir kez cevaplanır


def test_unexpected_error_becomes_message(app, window):
    window.send("patla")
    pump(app, lambda: not window.busy)
    assert any(t.startswith("Beklenmeyen hata: RuntimeError") for t in texts(window))
    assert window.input.isEnabled()                      # arayüz kilitli kalmadı


def test_warm_up_failure_offers_retry(app):
    FakeAssistant.warm_error = LLMError("Ollama'ya bağlanılamadı")
    w = MainWindow(FakeAssistant)
    try:
        pump(app, lambda: w.retry_button.isVisibleTo(w))
        assert not w.input.isEnabled()
        assert any("Ollama'ya bağlanılamadı" in t for t in texts(w))
        FakeAssistant.warm_error = None
        w.retry_button.click()
        pump(app, lambda: w.ready_ok)
        assert w.input.isEnabled() and not w.retry_button.isVisibleTo(w)
    finally:
        FakeAssistant.warm_error = None
        w.close()


# ---------- parçalar ----------

def test_bubble_shows_text_as_plain_text(app):
    row = assistant_bubble(Reply("error", "Yapılamadı: <b>rapor</b>.pdf"))
    label = next(l for l in row.findChildren(QLabel) if l.objectName() == "bubbleText")
    assert label.text().replace("\u200b", "") == "Yapılamadı: <b>rapor</b>.pdf"
    assert label.textFormat().name == "PlainText"         # HTML olarak yorumlanmaz


def test_bubble_lists_steps(app):
    reply = Reply("done", "İkisini açtım.", "open_app", {"name": "notepad"},
                  steps=[{"tool": "open_app", "args": {"name": "calculator"}},
                         {"tool": "open_app", "args": {"name": "notepad"}}])
    row = assistant_bubble(reply, 1.5)        # referans tutulmalı; yoksa Qt nesnesi hemen silinir
    steps = next(l for l in row.findChildren(QLabel) if l.objectName() == "steps")
    assert steps.text() == '1. open_app {"name": "calculator"}\n2. open_app {"name": "notepad"}'


# ---------- onay köprüsü (worker) ----------

def test_worker_approver_waits_for_answer(app):
    worker = AssistantWorker(FakeAssistant)
    requests, results = [], []
    worker.approval_requested.connect(lambda *a: requests.append(a))
    t = threading.Thread(target=lambda: results.append(worker.approver("shutdown", {}, "neden")))
    t.start()
    pump(app, lambda: requests)                          # thread onay bekliyor
    assert results == []
    worker.answer_approval(True)
    t.join(2)
    assert results == [True]


def test_worker_close_releases_pending_approval(app):
    worker = AssistantWorker(FakeAssistant)
    results = []
    worker.approval_requested.connect(lambda *a: None)
    t = threading.Thread(target=lambda: results.append(worker.approver("shutdown", {}, "neden")))
    t.start()
    time.sleep(0.05)
    worker.close()                                       # pencere kapandı
    t.join(2)
    assert results == [False]                            # kapanırken onay 'hayır' sayılır
    assert worker.approver("shutdown", {}, "x") is False # kapandıktan sonra hiç sormaz


def test_breakable_adds_invisible_break_points_only():
    text = "C:\\Users\\Rapor_2026-final.pdf"
    out = breakable(text)
    assert out.replace("\u200b", "") == text            # görünen metin değişmez
    assert out.count("\u200b") == 4                     # \ \ _ - sonrasında bölünebilir


# ---------- 🎤 sesli kullanım (sahte mikrofon / Whisper / hoparlör) ----------

import numpy as np


class FakeRecorder:
    def __init__(self, result="ses", block=False):
        self.result, self.block = result, block
        self.cancelled = threading.Event()

    def record(self, on_state=None, on_level=None):
        if on_state:
            on_state("waiting")
        if self.block:                         # kullanıcı konuşmuyor: iptal edilene kadar bekle
            self.cancelled.wait(5)
            return None
        return None if self.result is None else np.ones(10, dtype="float32")

    def cancel(self):
        self.cancelled.set()


class FakeTranscriber:
    def __init__(self, text):
        self.text = text

    def transcribe(self, audio):
        return self.text


class FakeSpeaker:
    def __init__(self):
        self.spoken, self.stops = [], 0

    def speak(self, text):
        self.spoken.append(text)

    def stop(self):
        self.stops += 1


def voice_window(app, text="Not defterini aç", recorder=None, factory_error=None):
    parts = (recorder or FakeRecorder(), FakeTranscriber(text), FakeSpeaker())

    def factory():
        if factory_error:
            raise factory_error
        return parts
    w = MainWindow(FakeAssistant, voice_factory=factory)
    pump(app, lambda: w.ready_ok)
    return w, parts


def test_mic_hidden_without_voice_support(window):
    assert not window.mic_button.isVisibleTo(window)


def test_mic_sends_heard_text_and_speaks_reply(app):
    w, (_, _, speaker) = voice_window(app)
    try:
        assert w.mic_button.isVisibleTo(w)
        w.mic_button.click()
        pump(app, lambda: speaker.spoken)
        assert w.worker.assistant.handled == ["Not defterini aç"]
        assert "Not defterini aç" in texts(w)                # duyulan cümle kullanıcı baloncuğunda
        assert speaker.spoken == ["Yaptım: Not defterini aç"]
        assert not w.listening and w.input.isEnabled()
    finally:
        w.close()


def test_typed_message_is_not_spoken(app):
    w, (_, _, speaker) = voice_window(app)
    try:
        w.send("Hesap makinesini aç")
        pump(app, lambda: not w.busy)
        for _ in range(20):
            app.processEvents()
        assert speaker.spoken == []                          # yazılı isteğe sesli cevap yok
    finally:
        w.close()


def test_mic_nothing_heard(app):
    w, _ = voice_window(app, recorder=FakeRecorder(result=None))
    try:
        w.mic_button.click()
        pump(app, lambda: not w.listening)
        assert w.worker.assistant.handled == []
        assert any("Bir şey duyamadım" in t for t in texts(w))
    finally:
        w.close()


def test_mic_click_again_cancels(app):
    recorder = FakeRecorder(block=True)
    w, _ = voice_window(app, recorder=recorder)
    try:
        w.mic_button.click()
        pump(app, lambda: "konuşabilirsin" in w.typing.text())   # kayıt gerçekten başladı
        assert w.listening and w.mic_button.isEnabled() and not w.input.isEnabled()
        w.mic_button.click()                                 # iptal
        pump(app, lambda: not w.listening)
        assert recorder.cancelled.is_set()
        assert w.worker.assistant.handled == [] and w.input.isEnabled()
        assert any("Dinleme iptal edildi" in t for t in texts(w))
    finally:
        w.close()


def test_mic_cancel_while_voice_model_loading(app):
    """Whisper yüklenirken iptal: kayıt hiç başlamamalı."""
    gate = threading.Event()
    recorder = FakeRecorder()
    recorder.record = lambda **_: (_ for _ in ()).throw(AssertionError("kayıt başlamamalıydı"))

    def slow_factory():
        gate.wait(5)
        return recorder, FakeTranscriber("x"), FakeSpeaker()
    w = MainWindow(FakeAssistant, voice_factory=slow_factory)
    try:
        pump(app, lambda: w.ready_ok)
        w.mic_button.click()
        pump(app, lambda: "yükleniyor" in w.typing.text())
        w.mic_button.click()                                 # iptal (model hâlâ yükleniyor)
        gate.set()
        pump(app, lambda: not w.listening)
        assert any("Dinleme iptal edildi" in t for t in texts(w))
        assert not any("Ses hatası" in t for t in texts(w))
    finally:
        gate.set()
        w.close()


def test_mic_voice_error_shown(app):
    w, _ = voice_window(app, factory_error=RuntimeError("Whisper modeli yüklenemedi: yok"))
    try:
        w.mic_button.click()
        pump(app, lambda: not w.listening)
        assert any("Ses hatası: Whisper modeli yüklenemedi" in t for t in texts(w))
        assert w.input.isEnabled()
    finally:
        w.close()


# ---------- yeni arayüz: çekirdek, göstergeler, hızlı pencere, kısayol, tepsi ----------

from assistant.gui.hotkey import HotkeyError, display_hotkey, parse_hotkey
from assistant.gui.monitor import SystemMonitor, VitalsPanel
from assistant.gui.orb import OrbWidget


def test_core_follows_ready_and_thinking(app, window):
    assert window.orb.state == "idle" and window.core_label.text() == "Hazır"
    window.send("Not defterini aç")
    assert window.orb.state == "thinking"
    pump(app, lambda: not window.busy)
    assert window.orb.state == "idle"


def test_core_shows_error_when_model_fails(app):
    FakeAssistant.warm_error = LLMError("yok")
    w = MainWindow(FakeAssistant)
    try:
        pump(app, lambda: w.retry_button.isVisibleTo(w))
        assert w.orb.state == "error" and w.core_label.text() == "Bir sorun var"
    finally:
        FakeAssistant.warm_error = None
        w.close()


def test_core_waits_for_approval(app, window):
    window.send("Bilgisayarı kapat")
    pump(app, lambda: window.findChildren(ApprovalCard))
    assert window.orb.state == "approval"
    window.findChildren(ApprovalCard)[0].reject_button.click()
    pump(app, lambda: not window.busy)
    assert window.orb.state == "idle"


def test_orb_state_and_level(app):
    orb = OrbWidget(120)
    orb.set_state("listening")
    orb.set_level(0.05)
    assert orb.state == "listening" and 0 < orb.level <= 1
    orb.set_level(5)                         # çok yüksek seviye 1'de kesilir
    assert orb.level == 1.0
    orb.set_state("thinking")                # dinleme bitince seviye sıfırlanır
    assert orb.level == 0.0
    orb.set_state("bilinmeyen")              # geçersiz durum yok sayılır
    assert orb.state == "thinking"
    orb._tick()                              # bir kare ilerletmek hata vermemeli
    orb.resize(120, 120)
    orb.grab()                               # çizim hata vermemeli
    assert not orb._timer.isActive()         # görünmeyen çekirdek çizim zamanlayıcısı çalıştırmaz


def test_orb_click_listens(app):
    w, (_, _, speaker) = voice_window(app)
    try:
        w.orb.clicked.emit()
        pump(app, lambda: speaker.spoken)
        assert w.worker.assistant.handled == ["Not defterini aç"]
    finally:
        w.close()


def test_orb_click_without_voice_does_nothing(window):
    window.orb.clicked.emit()
    assert not window.listening and not window.busy


class LevelRecorder(FakeRecorder):
    def record(self, on_state=None, on_level=None):
        on_state("speaking")
        for _ in range(3):
            on_level(0.1)
        return np.ones(10, dtype="float32")


def test_mic_level_and_hearing_state_reach_core(app):
    w, _ = voice_window(app, recorder=LevelRecorder())
    states = []
    w.orb.set_state = lambda s, _orig=w.orb.set_state: (states.append(s), _orig(s))
    levels = []
    w.worker.level.connect(levels.append)
    try:
        w.toggle_listen()
        pump(app, lambda: not w.busy and w.worker.assistant.handled)
        assert "hearing" in states
        assert levels and levels[0] == 0.1        # seyreltme ilk değeri hemen geçirir
    finally:
        w.close()


def test_speaking_signal_switches_core(app):
    w, (_, _, speaker) = voice_window(app)
    seen = []
    w.worker.speaking.connect(seen.append)
    try:
        w.mic_button.click()
        pump(app, lambda: seen == [True, False])
        pump(app, lambda: w.orb.state == "idle")
    finally:
        w.close()


class FakeReaders:
    def __init__(self, gpu=(40.0, "1 / 8 GB bellek"), battery=None):
        self._gpu, self._battery = gpu, battery
        self.closed = False

    def cpu(self):
        return 12.0

    def ram(self):
        return 55.0, "8 / 16 GB"

    def gpu(self):
        return self._gpu

    def battery(self):
        return self._battery

    def close(self):
        self.closed = True


def test_monitor_samples_and_panel_hides_missing_rows(app):
    monitor = SystemMonitor(FakeReaders(gpu=None, battery=(80.0, "şarj oluyor")), interval_ms=50)
    panel = VitalsPanel()
    monitor.updated.connect(panel.apply)
    data = monitor.sample()
    assert data["cpu"][0] == 12.0 and data["ram"] == (55.0, "8 / 16 GB") and data["gpu"] is None
    name, value, spark, detail, row, _ = panel.rows["ram"]
    assert value.text() == "%55" and detail.text() == "8 / 16 GB" and not row.isHidden()
    assert panel.rows["gpu"][4].isHidden()             # ekran kartı yoksa satır gizli
    assert panel.rows["battery"][1].text() == "%80"
    monitor.start()
    assert monitor.running
    monitor.close()
    assert not monitor.running and monitor.readers.closed


def test_monitor_runs_only_while_window_visible(app, window):
    assert not window.monitor.running                  # testlerde pencere hiç gösterilmez


@pytest.mark.parametrize("text,expected", [
    ("ctrl+alt+space", (0x2 | 0x1, 0x20)),
    ("Win + Shift + J", (0x8 | 0x4, ord("J"))),
    ("ctrl+f9", (0x2, 0x78)),
    ("alt+5", (0x1, ord("5"))),
])
def test_parse_hotkey(text, expected):
    assert parse_hotkey(text) == expected


@pytest.mark.parametrize("text", ["", "space", "ctrl+", "hyper+a", "ctrl+ş", "ctrl+alt+uzay"])
def test_parse_hotkey_rejects_bad_input(text):
    with pytest.raises(HotkeyError):
        parse_hotkey(text)


def test_display_hotkey():
    assert display_hotkey("ctrl+alt+space") == "Ctrl + Alt + Boşluk"


def test_overlay_send_shows_reply(app, window):
    window.show_overlay()
    try:
        window.overlay.input.setText("Saat kaç")
        window.overlay.input.returnPressed.emit()
        pump(app, lambda: not window.busy)
        assert window.worker.assistant.handled == ["Saat kaç"]
        assert window.overlay.detail_label.text() == "Yaptım: Saat kaç"
        assert "Yaptım: Saat kaç" in texts(window)      # sohbet geçmişine de yazılır
        assert window.overlay._hide_timer.isActive()    # bir süre sonra kendiliğinden kapanır
    finally:
        window.overlay.hide()


@pytest.mark.parametrize("approve", [True, False])
def test_overlay_approval_answers_and_syncs_card(app, window, approve):
    window.show_overlay()
    try:
        window.overlay.input.setText("Bilgisayarı kapat")
        window.overlay.input.returnPressed.emit()
        pump(app, lambda: window.overlay.approval_row.isVisibleTo(window.overlay))
        assert "60 saniye" in window.overlay.detail_label.text()
        button = window.overlay.approve_button if approve else window.overlay.reject_button
        button.click()
        pump(app, lambda: not window.busy)
        assert window.worker.assistant.approvals == [approve]
        card = window.findChildren(ApprovalCard)[0]
        assert not card.approve_button.isEnabled()      # sohbetteki kart da cevaplanmış görünür
        assert not window.overlay.approval_row.isVisibleTo(window.overlay)
    finally:
        window.overlay.hide()


def test_hotkey_opens_overlay_and_listens_then_closes(app):
    w, (_, _, speaker) = voice_window(app)
    try:
        w.listen_from_anywhere()
        assert w.overlay.isVisible()
        pump(app, lambda: speaker.spoken)
        assert w.overlay.detail_label.text() == "Yaptım: Not defterini aç"
        w.listen_from_anywhere()                        # ikinci basış kapatır
        assert not w.overlay.isVisible()
    finally:
        w.close()


def test_hotkey_while_listening_cancels(app):
    recorder = FakeRecorder(block=True)
    w, _ = voice_window(app, recorder=recorder)
    try:
        w.listen_from_anywhere()
        pump(app, lambda: "konuşabilirsin" in w.typing.text())
        w.listen_from_anywhere()
        pump(app, lambda: not w.listening)
        assert recorder.cancelled.is_set()
        assert w.overlay.detail_label.text() == "Dinleme iptal edildi."
    finally:
        w.overlay.hide()
        w.close()


def test_tray_close_hides_instead_of_quitting(app):
    w = MainWindow(FakeAssistant, tray=True)
    try:
        pump(app, lambda: w.ready_ok)
        w.show()
        w.close()                                      # kapatma düğmesi: tepsiye gizlenir
        assert not w.isVisible() and w.thread.isRunning()
    finally:
        w._quitting = True
        w.close()
    assert not w.thread.isRunning()
