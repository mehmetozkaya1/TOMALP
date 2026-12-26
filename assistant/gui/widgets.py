"""Arayüzün parçaları: logo, mesaj baloncukları, onay kartı, 'düşünüyor' göstergesi.
Metinler her zaman DÜZ METİN gösterilir (dosya adındaki '<b>' gibi şeyler HTML sanılmasın)."""
import json

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from assistant.gui import theme

BUBBLE_MAX_WIDTH = 560


def plain_label(text, name, wrap=True):
    label = QLabel(text)
    label.setObjectName(name)
    label.setTextFormat(Qt.PlainText)
    label.setWordWrap(wrap)
    label.setTextInteractionFlags(Qt.TextSelectableByMouse)   # cevaplar kopyalanabilsin
    return label


def breakable(text):
    """Boşluksuz uzun dosya adları ve yollar ('a_b_c.pdf', 'C:\\Users\\...') satıra sığsın diye
    _ - \\ / karakterlerinden sonra görünmez bir bölme noktası (sıfır genişlikli boşluk) ekler."""
    for char in ("_", "-", "\\", "/"):
        text = text.replace(char, char + "\u200b")
    return text


def bubble_label(text, name, max_width, pixel_size=14, family=theme.FONT_FAMILY, bold=False):
    """Baloncuk içi metin. Satır kaydırmalı QLabel'lar kendiliğinden çok daralır ve yüksekliği
    yanlış hesaplanır; bu yüzden metnin uzunluğuna göre bir en az genişlik veriyoruz.
    Yazı tipi burada da verilir: etiket henüz pencereye eklenmediği için stil sayfası ölçüme yansımaz."""
    label = plain_label(text, name)
    font = QFont(family)
    font.setPixelSize(pixel_size)
    font.setBold(bold)
    label.setFont(font)
    metrics = QFontMetrics(font)
    longest = max((metrics.horizontalAdvance(line) for line in text.split("\n")), default=0)
    label.setMinimumWidth(min(longest + 8, max_width))
    label.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
    return label


class GradientLogo(QWidget):
    """'TOMALP' yazısı; CLI'deki gibi camgöbeğinden mora renk geçişiyle çizilir."""

    def __init__(self, pixel_size=28, text="TOMALP", parent=None):
        super().__init__(parent)
        self.text = text
        self.font = QFont(theme.DISPLAY_FAMILY)
        self.font.setPixelSize(pixel_size)
        self.font.setWeight(QFont.Bold)
        self.font.setLetterSpacing(QFont.AbsoluteSpacing, pixel_size * 0.18)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def sizeHint(self):
        metrics = QFontMetrics(self.font)
        return QSize(metrics.horizontalAdvance(self.text) + 4, metrics.height() + 2)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        metrics = QFontMetrics(self.font)
        path.addText(0, metrics.ascent(), self.font, self.text)
        gradient = QLinearGradient(0, 0, self.width(), 0)
        for i, color in enumerate(theme.GRADIENT):
            gradient.setColorAt(i / (len(theme.GRADIENT) - 1), QColor(color))
        painter.fillPath(path, gradient)


def app_icon():
    """Pencere / görev çubuğu simgesi: renk geçişli yuvarlak içinde 'T'."""
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    gradient = QLinearGradient(0, 0, 64, 64)
    gradient.setColorAt(0, QColor(theme.GRADIENT[0]))
    gradient.setColorAt(1, QColor(theme.GRADIENT[-1]))
    painter.setBrush(gradient)
    painter.setPen(Qt.NoPen)
    painter.drawRoundedRect(QRectF(2, 2, 60, 60), 16, 16)
    font = QFont(theme.FONT_FAMILY)
    font.setPixelSize(38)
    font.setWeight(QFont.Black)
    painter.setFont(font)
    painter.setPen(QColor(theme.BG))
    painter.drawText(QRectF(0, 0, 64, 62), Qt.AlignCenter, "T")
    painter.end()
    return QIcon(pixmap)


