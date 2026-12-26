"""Çekirdek: arayüzün canlı merkezi.

Sıvı gibi dalgalanan, renk geçişli bir şekil. Kenarı birkaç sinüs dalgasının toplamıyla çizilir;
dalgaların genliği "enerji"ye bağlıdır:
  - boşta (idle): çok yavaş nefes alır,
  - dinlerken: mikrofondaki ses seviyesiyle büyür ve dalgalanır,
  - düşünürken: mora döner, dalgalar hızlanır, etrafında tek bir yay döner,
  - konuşurken: nabız gibi atar,
  - onay beklerken: amber renge döner.
İşlemciyi yormamak için boştayken saniyede ~15, hareketliyken ~30 kare çizer; gizliyken hiç çizmez.
"""
import ctypes
import math
import sys
import time

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QConicalGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QSizePolicy, QWidget

from assistant.gui import theme

ACTIVE_FPS_MS = 33
IDLE_FPS_MS = 66
COLOR_FADE_SEC = 0.45
POINTS = 120

# durum -> (taban enerji, dalga hızı, dönüş hızı derece/sn)
STATE_MOTION = {
    "loading": (0.03, 0.6, 20),
    "idle": (0.035, 0.5, 12),
    "listening": (0.06, 1.2, 30),
    "hearing": (0.06, 1.6, 40),
    "thinking": (0.09, 2.4, 140),
    "speaking": (0.07, 1.8, 50),
    "approval": (0.05, 0.9, 25),
    "error": (0.04, 0.7, 10),
}
# kenar dalgaları: (frekans, faz hızı çarpanı, ağırlık)
WAVES = [(2, 0.9, 0.55), (3, -1.3, 0.35), (5, 1.7, 0.22), (7, -2.3, 0.12)]


def system_prefers_less_motion():
    """Windows'ta 'Animasyon efektleri' kapalıysa çekirdek daha sakin ve seyrek çizilir."""
    if sys.platform != "win32":
        return False
    try:
        enabled = ctypes.c_bool(True)
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)  # SPI_GETCLIENTAREAANIMATION
        return not enabled.value
    except Exception:
        return False


def _mix(a, b, t):
    return QColor(
        round(a.red() + (b.red() - a.red()) * t),
        round(a.green() + (b.green() - a.green()) * t),
        round(a.blue() + (b.blue() - a.blue()) * t),
    )


