from PySide6.QtCore import QEvent, Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

from assistant.gui import theme
from assistant.gui.widgets import (ApprovalCard, GradientLogo, StatusDot, TypingIndicator, app_icon,
                                   assistant_bubble, info_line, plain_label, user_bubble)
from assistant.gui.worker import AssistantWorker

SUGGESTIONS = [
    "RAM kullanımım ne durumda?",
    "İndirilenlerdeki PDF'leri listele",
    "Hesap makinesini ve not defterini aç",
    "Pil durumu nasıl?",
]
CONTENT_MAX_WIDTH = 780
GUI_COMMANDS = {"/yeni": "Yeni sohbet başlatır", "/yardim": "Komutları listeler", "/cik": "Pencereyi kapatır"}
# 🎤 dinlerken göstergede yazan metin (recorder'ın durumlarına göre)
LISTEN_TEXTS = {
    "loading": "Ses modeli yükleniyor",
    "calibrating": "Dinliyorum",
    "waiting": "Dinliyorum, konuşabilirsin",
    "speaking": "Seni duyuyorum",
    "done": "Yazıya çevriliyor",
}


class MainWindow(QMainWindow):
    request_warm_up = Signal()
    request_handle = Signal(str)
    request_listen = Signal()
    request_speak = Signal(str)

    def __init__(self, assistant_factory, model_name="", voice_factory=None):
        super().__init__()
        self.model_name = model_name
        self.busy = True 
        self.ready_ok = False
        self.listening = False
        self.voice_request = False      # son istek 🎤 ile mi geldi? (geldiyse cevap sesli okunur)
        self.voice_enabled = voice_factory is not None
        self.setWindowTitle("TOMALP")
        self.setWindowIcon(app_icon())
        self.resize(820, 860)
        self.setMinimumSize(560, 620)
        self.setStyleSheet(theme.STYLESHEET)

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_header())
        root.addWidget(self._build_chat(), 1)
        root.addWidget(self._build_composer())

        self.thread = QThread(self)
        self.worker = AssistantWorker(assistant_factory, voice_factory)
        self.worker.moveToThread(self.thread)
        self.request_warm_up.connect(self.worker.warm_up)
        self.request_handle.connect(self.worker.handle)
        self.request_listen.connect(self.worker.listen)
        self.request_speak.connect(self.worker.speak)
        self.worker.listen_state.connect(self._on_listen_state)
        self.worker.heard.connect(self._on_heard)
        self.worker.voice_failed.connect(self._on_voice_failed)
        self.worker.ready.connect(self._on_ready)
        self.worker.warm_failed.connect(self._on_warm_failed)
        self.worker.replied.connect(self._on_reply)
        self.worker.approval_requested.connect(self._on_approval)
        self.thread.start()
        self._start_warm_up()

    def _build_header(self):
        header = QFrame()
        header.setObjectName("header")
        layout = QHBoxLayout(header)
        layout.setContentsMargins(22, 14, 18, 14)
        layout.setSpacing(12)
        layout.addWidget(GradientLogo(22))
        self.status_dot = StatusDot()
        layout.addWidget(self.status_dot, 0, Qt.AlignVCenter)
        self.status_label = QLabel("Model yükleniyor…")
        self.status_label.setObjectName("status")
        layout.addWidget(self.status_label)
        layout.addStretch(1)
        self.retry_button = QPushButton("Tekrar dene")
        self.retry_button.setObjectName("ghostButton")
        self.retry_button.setCursor(Qt.PointingHandCursor)
        self.retry_button.clicked.connect(self._start_warm_up)
        self.retry_button.hide()
        layout.addWidget(self.retry_button)
        self.new_chat_button = QPushButton("＋  Yeni sohbet")
        self.new_chat_button.setObjectName("ghostButton")
        self.new_chat_button.setCursor(Qt.PointingHandCursor)
        self.new_chat_button.clicked.connect(self.new_chat)
        layout.addWidget(self.new_chat_button)
        return header

    def _build_chat(self):
        self.scroll = QScrollArea()
        self.scroll.setObjectName("chatArea")
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.verticalScrollBar().rangeChanged.connect(
            lambda _min, maximum: self.scroll.verticalScrollBar().setValue(maximum))

        holder = QWidget()
        outer = QHBoxLayout(holder)
        outer.setContentsMargins(20, 18, 20, 18)
        column_widget = QWidget()
        column_widget.setMaximumWidth(CONTENT_MAX_WIDTH)
        self.messages = QVBoxLayout(column_widget)
        self.messages.setContentsMargins(0, 0, 0, 0)
        self.messages.setSpacing(12)

        self.empty_state = self._build_empty_state()
        self.messages.addWidget(self.empty_state)
        self.typing = TypingIndicator()
        self.typing.hide()
        self.messages.addWidget(self.typing)
        self.messages.addStretch(1)
        outer.addStretch(1)
        outer.addWidget(column_widget, 100)
        outer.addStretch(1)
        self.scroll.setWidget(holder)
        return self.scroll

    def _build_empty_state(self):
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 70, 0, 0)
        layout.setSpacing(14)
        logo = GradientLogo(64)
        layout.addWidget(logo, 0, Qt.AlignHCenter)
        subtitle = QLabel("Bilgisayarında senin için ne yapayım?")
        subtitle.setObjectName("subtitle")
        layout.addWidget(subtitle, 0, Qt.AlignHCenter)
        layout.addSpacing(18)
        grid = QVBoxLayout()
        grid.setSpacing(10)
        for i in range(0, len(SUGGESTIONS), 2):
            row = QHBoxLayout()
            row.setSpacing(10)
            for text in SUGGESTIONS[i:i + 2]:
                button = QPushButton(text)
                button.setObjectName("suggestion")
                button.setCursor(Qt.PointingHandCursor)
                button.clicked.connect(lambda _=False, t=text: self.send(t))
                row.addWidget(button)
            grid.addLayout(row)
        layout.addLayout(grid)
        return box

    def _build_composer(self):
        wrapper = QWidget()
        outer = QVBoxLayout(wrapper)
        outer.setContentsMargins(20, 8, 20, 14)
        outer.setSpacing(6)
        row = QHBoxLayout()
        row.addStretch(1)
        self.composer = QFrame()
        self.composer.setObjectName("composer")
        self.composer.setMaximumWidth(CONTENT_MAX_WIDTH)
        inner = QHBoxLayout(self.composer)
        inner.setContentsMargins(12, 4, 6, 4)
        self.input = QLineEdit()
        self.input.setObjectName("input")
        self.input.setPlaceholderText("Bir şey iste… (örneğin: Masaüstünde Rapor diye klasör aç)")
        self.input.returnPressed.connect(lambda: self.send(self.input.text()))
        self.input.installEventFilter(self)
        inner.addWidget(self.input, 1)
        self.mic_button = QPushButton("🎤")
        self.mic_button.setObjectName("micButton")
        self.mic_button.setCursor(Qt.PointingHandCursor)
        self.mic_button.setToolTip("Sesle söyle: tıkla ve konuş, susunca gönderilir (dinlerken tekrar tıklarsan iptal)")
        self.mic_button.clicked.connect(self.toggle_listen)
        self.mic_button.setVisible(self.voice_enabled)
        inner.addWidget(self.mic_button)
        self.send_button = QPushButton("↑")
        self.send_button.setObjectName("sendButton")
        self.send_button.setCursor(Qt.PointingHandCursor)
        self.send_button.setToolTip("Gönder (Enter)")
        self.send_button.clicked.connect(lambda: self.send(self.input.text()))
        inner.addWidget(self.send_button)
        row.addWidget(self.composer, 100)
        row.addStretch(1)
        outer.addLayout(row)
        hint = QLabel("Riskli işlemlerde (silme, taşıma, kapatma) her zaman önce onay sorulur  ·  🎤 sesle  ·  /yeni  ·  /yardim")
        hint.setObjectName("hint")
        outer.addWidget(hint, 0, Qt.AlignHCenter)
        self._set_input_enabled(False)
        return wrapper

    def eventFilter(self, obj, event):
        if obj is self.input and event.type() in (QEvent.FocusIn, QEvent.FocusOut):
            self.composer.setProperty("focused", event.type() == QEvent.FocusIn)
            self.composer.style().unpolish(self.composer)
            self.composer.style().polish(self.composer)
        return super().eventFilter(obj, event)

    def _add(self, widget):
        """Mesajı 'düşünüyor' göstergesinin hemen üstüne ekler."""
        self.empty_state.hide()
        self.messages.insertWidget(self.messages.indexOf(self.typing), widget)

    def _set_input_enabled(self, enabled):
        self.input.setEnabled(enabled)
        self.send_button.setEnabled(enabled)
        self.mic_button.setEnabled(enabled or self.listening)   # dinlerken iptal için açık kalır
        self.new_chat_button.setEnabled(enabled)
        if enabled:
            self.input.setFocus()

    def _set_status(self, text, color):
        self.status_label.setText(text)
        self.status_dot.set_color(color)

    def _start_warm_up(self):
        self.busy = True
        self.retry_button.hide()
        self._set_status("Model yükleniyor… (ilk açılışta 30-40 sn sürebilir)", theme.WARN)
        self.request_warm_up.emit()

    def _on_ready(self, seconds):
        self.busy = False
        self.ready_ok = True
        name = f" · {self.model_name}" if self.model_name else ""
        self._set_status(f"Hazır{name}", theme.KIND_COLORS["done"])
        self._set_input_enabled(True)

    def _on_warm_failed(self, error):
        self.busy = False
        self._set_status("Model başlatılamadı", theme.KIND_COLORS["error"])
        self.retry_button.show()
        self._add(info_line(f"Model başlatılamadı: {error}\nOllama açık mı? Açıp 'Tekrar dene'ye bas."))

    def send(self, text):
        text = (text or "").strip()
        if not text or self.busy or not self.ready_ok:
            return
        self.input.clear()
        self.worker.stop_speaking()          # önceki cevap hâlâ okunuyorsa kes
        if text.startswith("/"):
            self._run_command(text.lower())
            return
        self._add(user_bubble(text))
        self.busy = True
        self._set_input_enabled(False)
        self.typing.start()
        self.request_handle.emit(text)

    def _run_command(self, command):
        if command == "/yeni":
            self.new_chat()
        elif command == "/cik":
            self.close()
        elif command == "/yardim":
            lines = [f"{name}  —  {desc}" for name, desc in GUI_COMMANDS.items()]
            self._add(info_line("\n".join(lines) + "\nBunların dışında yazdığın her cümle asistana gider."))
        else:
            self._add(info_line(f"Bilinmeyen komut: {command}. Komutlar için /yardim yaz."))

    def _on_reply(self, reply, seconds):
        self.typing.stop()
        self._add(assistant_bubble(reply, seconds))
        self.busy = False
        self._set_input_enabled(True)
        if self.voice_request:
            self.voice_request = False
            self.request_speak.emit(reply.message)

    # ---------------------------------------------------------------- ses (🎤)
    def _set_recording(self, recording):
        self.listening = recording
        self.mic_button.setProperty("recording", recording)
        self.mic_button.style().unpolish(self.mic_button)
        self.mic_button.style().polish(self.mic_button)

    def toggle_listen(self):
        if self.listening:
            self.worker.cancel_listen()      # ana thread'den: kayıt döngüsü hemen biter
            return
        if self.busy or not self.ready_ok or not self.voice_enabled:
            return
        self.worker.stop_speaking()
        self.busy = True
        self._set_recording(True)
        self._set_input_enabled(False)
        self.typing.start(LISTEN_TEXTS["calibrating"])
        self.worker.prepare_listen()
        self.request_listen.emit()

    def _on_listen_state(self, state):
        if state in LISTEN_TEXTS:
            self.typing.start(LISTEN_TEXTS[state])

    def _finish_listening(self):
        self.typing.stop()
        self._set_recording(False)
        self.busy = False
        self._set_input_enabled(True)

    def _on_heard(self, text):
        cancelled = self.worker._listen_cancelled
        self._finish_listening()
        if cancelled:
            self._add(info_line("Dinleme iptal edildi."))
            return
        if not text.strip():
            self._add(info_line("Bir şey duyamadım. 🎤'a basıp tekrar konuşabilirsin."))
            return
        self.voice_request = True
        self.send(text)

    def _on_voice_failed(self, error):
        if self.listening:
            self._finish_listening()
        self._add(info_line(f"Ses hatası: {error}"))

    def _on_approval(self, tool_name, args, reason):
        self.typing.stop()
        card = ApprovalCard(tool_name, args, reason)
        card.answered.connect(self._on_approval_answered)
        self._add(card)

    def _on_approval_answered(self, approved):
        self.worker.answer_approval(approved)
        self.typing.start()

    def new_chat(self):
        if self.busy:
            return
        if self.worker.assistant is not None:
            self.worker.assistant.reset()
        for i in reversed(range(self.messages.count())):
            widget = self.messages.itemAt(i).widget()
            if widget is not None and widget not in (self.empty_state, self.typing):
                self.messages.takeAt(i)
                widget.hide()            # silme bir sonraki olay turunda olur; o ana kadar görünmesin
                widget.deleteLater()
        self.empty_state.show()
        self.input.setFocus()

    def closeEvent(self, event):
        self.worker.close()                  # bekleyen onay 'hayır', kayıt iptal, okuma durur
        self.thread.quit()
        if not self.thread.wait(3000):
            pass
        super().closeEvent(event)