class StatusDot(QLabel):
    """Başlıktaki küçük durum noktası: sarı = yükleniyor, yeşil = hazır, kırmızı = hata."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(9, 9)
        self.set_color(theme.WARN)

    def set_color(self, color):
        self.setStyleSheet(f"background: {color}; border-radius: 4px;")


def _row(widget, align_right):
    """Baloncuğu sola ya da sağa yaslayan satır."""
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    if align_right:
        layout.addStretch(1)
    layout.addWidget(widget)
    if not align_right:
        layout.addStretch(1)
    return row


def user_bubble(text):
    bubble = QFrame()
    bubble.setObjectName("userBubble")
    bubble.setMaximumWidth(BUBBLE_MAX_WIDTH)
    layout = QVBoxLayout(bubble)
    layout.setContentsMargins(14, 10, 14, 10)
    layout.addWidget(bubble_label(text, "bubbleText", BUBBLE_MAX_WIDTH - 28))
    return _row(bubble, align_right=True)


def assistant_bubble(reply, seconds=None):
    """Asistanın cevabı: türüne göre renkli işaret, mesaj, (varsa) yapılan adımlar ve süre."""
    color = theme.KIND_COLORS.get(reply.kind, theme.DIM)
    bubble = QFrame()
    bubble.setObjectName("assistantBubble")
    bubble.setMaximumWidth(BUBBLE_MAX_WIDTH)
    outer = QHBoxLayout(bubble)
    outer.setContentsMargins(12, 10, 14, 10)
    outer.setSpacing(10)

    badge = QLabel(theme.KIND_MARKS.get(reply.kind, "•"))
    badge.setObjectName("badge")
    badge.setFixedSize(22, 22)
    badge.setAlignment(Qt.AlignCenter)
    badge.setStyleSheet(f"background: {color}22; color: {color}; border-radius: 11px; font-weight: 700;")
    outer.addWidget(badge, 0, Qt.AlignTop)

    column = QVBoxLayout()
    column.setSpacing(4)
    text_width = BUBBLE_MAX_WIDTH - 70     # kenar boşlukları + işaret
    column.addWidget(bubble_label(breakable(reply.message), "bubbleText", text_width))

    steps = reply.steps or []
    if not steps and reply.tool is not None:      # başarısız tek adım: steps boş ama araç belli
        steps = [{"tool": reply.tool, "args": reply.args}]
    if steps:
        lines = []
        for number, step in enumerate(steps, start=1):
            args = json.dumps(step.get("args") or {}, ensure_ascii=False)
            prefix = f"{number}. " if len(steps) > 1 else ""
            lines.append(f"{prefix}{step['tool']} {args}")
        column.addWidget(bubble_label("\n".join(lines), "steps", text_width, 11, theme.CODE_FAMILY))
    if seconds is not None:
        column.addWidget(plain_label(f"{seconds:.1f} sn", "meta"))
    outer.addLayout(column, 1)
    return _row(bubble, align_right=False)


def info_line(text):
    """Ortalanmış soluk bilgi satırı ('Yeni sohbet başladı' gibi)."""
    label = plain_label(text, "info")
    label.setAlignment(Qt.AlignCenter)
    return label


class TypingIndicator(QLabel):
    """'Düşünüyor...' yazısı; noktalar sırayla artar."""

    def __init__(self, parent=None):
        super().__init__("Düşünüyor", parent)
        self.setObjectName("typing")
        self._base = "Düşünüyor"
        self._dots = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    def start(self, text="Düşünüyor"):
        """text: noktaların önündeki yazı ('Düşünüyor', 'Dinliyorum' ...)."""
        self._base = text.rstrip(".… ")
        self._dots = 0
        self._tick()
        self._timer.start(350)
        self.show()

    def stop(self):
        self._timer.stop()
        self.hide()

    def _tick(self):
        self._dots = (self._dots + 1) % 4
        self.setText(self._base + "." * self._dots)


class ApprovalCard(QFrame):
    """Riskli işlemde sohbetin içinde çıkan sarı onay kartı. Bir kez cevaplanır."""
    answered = Signal(bool)

    def __init__(self, tool_name, args, reason, parent=None):
        super().__init__(parent)
        self.setObjectName("approvalCard")
        self.setMaximumWidth(BUBBLE_MAX_WIDTH)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(6)

        title = QLabel("⚠  Onay gerekiyor")
        title.setObjectName("approvalTitle")
        layout.addWidget(title)

        lines = reason.split("\n")
        args_text = json.dumps(args, ensure_ascii=False)
        layout.addWidget(bubble_label(f"{tool_name}  {args_text}", "steps", BUBBLE_MAX_WIDTH - 34, 11, theme.CODE_FAMILY))
        # İlk satır genel risk açıklaması; önizleme (asıl önemli kısım) sonraki satırlarda.
        preview = "\n".join(lines[1:]).strip()
        layout.addWidget(bubble_label(breakable(preview or lines[0]), "approvalPreview", BUBBLE_MAX_WIDTH - 34, bold=True))

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.reject_button = QPushButton("İptal")
        self.reject_button.setObjectName("rejectButton")
        self.approve_button = QPushButton("Onayla")
        self.approve_button.setObjectName("approveButton")
        for button in (self.reject_button, self.approve_button):
            button.setCursor(Qt.PointingHandCursor)
            buttons.addWidget(button)
        layout.addLayout(buttons)

        self.reject_button.clicked.connect(lambda: self._answer(False))
        self.approve_button.clicked.connect(lambda: self._answer(True))

    def _answer(self, approved):
        self.approve_button.setEnabled(False)
        self.reject_button.setEnabled(False)
        (self.approve_button if approved else self.reject_button).setText("Onaylandı" if approved else "İptal edildi")
        self.answered.emit(approved)