class OrbWidget(QWidget):
    clicked = Signal()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def __init__(self, diameter=240, parent=None):
        super().__init__(parent)
        self.diameter = diameter
        self.state = "loading"
        self.level = 0.0                 # mikrofondan gelen anlık seviye (0..1)
        self._level_smooth = 0.0
        self._energy = STATE_MOTION["loading"][0]
        self._phase = 0.0
        self._angle = 0.0
        self._colors = [QColor(c) for c in theme.ORB_PALETTES["loading"]]
        self._from_colors = list(self._colors)
        self._to_colors = list(self._colors)
        self._fade_start = 0.0
        self._last = time.perf_counter()
        self.reduce_motion = system_prefers_less_motion()
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.setAttribute(Qt.WA_OpaquePaintEvent, False)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    # ------------------------------------------------------------ dış arayüz
    def sizeHint(self):
        return QSize(self.diameter, self.diameter)

    def minimumSizeHint(self):
        return self.sizeHint()

    def set_state(self, state):
        if state not in STATE_MOTION or state == self.state:
            return
        self.state = state
        self._from_colors = list(self._colors)
        self._to_colors = [QColor(c) for c in theme.ORB_PALETTES[state]]
        self._fade_start = time.perf_counter()
        if state not in ("listening", "hearing"):
            self.level = 0.0
        self._restart_timer()
        self.update()

    def set_level(self, level):
        """Mikrofon seviyesi (RMS). Konuşma genelde 0.01-0.2 arası; 0..1'e yayılır."""
        self.level = max(0.0, min(1.0, level * 6))

    # ------------------------------------------------------------ zamanlayıcı
    def _restart_timer(self):
        if not self.isVisible():
            self._timer.stop()
            return
        interval = IDLE_FPS_MS if self.state in ("idle", "loading", "error") else ACTIVE_FPS_MS
        if self.reduce_motion:
            interval = 200
        if self._timer.interval() != interval or not self._timer.isActive():
            self._timer.start(interval)

    def showEvent(self, event):
        self._last = time.perf_counter()
        self._restart_timer()
        super().showEvent(event)

    def hideEvent(self, event):
        self._timer.stop()
        super().hideEvent(event)

    def _tick(self):
        now = time.perf_counter()
        dt = min(0.1, now - self._last)
        self._last = now
        base, wave_speed, spin = STATE_MOTION[self.state]
        # ses seviyesini yumuşat: hızlı yüksel, yavaş düş
        attack = 0.5 if self.level > self._level_smooth else 0.12
        self._level_smooth += (self.level - self._level_smooth) * attack
        target = base
        if self.state in ("listening", "hearing"):
            target = base + self._level_smooth * 0.16
        elif self.state == "speaking":
            target = base + 0.05 * (0.5 + 0.5 * math.sin(now * 7.0)) * (0.6 + 0.4 * math.sin(now * 2.3))
        self._energy += (target - self._energy) * 0.18
        speed = 0.3 if self.reduce_motion else 1.0
        self._phase += dt * wave_speed * (1 + self._level_smooth * 2) * speed
        self._angle = (self._angle + dt * spin * speed) % 360
        fade = min(1.0, (now - self._fade_start) / COLOR_FADE_SEC)
        self._colors = [_mix(a, b, fade) for a, b in zip(self._from_colors, self._to_colors)]
        self.update()

    # ------------------------------------------------------------ çizim
    def _blob(self, center, radius, energy, phase, offset):
        path = QPainterPath()
        for i in range(POINTS + 1):
            theta = 2 * math.pi * i / POINTS
            wobble = sum(w * math.sin(f * theta + phase * s + offset * f) for f, s, w in WAVES)
            r = radius * (1 + energy * wobble)
            point = QPointF(center.x() + r * math.cos(theta), center.y() + r * math.sin(theta))
            path.moveTo(point) if i == 0 else path.lineTo(point)
        path.closeSubpath()
        return path

    def _conic(self, center, angle, alpha=255):
        gradient = QConicalGradient(center, angle)
        stops = self._colors + [self._colors[0]]
        for i, color in enumerate(stops):
            c = QColor(color)
            c.setAlpha(alpha)
            gradient.setColorAt(i / (len(stops) - 1), c)
        return gradient

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        side = min(self.width(), self.height())
        center = QPointF(self.width() / 2, self.height() / 2)
        radius = side * 0.30
        energy = self._energy

        # 1) yumuşak hale: çekirdeğin ışığı zemine düşer
        halo = QRadialGradient(center, side * 0.5)
        glow = QColor(self._colors[0])
        glow.setAlpha(int(70 + 120 * min(1.0, energy * 4)))
        halo.setColorAt(0.0, glow)
        glow_end = QColor(self._colors[1])
        glow_end.setAlpha(0)
        halo.setColorAt(1.0, glow_end)
        painter.setPen(Qt.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(center, side * 0.5, side * 0.5)

        # 2) arka sıvı katmanı (biraz büyük, saydam, ters fazlı)
        painter.setBrush(self._conic(center, -self._angle * 0.7, 80))
        painter.drawPath(self._blob(center, radius * 1.06, energy * 1.15, -self._phase * 0.8, 1.7))

        # 3) ana gövde; konik geçişin ortadaki keskin düğümü yumuşak bir iç ışıkla örtülür
        body = self._blob(center, radius, energy, self._phase, 0.0)
        painter.setBrush(self._conic(center, self._angle))
        painter.drawPath(body)
        core = QRadialGradient(center, radius * 0.75)
        inner = _mix(self._colors[0], self._colors[1], 0.5)
        inner.setAlpha(190)
        core.setColorAt(0.0, inner)
        inner_end = QColor(inner)
        inner_end.setAlpha(0)
        core.setColorAt(1.0, inner_end)
        painter.setBrush(core)
        painter.drawPath(body)

        # 4) derinlik: üst-solda parlama, kenarlara doğru koyulaşma
        shine = QRadialGradient(QPointF(center.x() - radius * 0.35, center.y() - radius * 0.4), radius * 1.3)
        shine.setColorAt(0.0, QColor(255, 255, 255, 120))
        shine.setColorAt(0.35, QColor(255, 255, 255, 20))
        shine.setColorAt(1.0, QColor(10, 14, 40, 110))
        painter.setBrush(shine)
        painter.drawPath(body)

        # 5) düşünürken / onay beklerken: çevrede tek bir yay
        if self.state in ("thinking", "approval", "loading"):
            pen = QPen(QColor(self._colors[1]), 2.0)
            pen.setCapStyle(Qt.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            ring = radius * 1.42
            rect = QRectF(center.x() - ring, center.y() - ring, ring * 2, ring * 2)
            span = 70 if self.state == "thinking" else 360
            if self.state == "approval":
                c = QColor(self._colors[0])
                c.setAlpha(int(120 + 100 * (0.5 + 0.5 * math.sin(time.perf_counter() * 4))))
                pen.setColor(c)
                painter.setPen(pen)
            painter.drawArc(rect, int(-self._angle * 16), int(span * 16))
        painter.end()
