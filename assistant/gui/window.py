"""Ana pencere.

Düzen:  [ üst çubuk: logo, durum, Hızlı pencere, Yeni sohbet ]
        [ sol panel: canlı çekirdek, durum, göstergeler ][ sohbet + giriş kutusu ]

Çekirdeğe tıklamak (ya da 🎤) dinlemeyi başlatır. tray=True ise kapatma düğmesi pencereyi
sistem tepsisine gizler; uygulama tepsideki menüden "Çıkış" ile kapanır.
"""
import ctypes
import sys

from PySide6.QtCore import QEvent, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMenu,
                               QPushButton, QScrollArea, QSystemTrayIcon, QVBoxLayout, QWidget)

from assistant.gui import theme
from assistant.gui.hotkey import display_hotkey
from assistant.gui.monitor import SystemMonitor, VitalsPanel
from assistant.gui.orb import OrbWidget
from assistant.gui.overlay import QuickOverlay
from assistant.gui.widgets import (ApprovalCard, GradientLogo, StatusDot, TypingIndicator, app_icon,
                                   assistant_bubble, info_line, user_bubble)
from assistant.gui.worker import AssistantWorker

SUGGESTIONS = [
    "Yarın hava nasıl olacak?",
    "10 dakika sonra çayı hatırlat",
    "Sesi 30'a indir",
    "İndirilenlerdeki PDF'leri listele",
]
CONTENT_MAX_WIDTH = 760
CORE_WIDTH = 300
GUI_COMMANDS = {"/yeni": "Yeni sohbet başlatır", "/yardim": "Komutları listeler", "/cik": "Pencereyi kapatır"}
# 🎤 dinlerken göstergede yazan metin (recorder'ın durumlarına göre)
LISTEN_TEXTS = {
    "loading": "Ses modeli yükleniyor",
    "calibrating": "Dinliyorum",
    "waiting": "Dinliyorum, konuşabilirsin",
    "speaking": "Seni duyuyorum",
    "done": "Yazıya çevriliyor",
}
# kayıt durumu -> çekirdek durumu
LISTEN_CORE = {"loading": "listening", "calibrating": "listening", "waiting": "listening",
               "speaking": "hearing", "done": "thinking"}
CORE_TEXTS = {
    "loading": "Model yükleniyor",
    "idle": "Hazır",
    "listening": "Dinliyorum",
    "hearing": "Seni duyuyorum",
    "thinking": "Düşünüyorum",
    "speaking": "Konuşuyorum",
    "approval": "Onayını bekliyorum",
    "error": "Bir sorun var",
}


def apply_dark_title_bar(widget):
    """Windows 11'de başlık çubuğunu koyu yapar ve zemin rengine boyar (desteklenmiyorsa sessizce geçer)."""
    if sys.platform != "win32":
        return
    try:
        hwnd = int(widget.winId())
        dwm = ctypes.windll.dwmapi
        dark = ctypes.c_int(1)
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))      # koyu mod
        r, g, b = (int(theme.BG[i:i + 2], 16) for i in (1, 3, 5))
        caption = ctypes.c_int(r | (g << 8) | (b << 16))                                  # COLORREF: 0x00BBGGRR
        dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(caption), ctypes.sizeof(caption))
    except Exception:
        pass


