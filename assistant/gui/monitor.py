"""Sol paneldeki canlı sistem göstergeleri: işlemci, bellek, ekran kartı, pil.

Ölçüm hafiftir (psutil + NVIDIA'nın kendi sürücü kütüphanesi), 2 saniyede bir yapılır ve pencere
gizliyken (tepsideyken) tamamen durur. Ekran kartı ya da pil yoksa o satır gösterilmez.
"""
from collections import deque

import psutil
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal, QObject
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGridLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from assistant.gui import theme

INTERVAL_MS = 2000
HISTORY = 40


class Readers:
    """Gerçek ölçümler. Testlerde sahtesiyle değiştirilir. Her metot 0-100 arası yüzde (ya da None) döner."""

    def __init__(self):
        self._nvml = None
        psutil.cpu_percent(None)        # ilk çağrı hep 0 döner; ölçümü başlat

    def cpu(self):
        return psutil.cpu_percent(None)

    def ram(self):
        memory = psutil.virtual_memory()
        return memory.percent, f"{memory.used / 2**30:.1f} / {memory.total / 2**30:.0f} GB"

    def gpu(self):
        if self._nvml is False:
            return None
        try:
            if self._nvml is None:
                import pynvml
                pynvml.nvmlInit()
                self._nvml = (pynvml, pynvml.nvmlDeviceGetHandleByIndex(0))
            pynvml, handle = self._nvml
            usage = pynvml.nvmlDeviceGetUtilizationRates(handle).gpu
            memory = pynvml.nvmlDeviceGetMemoryInfo(handle)
            return float(usage), f"{memory.used / 2**30:.1f} / {memory.total / 2**30:.0f} GB bellek"
        except Exception:
            self._nvml = False          # ekran kartı yok ya da sürücü yok: bir daha deneme
            return None

    def battery(self):
        battery = psutil.sensors_battery()
        if battery is None:
            return None
        note = "şarj oluyor" if battery.power_plugged else "pilde"
        return float(battery.percent), note

    def close(self):
        if self._nvml:
            try:
                self._nvml[0].nvmlShutdown()
            except Exception:
                pass
        self._nvml = None


class SystemMonitor(QObject):
    """Belli aralıklarla ölçer ve `updated(dict)` yayar. start/stop pencere görünürlüğüne bağlanır."""
    updated = Signal(dict)

    def __init__(self, readers=None, interval_ms=INTERVAL_MS, parent=None):
        super().__init__(parent)
        self.readers = readers or Readers()
        self._timer = QTimer(self)
        self._timer.setInterval(interval_ms)
        self._timer.timeout.connect(self.sample)

    def start(self):
        if not self._timer.isActive():
            self.sample()
            self._timer.start()

    def stop(self):
        self._timer.stop()

    @property
    def running(self):
        return self._timer.isActive()

    def sample(self):
        data = {}
        cpu = self.readers.cpu()
        data["cpu"] = (cpu, f"{psutil.cpu_count()} çekirdek") if cpu is not None else None
        data["ram"] = self.readers.ram()
        data["gpu"] = self.readers.gpu()
        data["battery"] = self.readers.battery()
        self.updated.emit(data)
        return data

    def close(self):
        self.stop()
        close = getattr(self.readers, "close", None)
        if close:
            close()


class Sparkline(QWidget):
    """Son ölçümlerin ince çizgisi; altı hafif dolgulu."""

    def __init__(self, color, parent=None):
        super().__init__(parent)
        self.color = QColor(color)
        self.values = deque(maxlen=HISTORY)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(22)

    def sizeHint(self):
        return QSize(160, 22)

    def push(self, value):
        self.values.append(max(0.0, min(100.0, value)))
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height() - 2
        painter.setPen(QPen(QColor(theme.BORDER), 1))          # taban çizgisi: geçmiş boşken de yer belli
        painter.drawLine(QPointF(0, h + 0.5), QPointF(w, h + 0.5))
        if len(self.values) < 2:
            painter.end()
            return
        step = w / (HISTORY - 1)
        start_x = w - step * (len(self.values) - 1)
        points = [QPointF(start_x + i * step, 1 + h - h * v / 100) for i, v in enumerate(self.values)]
        line = QPainterPath(points[0])
        for p in points[1:]:
            line.lineTo(p)
        fill = QPainterPath(line)
        fill.lineTo(points[-1].x(), h + 1)
        fill.lineTo(points[0].x(), h + 1)
        fill.closeSubpath()
        gradient = QLinearGradient(0, 0, 0, h)
        top = QColor(self.color)
        top.setAlpha(70)
        bottom = QColor(self.color)
        bottom.setAlpha(0)
        gradient.setColorAt(0, top)
        gradient.setColorAt(1, bottom)
        painter.fillPath(fill, gradient)
        pen = QPen(self.color, 1.4)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        painter.drawPath(line)
        painter.end()


def _level_color(value, base):
    if value >= 90:
        return theme.CORAL
    if value >= 75:
        return theme.AMBER
    return base


class VitalsPanel(QWidget):
    """Göstergelerin dizilişi: ad ve değer bir satırda, altında çizgi; ayrıntı yazısı soluk."""

    ROWS = [("cpu", "İşlemci", theme.ACCENT), ("ram", "Bellek", "#5f87ff"),
            ("gpu", "Ekran kartı", theme.VIOLET), ("battery", "Pil", theme.MINT)]

    def __init__(self, parent=None):
        super().__init__(parent)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(14)
        self.rows = {}
        for key, title, color in self.ROWS:
            row = QWidget()
            grid = QGridLayout(row)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setHorizontalSpacing(8)
            grid.setVerticalSpacing(4)
            name = QLabel(title)
            name.setObjectName("vitalName")
            detail = QLabel("")
            detail.setObjectName("hotkeyHint")
            value = QLabel("–")
            value.setObjectName("vitalValue")
            value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            spark = Sparkline(color)
            grid.addWidget(name, 0, 0)
            grid.addWidget(detail, 0, 1)
            grid.addWidget(value, 0, 2)
            grid.addWidget(spark, 1, 0, 1, 3)
            grid.setColumnStretch(1, 1)
            column.addWidget(row)
            self.rows[key] = (name, value, spark, detail, row, color)

    def apply(self, data):
        for key, (name, value, spark, detail, row, color) in self.rows.items():
            reading = data.get(key)
            row.setVisible(reading is not None)
            if reading is None:
                continue
            percent, note = reading
            value.setText(f"%{percent:.0f}")
            spark.color = QColor(_level_color(percent, color) if key != "battery" else
                                 (theme.CORAL if percent <= 15 else color))
            spark.push(percent)
            detail.setText(note)
