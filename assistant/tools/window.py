"""Pencere yönetimi: öne getir, küçült, büyüt, sola/sağa yasla, masaüstünü göster, açık pencereleri listele.

İşletim sistemi çağrıları `api` nesnesinde; testler onu sahtesiyle değiştirir.
"""
import ctypes
import time
from ctypes import wintypes
from dataclasses import dataclass
from typing import Literal

import psutil
from pydantic import BaseModel, ConfigDict, Field, model_validator

from assistant.tools.registry import register_tool, RiskLevel
from assistant.tools.textmatch import normalize

SW_MAXIMIZE, SW_MINIMIZE, SW_RESTORE = 3, 6, 9
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
DWMWA_CLOAKED = 14
VK_MENU, VK_LWIN, VK_D = 0x12, 0x5B, 0x44
KEYEVENTF_KEYUP = 0x0002
MAX_LISTED = 25

# Kullanıcının söyleyebileceği adlar -> işlem adı (pencere başlığında geçmeyebilir)
APP_ALIASES = {
    "not defteri": "notepad", "hesap makinesi": "calculatorapp", "dosya gezgini": "explorer",
    "gezgin": "explorer", "word": "winword", "excel": "excel", "powerpoint": "powerpnt",
    "edge": "msedge", "chrome": "chrome", "spotify": "spotify", "discord": "discord",
    "vs code": "code", "visual studio code": "code", "paint": "mspaint",
}


@dataclass
class WindowInfo:
    hwnd: int
    title: str
    process: str
    minimized: bool


class WindowsWindows:
    """Gerçek Windows çağrıları. Testlerde kullanılmaz."""

    def __init__(self):
        self._user32 = None

    @property
    def user32(self):
        if self._user32 is None:
            self._user32 = ctypes.windll.user32
        return self._user32

    def list_windows(self):
        user32 = self.user32
        found = []
        proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def callback(hwnd, _):
            if not user32.IsWindowVisible(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length == 0:
                return True
            if user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW:
                return True
            cloaked = ctypes.c_int(0)          # arka planda gizli tutulan UWP pencereleri
            ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked),
                                                       ctypes.sizeof(cloaked))
            if cloaked.value:
                return True
            buffer = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buffer, length + 1)
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            try:
                name = psutil.Process(pid.value).name()
            except (psutil.Error, ValueError):
                name = ""
            found.append(WindowInfo(int(hwnd), buffer.value, name, bool(user32.IsIconic(hwnd))))
            return True

        user32.EnumWindows(proc(callback), 0)
        return found

    def show(self, hwnd, command):
        self.user32.ShowWindow(hwnd, command)

    def focus(self, hwnd):
        user32 = self.user32
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        # Windows, arka plandaki bir programın pencereyi öne almasını engeller; Alt tuşuna
        # basılmış gibi yapmak bu kilidi açar (yaygın ve zararsız yöntem).
        user32.keybd_event(VK_MENU, 0, 0, 0)
        user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
        user32.SetForegroundWindow(hwnd)

    def work_area(self, hwnd):
        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                        ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
        monitor = self.user32.MonitorFromWindow(hwnd, 2)        # MONITOR_DEFAULTTONEAREST
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        self.user32.GetMonitorInfoW(monitor, ctypes.byref(info))
        r = info.rcWork
        return r.left, r.top, r.right - r.left, r.bottom - r.top

    def move(self, hwnd, x, y, width, height):
        self.user32.MoveWindow(hwnd, x, y, width, height, True)

    def show_desktop(self):
        user32 = self.user32
        user32.keybd_event(VK_LWIN, 0, 0, 0)
        user32.keybd_event(VK_D, 0, 0, 0)
        user32.keybd_event(VK_D, 0, KEYEVENTF_KEYUP, 0)
        user32.keybd_event(VK_LWIN, 0, KEYEVENTF_KEYUP, 0)


api = WindowsWindows()


class WindowControlParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["focus", "minimize", "maximize", "restore", "snap_left", "snap_right",
                    "show_desktop", "list"] = Field(description=(
        "'focus' pencereyi öne getirir ('Chrome'a geç', 'Word'ü öne getir'); 'minimize' küçültür (simge "
        "durumuna); 'maximize' tam ekran büyütür; 'restore' eski boyutuna döndürür; 'snap_left' / 'snap_right' "
        "ekranın sol / sağ yarısına yaslar ('ekranı ikiye böl' için biri sola biri sağa); 'show_desktop' bütün "
        "pencereleri küçültüp masaüstünü gösterir ('her şeyi küçült'); 'list' açık pencereleri listeler."
    ))
    app: str = Field(default="", max_length=80, description=(
        "Pencerenin ait olduğu uygulama ya da pencere başlığındaki bir sözcük, örneğin 'chrome', 'word', "
        "'not defteri', 'spotify', 'rapor.docx'. show_desktop ve list için boş bırak."
    ))

    @model_validator(mode="after")
    def _check_app(self):
        if self.action not in ("show_desktop", "list") and not self.app.strip():
            raise ValueError(f"{self.action} için app (uygulama adı) gerekli.")
        return self


def _score(window, query):
    """Pencerenin sorguya ne kadar uyduğu: 0 = uymuyor."""
    q = normalize(query)
    process = normalize(window.process.removesuffix(".exe").removesuffix(".EXE"))
    title = normalize(window.title)
    alias = APP_ALIASES.get(q)
    if alias and process == alias:
        return 3
    if q == process:
        return 3
    if q and (q in process or (alias and alias in process)):
        return 2
    if q and q in title:
        return 1
    return 0


def find_window(query):
    windows = api.list_windows()
    scored = sorted(((_score(w, query), i, w) for i, w in enumerate(windows)), key=lambda t: (-t[0], t[1]))
    if not scored or scored[0][0] == 0:
        names = sorted({w.process.removesuffix(".exe") for w in windows if w.process})
        raise ValueError(f"'{query}' adında açık bir pencere bulunamadı. Açık olanlar: {', '.join(names) or 'yok'}")
    return scored[0][2]   # EnumWindows en üstteki pencereyi önce verir; eşitlikte o seçilir


def _describe(window):
    return {"title": window.title, "app": window.process.removesuffix(".exe")}


def window_control(action, app=""):
    if action == "show_desktop":
        api.show_desktop()
        return {"action": action, "done": True}
    if action == "list":
        windows = api.list_windows()
        return {
            "action": action,
            "count": len(windows),
            "windows": [{**_describe(w), "minimized": w.minimized} for w in windows[:MAX_LISTED]],
        }

    window = find_window(app)
    if action == "focus":
        api.focus(window.hwnd)
    elif action == "minimize":
        api.show(window.hwnd, SW_MINIMIZE)
    elif action == "maximize":
        api.show(window.hwnd, SW_MAXIMIZE)
    elif action == "restore":
        api.show(window.hwnd, SW_RESTORE)
    else:   # snap_left / snap_right
        api.show(window.hwnd, SW_RESTORE)          # büyütülmüş pencere taşınamaz, önce eski boyutuna
        time.sleep(0.05)
        x, y, width, height = api.work_area(window.hwnd)
        half = width // 2
        left = x if action == "snap_left" else x + half
        api.move(window.hwnd, left, y, half, height)
        api.focus(window.hwnd)
    return {"action": action, "window": _describe(window), "done": True}


register_tool(
    name="window_control",
    description=(
        "Açık pencereleri yönetir: bir uygulamanın penceresini öne getirir, küçültür, büyütür, eski boyutuna "
        "döndürür, ekranın sol ya da sağ yarısına yaslar; bütün pencereleri küçültüp masaüstünü gösterir veya "
        "açık pencereleri listeler. Uygulama kapatmaz (bunun için close_app) ve açmaz (open_app / open_any_app). "
        "Pencere bulunamazsa hata verir ve açık uygulamaları söyler. 'window' işlem yapılan pencereyi gösterir."
    ),
    func=window_control,
    risk_level=RiskLevel.SAFE,
    params=WindowControlParams,
    summary=(
        "Açık bir pencereyi öne getirir, küçültür, büyütür, sola/sağa yaslar; masaüstünü gösterir veya açık pencereleri listeler."
    ),
)
