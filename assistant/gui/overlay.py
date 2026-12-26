"""Hızlı pencere: kısayolla (Ctrl+Alt+Boşluk) ekranın üstünde açılan yarı saydam kapsül.

Ana pencereyi açmadan sesle ya da yazarak tek bir şey istemek içindir. Kendi başına iş yapmaz:
ne yazıldığını / tıklandığını sinyallerle ana pencereye bildirir, ana pencere de durumu buraya yansıtır.
Esc ya da kısayola tekrar basmak kapatır; cevap geldikten bir süre sonra kendiliğinden kaybolur.
"""
from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from assistant.gui import theme
from assistant.gui.orb import OrbWidget

WIDTH = 600
TOP_MARGIN = 56
AUTO_HIDE_MS = 9000


class QuickOverlay(QWidget):
    submitted = Signal(str)            # yazılıp Enter'a basıldı
    orb_clicked = Signal()             # küreye tıklandı (dinle / dinlemeyi iptal et)
    approval_answered = Signal(bool)
    hidden = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating, False)
        self.setWindowTitle("TOMALP hızlı pencere")
        self.setFixedWidth(WIDTH)
        self.setStyleSheet(theme.STYLESHEET + "QWidget { background: transparent; }"
                           f"#overlayInput {{ background: {theme.SURFACE}; }}")

        root = QHBoxLayout(self)
        root.setContentsMargins(18, 16, 20, 16)
        root.setSpacing(14)
        self.orb = OrbWidget(76)
        self.orb.setCursor(Qt.PointingHandCursor)
        self.orb.setToolTip("Dinlemek için tıkla")
        self.orb.clicked.connect(self.orb_clicked)
        root.addWidget(self.orb, 0, Qt.AlignTop)

        column = QVBoxLayout()
        column.setSpacing(6)
        # Üstte küçük durum yazısı ("Dinliyorum"); altında asıl içerik (duyulan cümle, cevap, onay sorusu)
        self.state_label = QLabel("Hazır")
        self.state_label.setObjectName("overlayDetail")
        self.detail_label = QLabel("")
        self.detail_label.setObjectName("overlayText")
        self.detail_label.setWordWrap(True)
        self.detail_label.setTextFormat(Qt.PlainText)
        self.detail_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.detail_label.hide()
        self.input = QLineEdit()
        self.input.setObjectName("overlayInput")
        self.input.setPlaceholderText("Yaz ve Enter'a bas, ya da küreye dokunup konuş")
        self.input.returnPressed.connect(self._submit)

        self.approval_row = QWidget()
        buttons = QHBoxLayout(self.approval_row)
        buttons.setContentsMargins(0, 2, 0, 0)
        buttons.addStretch(1)
        self.reject_button = QPushButton("İptal")
        self.reject_button.setObjectName("rejectButton")
        self.approve_button = QPushButton("Onayla")
        self.approve_button.setObjectName("approveButton")
        for button, value in ((self.reject_button, False), (self.approve_button, True)):
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _=False, v=value: self._answer(v))
            buttons.addWidget(button)
        self.approval_row.hide()

        column.addWidget(self.state_label)
        column.addWidget(self.detail_label)
        column.addWidget(self.approval_row)
        column.addWidget(self.input)
        root.addLayout(column, 1)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._auto_hide)

    # ------------------------------------------------------------ ana pencerenin kullandıkları
    def popup(self):
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        self.adjustSize()
        self.move(area.x() + (area.width() - self.width()) // 2, area.y() + TOP_MARGIN)
        self._hide_timer.stop()
        self.show()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()

    def set_state(self, state, text):
        self.orb.set_state(state)
        self.state_label.setText(text)
        QTimer.singleShot(500, self.update)          # kenar rengi çekirdeğin yeni rengini alsın
        if state in ("listening", "hearing", "thinking", "approval", "speaking"):
            self._hide_timer.stop()

    def set_level(self, value):
        self.orb.set_level(value)

    def set_input_enabled(self, enabled):
        self.input.setEnabled(enabled)
        if enabled and self.isVisible():
            self.input.setFocus()

    def show_detail(self, text):
        self.detail_label.setText(text)
        self.detail_label.setVisible(bool(text))
        self.adjustSize()

    def show_reply(self, message):
        """Cevabı gösterir; fare üstünde değilse ve bir şey yazılmıyorsa bir süre sonra kapanır."""
        self.show_detail(message)
        if self.isVisible():
            self._hide_timer.start(AUTO_HIDE_MS)

    def show_approval(self, preview):
        self.show_detail(preview)
        self.approve_button.setEnabled(True)
        self.reject_button.setEnabled(True)
        self.approval_row.show()
        self.adjustSize()

    def clear_approval(self):
        self.approval_row.hide()
        self.adjustSize()

    # ------------------------------------------------------------ iç işler
    def _submit(self):
        text = self.input.text().strip()
        if text:
            self.input.clear()
            self.show_detail("")
            self.submitted.emit(text)

    def _answer(self, approved):
        self.approve_button.setEnabled(False)
        self.reject_button.setEnabled(False)
        self.approval_answered.emit(approved)

    def _auto_hide(self):
        if self.underMouse() or self.input.text():
            self._hide_timer.start(AUTO_HIDE_MS // 2)
            return
        self.hide()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.hide()
            return
        super().keyPressEvent(event)

    def hideEvent(self, event):
        self._hide_timer.stop()
        self.hidden.emit()
        super().hideEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(rect, 22, 22)
        fill = QColor(theme.BG)
        fill.setAlpha(236)
        painter.fillPath(path, fill)
        edge = QColor(self.orb._colors[0])
        edge.setAlpha(90)
        painter.setPen(QPen(edge, 1.2))
        painter.drawPath(path)
        painter.end()