class MainWindow(QMainWindow):
    request_warm_up = Signal()
    request_handle = Signal(str)
    request_listen = Signal()
    request_speak = Signal(str)

    def __init__(self, assistant_factory, model_name="", voice_factory=None, tray=False,
                 hotkey_text="", monitor_readers=None):
        super().__init__()
        self.model_name = model_name
        self.busy = True
        self.ready_ok = False
        self.listening = False
        self.voice_request = False      # son istek 🎤 ile mi geldi? (geldiyse cevap sesli okunur)
        self.overlay_request = False    # son istek hızlı pencereden mi geldi?
        self.voice_enabled = voice_factory is not None
        self.hotkey_text = hotkey_text
        self.core_state = "loading"
        self._card = None               # cevap bekleyen onay kartı
        self._quitting = False
        self._tray_hint_shown = False
        self.setWindowTitle("TOMALP")
        self.setWindowIcon(app_icon())
        self.resize(1120, 820)
        self.setMinimumSize(860, 600)
        self.setStyleSheet(theme.STYLESHEET)

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_header())
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self._build_core_panel())
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        right.addWidget(self._build_chat(), 1)
        right.addWidget(self._build_composer())
        body.addLayout(right, 1)
        root.addLayout(body, 1)

        self.overlay = QuickOverlay()
        self.overlay.submitted.connect(self._send_from_overlay)
        self.overlay.orb_clicked.connect(self._listen_from_overlay)
        self.overlay.approval_answered.connect(self._answer_from_overlay)

        self.monitor = SystemMonitor(monitor_readers, parent=self)
        self.monitor.updated.connect(self.vitals.apply)

        self.tray = self._build_tray() if tray else None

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
        self.worker.level.connect(self._on_level)
        self.worker.speaking.connect(self._on_speaking)
        self.worker.ready.connect(self._on_ready)
        self.worker.warm_failed.connect(self._on_warm_failed)
        self.worker.replied.connect(self._on_reply)
        self.worker.approval_requested.connect(self._on_approval)
        self.thread.start()
        self._start_warm_up()

    # ================================================================ yapı
    def _build_header(self):
        header = QFrame()
        header.setObjectName("header")
        layout = QHBoxLayout(header)
        layout.setContentsMargins(22, 12, 18, 12)
        layout.setSpacing(12)
        layout.addWidget(GradientLogo(18))
        layout.addSpacing(6)
        self.status_dot = StatusDot()
        layout.addWidget(self.status_dot, 0, Qt.AlignVCenter)
        self.status_label = QLabel("Model yükleniyor")
        self.status_label.setObjectName("status")
        layout.addWidget(self.status_label)
        layout.addStretch(1)
        self.retry_button = self._ghost_button("Tekrar dene", self._start_warm_up)
        self.retry_button.hide()
        layout.addWidget(self.retry_button)
        self.quick_button = self._ghost_button("Hızlı pencere", self.show_overlay)
        tip = f" ({display_hotkey(self.hotkey_text)})" if self.hotkey_text else ""
        self.quick_button.setToolTip("Ekranın üstünde küçük bir pencere açar" + tip)
        layout.addWidget(self.quick_button)
        self.new_chat_button = self._ghost_button("Yeni sohbet", self.new_chat)
        layout.addWidget(self.new_chat_button)
        return header

    def _ghost_button(self, text, slot):
        button = QPushButton(text)
        button.setObjectName("ghostButton")
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(slot)
        return button

    def _build_core_panel(self):
        panel = QFrame()
        panel.setObjectName("corePanel")
        panel.setFixedWidth(CORE_WIDTH)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(28, 26, 28, 24)
        layout.setSpacing(0)

        self.orb = OrbWidget(236)
        self.orb.clicked.connect(self._on_orb_clicked)
        if self.voice_enabled:
            self.orb.setCursor(Qt.PointingHandCursor)
            self.orb.setToolTip("Dinlemem için dokun; dinlerken tekrar dokunursan iptal olur")
        layout.addWidget(self.orb, 0, Qt.AlignHCenter)
        layout.addSpacing(6)
        self.core_label = QLabel(CORE_TEXTS["loading"])
        self.core_label.setObjectName("coreState")
        self.core_label.setAlignment(Qt.AlignHCenter)
        layout.addWidget(self.core_label)
        layout.addSpacing(4)
        self.core_detail = QLabel("İlk açılış 30-40 saniye sürebilir")
        self.core_detail.setObjectName("coreDetail")
        self.core_detail.setAlignment(Qt.AlignHCenter)
        self.core_detail.setWordWrap(True)
        layout.addWidget(self.core_detail)
        layout.addSpacing(10)
        self.hotkey_hint = QLabel(f"Her yerden: {display_hotkey(self.hotkey_text)}" if self.hotkey_text else "")
        self.hotkey_hint.setObjectName("hotkeyHint")
        self.hotkey_hint.setAlignment(Qt.AlignHCenter)
        self.hotkey_hint.setVisible(bool(self.hotkey_text))
        layout.addWidget(self.hotkey_hint)
        layout.addStretch(1)

        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background: {theme.BORDER};")
        layout.addWidget(line)
        layout.addSpacing(16)
        self.vitals = VitalsPanel()
        layout.addWidget(self.vitals)
        return panel

    def _build_chat(self):
        self.scroll = QScrollArea()
        self.scroll.setObjectName("chatArea")
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.verticalScrollBar().rangeChanged.connect(
            lambda _min, maximum: self.scroll.verticalScrollBar().setValue(maximum))

        holder = QWidget()
        outer = QHBoxLayout(holder)
        outer.setContentsMargins(28, 22, 28, 18)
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
        layout.setContentsMargins(0, 64, 0, 0)
        layout.setSpacing(6)
        welcome = QLabel("Merhaba.")
        welcome.setObjectName("welcome")
        layout.addWidget(welcome)
        subtitle = QLabel("Bilgisayarında senin için ne yapayım? Yazabilir ya da sesle söyleyebilirsin.")
        subtitle.setObjectName("subtitle")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)
        layout.addSpacing(22)
        for text in SUGGESTIONS:
            button = QPushButton(text)
            button.setObjectName("suggestion")
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _=False, t=text: self.send(t))
            layout.addWidget(button, 0, Qt.AlignLeft)
        return box

    def _build_composer(self):
        wrapper = QWidget()
        outer = QVBoxLayout(wrapper)
        outer.setContentsMargins(28, 6, 28, 14)
        outer.setSpacing(6)
        row = QHBoxLayout()
        row.addStretch(1)
        self.composer = QFrame()
        self.composer.setObjectName("composer")
        self.composer.setMaximumWidth(CONTENT_MAX_WIDTH)
        inner = QHBoxLayout(self.composer)
        inner.setContentsMargins(14, 5, 6, 5)
        inner.setSpacing(6)
        self.input = QLineEdit()
        self.input.setObjectName("input")
        self.input.setPlaceholderText("Bir şey iste, örneğin: Masaüstünde Rapor diye klasör aç")
        self.input.returnPressed.connect(lambda: self.send(self.input.text()))
        self.input.installEventFilter(self)
        inner.addWidget(self.input, 1)
        self.mic_button = QPushButton(theme.ICON_MIC)
        self.mic_button.setObjectName("micButton")
        self.mic_button.setCursor(Qt.PointingHandCursor)
        self.mic_button.setToolTip("Sesle söyle: tıkla ve konuş, susunca gönderilir (dinlerken tekrar tıklarsan iptal)")
        self.mic_button.clicked.connect(self.toggle_listen)
        self.mic_button.setVisible(self.voice_enabled)
        inner.addWidget(self.mic_button)
        self.send_button = QPushButton(theme.ICON_SEND)
        self.send_button.setObjectName("sendButton")
        self.send_button.setCursor(Qt.PointingHandCursor)
        self.send_button.setToolTip("Gönder (Enter)")
        self.send_button.clicked.connect(lambda: self.send(self.input.text()))
        inner.addWidget(self.send_button)
        row.addWidget(self.composer, 100)
        row.addStretch(1)
        outer.addLayout(row)
        hint = QLabel("Silme, taşıma, kapatma gibi riskli işlerde önce onayın sorulur. Komutlar için /yardim yaz.")
        hint.setObjectName("hint")
        outer.addWidget(hint, 0, Qt.AlignHCenter)
        self._set_input_enabled(False)
        return wrapper

    def _build_tray(self):
        tray = QSystemTrayIcon(app_icon(), self)
        tray.setToolTip("TOMALP")
        menu = QMenu()
        menu.setStyleSheet(f"QMenu {{ background: {theme.SURFACE}; color: {theme.TEXT}; border: 1px solid {theme.BORDER};"
                           f" padding: 4px; }} QMenu::item {{ padding: 6px 18px; border-radius: 4px; }}"
                           f" QMenu::item:selected {{ background: {theme.SURFACE_2}; }}"
                           f" QMenu::separator {{ height: 1px; background: {theme.BORDER}; margin: 4px 6px; }}")
        actions = [("Pencereyi göster", self.show_from_tray), ("Hızlı pencere", self.show_overlay),
                   ("Dinle", self.listen_from_anywhere), (None, None), ("Çıkış", self.quit_app)]
        for text, slot in actions:
            if text is None:
                menu.addSeparator()
                continue
            action = QAction(text, menu)
            action.triggered.connect(slot)
            menu.addAction(action)
        tray.setContextMenu(menu)
        self._tray_menu = menu
        tray.activated.connect(self._on_tray_activated)
        tray.show()
        return tray

    # ================================================================ durum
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
        if hasattr(self, "overlay"):
            self.overlay.set_input_enabled(enabled)
        if enabled and not (hasattr(self, "overlay") and self.overlay.isVisible()):
            self.input.setFocus()

    def _set_status(self, text, color):
        self.status_label.setText(text)
        self.status_dot.set_color(color)

    def _set_core(self, state, detail=None):
        """Çekirdeği, altındaki yazıyı ve hızlı penceredeki durumu birlikte günceller."""
        self.core_state = state
        self.orb.set_state(state)
        self.core_label.setText(CORE_TEXTS[state])
        if detail is not None:
            self.core_detail.setText(detail)
        self.overlay.set_state(state, CORE_TEXTS[state] if state not in ("listening", "hearing") or detail is None
                               else detail)

    def _idle_detail(self):
        if self.voice_enabled:
            return "Yaz ya da çekirdeğe dokunup konuş"
        return "Aşağıya yazman yeterli"

    def _start_warm_up(self):
        self.busy = True
        self.retry_button.hide()
        self._set_status("Model yükleniyor, ilk açılışta 30-40 sn sürebilir", theme.WARN)
        self._set_core("loading", "İlk açılış 30-40 saniye sürebilir")
        self.request_warm_up.emit()

    def _on_ready(self, seconds):
        self.busy = False
        self.ready_ok = True
        name = f" ({self.model_name})" if self.model_name else ""
        self._set_status(f"Hazır{name}", theme.MINT)
        self._set_core("idle", self._idle_detail())
        self._set_input_enabled(True)

    def _on_warm_failed(self, error):
        self.busy = False
        self._set_status("Model başlatılamadı", theme.CORAL)
        self._set_core("error", "Ollama açık mı? Açıp Tekrar dene'ye bas.")
        self.retry_button.show()
        self._add(info_line(f"Model başlatılamadı: {error}\nOllama açık mı? Açıp 'Tekrar dene'ye bas."))

    # ================================================================ istek / cevap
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
        self._set_core("thinking", "")
        self.request_handle.emit(text)

    def _run_command(self, command):
        if command == "/yeni":
            self.new_chat()
        elif command == "/cik":
            self.quit_app()
        elif command == "/yardim":
            lines = [f"{name}: {desc}" for name, desc in GUI_COMMANDS.items()]
            if self.hotkey_text:
                lines.append(f"{display_hotkey(self.hotkey_text)}: her yerden hızlı pencereyi açar ve dinler")
            self._add(info_line("\n".join(lines) + "\nBunların dışında yazdığın her cümle asistana gider."))
        else:
            self._add(info_line(f"Bilinmeyen komut: {command}. Komutlar için /yardim yaz."))

    def _on_reply(self, reply, seconds):
        self.typing.stop()
        self._card = None
        self.overlay.clear_approval()
        self._add(assistant_bubble(reply, seconds))
        self.busy = False
        if reply.kind == "error":
            self._set_core("idle", "Son istek yapılamadı; ayrıntı sohbette")
        else:
            self._set_core("idle", self._idle_detail())
        self._set_input_enabled(True)
        if self.overlay_request:
            self.overlay_request = False
            self.overlay.show_reply(reply.message)
        if self.voice_request:
            self.voice_request = False
            self.request_speak.emit(reply.message)

    # ================================================================ ses (🎤)
    def _set_recording(self, recording):
        self.listening = recording
        self.mic_button.setProperty("recording", recording)
        self.mic_button.style().unpolish(self.mic_button)
        self.mic_button.style().polish(self.mic_button)

    def _on_orb_clicked(self):
        if self.voice_enabled:
            self.toggle_listen()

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
        self._set_core("listening", LISTEN_TEXTS["calibrating"])
        self.worker.prepare_listen()
        self.request_listen.emit()

    def _on_listen_state(self, state):
        if state in LISTEN_TEXTS:
            self.typing.start(LISTEN_TEXTS[state])
            self._set_core(LISTEN_CORE[state], LISTEN_TEXTS[state])

    def _on_level(self, value):
        self.orb.set_level(value)
        if self.overlay.isVisible():
            self.overlay.set_level(value)

    def _on_speaking(self, active):
        if active:
            self._set_core("speaking", "Kesmek için yeni bir şey iste ya da yaz")
        elif self.core_state == "speaking":
            self._set_core("idle", self._idle_detail())

    def _finish_listening(self):
        self.typing.stop()
        self._set_recording(False)
        self.busy = False
        self._set_core("idle", self._idle_detail())
        self._set_input_enabled(True)

    def _on_heard(self, text):
        cancelled = self.worker._listen_cancelled
        self._finish_listening()
        if cancelled:
            self._add(info_line("Dinleme iptal edildi."))
            self.overlay.show_detail("Dinleme iptal edildi.")
            return
        if not text.strip():
            self._add(info_line("Bir şey duyamadım. 🎤'a basıp tekrar konuşabilirsin."))
            self.overlay.show_reply("Bir şey duyamadım. Küreye dokunup tekrar konuşabilirsin.")
            return
        self.voice_request = True
        if self.overlay.isVisible():
            self.overlay_request = True
            self.overlay.show_detail(f"“{text}”")
        self.send(text)

    def _on_voice_failed(self, error):
        if self.listening:
            self._finish_listening()
        self._add(info_line(f"Ses hatası: {error}"))
        self.overlay.show_reply(f"Ses hatası: {error}")

    # ================================================================ onay
    def _on_approval(self, tool_name, args, reason):
        self.typing.stop()
        card = ApprovalCard(tool_name, args, reason)
        card.answered.connect(self._on_approval_answered)
        self._card = card
        self._add(card)
        lines = reason.split("\n")
        preview = "\n".join(lines[1:]).strip() or lines[0]
        self._set_core("approval", "Sohbetteki kartta onayla ya da iptal et")
        if self.overlay.isVisible():
            self.overlay.show_approval(preview)
        elif not self.isVisible() and self.tray is not None:
            self.show_from_tray()          # tepsideyken onay sorulursa pencere öne gelir

    def _on_approval_answered(self, approved):
        self._card = None
        self.overlay.clear_approval()
        self.worker.answer_approval(approved)
        self.typing.start()
        self._set_core("thinking", "")

    def _answer_from_overlay(self, approved):
        if self._card is not None:
            self._card._answer(approved)        # kart da güncellensin; cevap kart üzerinden gider

    # ================================================================ hızlı pencere / kısayol / tepsi
    def show_overlay(self):
        self.overlay.set_state(self.core_state, CORE_TEXTS[self.core_state])
        self.overlay.show_detail("")
        self.overlay.popup()

    def listen_from_anywhere(self):
        """Kısayola basıldı: hızlı pencere kapalıysa açar ve dinlemeye başlar; açıksa kapatır
        (dinliyorsa dinlemeyi iptal eder)."""
        if self.overlay.isVisible():
            if self.listening:
                self.worker.cancel_listen()
            else:
                self.overlay.hide()
            return
        self.show_overlay()
        if self.voice_enabled and not self.busy and self.ready_ok:
            self.toggle_listen()

    def _send_from_overlay(self, text):
        if self.busy or not self.ready_ok:
            return
        self.overlay_request = not text.startswith("/")
        self.send(text)

    def _listen_from_overlay(self):
        if self.voice_enabled:
            self.toggle_listen()

    def show_from_tray(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _on_tray_activated(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            if self.isVisible() and not self.isMinimized():
                self.hide()
            else:
                self.show_from_tray()

    def quit_app(self):
        self._quitting = True
        self.close()

    # ================================================================ yeni sohbet / pencere olayları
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

    def showEvent(self, event):
        apply_dark_title_bar(self)
        self.monitor.start()             # göstergeler yalnızca pencere görünürken ölçer
        super().showEvent(event)

    def hideEvent(self, event):
        self.monitor.stop()
        super().hideEvent(event)

    def changeEvent(self, event):
        if event.type() == QEvent.WindowStateChange:
            if self.isMinimized():
                self.monitor.stop()
            elif self.isVisible():
                self.monitor.start()
        super().changeEvent(event)

    def closeEvent(self, event):
        if self.tray is not None and not self._quitting:
            event.ignore()               # tepsiye gizlen; asıl çıkış tepsi menüsünden
            self.hide()
            if not self._tray_hint_shown:
                self._tray_hint_shown = True
                hint = f" {display_hotkey(self.hotkey_text)} ile her yerden çağırabilirsin." if self.hotkey_text else ""
                self.tray.showMessage("TOMALP arka planda", "Tepsideki simgeden geri açabilirsin." + hint,
                                      app_icon(), 4000)
            return
        self.overlay.close()
        self.monitor.close()
        if self.tray is not None:
            self.tray.hide()
        self.worker.close()                  # bekleyen onay 'hayır', kayıt iptal, okuma durur
        self.thread.quit()
        self.thread.wait(3000)
        super().closeEvent(event)
        if self.tray is not None:
            QApplication.instance().quit()
